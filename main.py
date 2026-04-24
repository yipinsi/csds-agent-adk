"""
Multi-Architecture Comparison Server
=====================================
Runs all 4 arch agents in-process and exposes SSE streaming endpoints
so the frontend can query all 4 simultaneously for side-by-side comparison.

Arch 3 and Arch 4 use RemoteA2aAgent — their A2A sub-agent servers must be
running before this server starts.  Use run.sh to start everything together.
"""

import json
import logging
import time
import uuid
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai.types import Content, Part
from pydantic import BaseModel

load_dotenv(".localenv")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── Agent imports — each runs in this process; arch3/arch4 delegate via HTTP ──
from arch1_planner_entry_tool.agent import root_agent as _arch1
from arch2_postsale_entry_tool.agent import root_agent as _arch2
from arch3_a2a_planner_entry.planner.agent import root_agent as _arch3
from arch4_a2a_postsale_entry.entry.agent import root_agent as _arch4

_AGENTS = {
    "arch1": _arch1,
    "arch2": _arch2,
    "arch3": _arch3,
    "arch4": _arch4,
}

# Populated in lifespan — one independent Runner + SessionService per arch
_runners: dict[str, Runner] = {}
_sessions: dict[str, InMemorySessionService] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    for arch, agent in _AGENTS.items():
        svc = InMemorySessionService()
        _sessions[arch] = svc
        _runners[arch] = Runner(agent=agent, app_name=arch, session_service=svc)
        logger.info(f"✅ {arch} runner ready ({agent.name})")
    yield
    _runners.clear()
    _sessions.clear()


app = FastAPI(title="Multi-Arch Comparison", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)


# ── Models ─────────────────────────────────────────────────────────────────


class SessionRequest(BaseModel):
    user_id: str


class ChatRequest(BaseModel):
    session_id: str
    user_id: str
    content: str


# ── Helpers ────────────────────────────────────────────────────────────────


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


# ── Endpoints ──────────────────────────────────────────────────────────────


@app.get("/health")
async def health():
    return {"status": "ok", "runners": list(_runners.keys())}


@app.post("/session")
async def create_session(req: SessionRequest):
    """Create one session ID and register it across all 4 arch session services."""
    session_id = str(uuid.uuid4())[:8]
    for arch, svc in _sessions.items():
        await svc.create_session(
            app_name=arch, user_id=req.user_id, session_id=session_id
        )
    return {"session_id": session_id}


@app.post("/chat/{arch}")
async def chat(arch: str, req: ChatRequest, request: Request):
    """SSE stream for one arch. Frontend fires all 4 in parallel."""
    if arch not in _runners:
        raise HTTPException(status_code=404, detail=f"Unknown arch: {arch}")

    runner = _runners[arch]
    message = Content(role="user", parts=[Part(text=req.content)])
    start = time.monotonic()

    async def stream():
        emitted = False
        last_final_text = ""
        try:
            async for event in runner.run_async(
                user_id=req.user_id,
                session_id=req.session_id,
                new_message=message,
                run_config=RunConfig(streaming_mode=StreamingMode.SSE),
            ):
                if await request.is_disconnected():
                    return
                if not event.content or not event.content.parts:
                    continue
                parts = event.content.parts
                # Skip function call / response parts entirely
                if any(
                    getattr(p, "function_call", None)
                    or getattr(p, "function_response", None)
                    for p in parts
                ):
                    continue
                text = "".join(p.text or "" for p in parts if hasattr(p, "text"))
                if not text:
                    continue
                if event.partial:
                    # Streaming chunk — emit immediately
                    yield _sse("chunk", {"text": text})
                    emitted = True
                else:
                    # Non-partial: remember it but don't emit yet.
                    # If partial chunks already streamed, this is a duplicate.
                    # If nothing streamed (e.g. A2A sub-agent response with
                    # suppressed planner), this is the only text we'll get.
                    last_final_text = text
            # After stream ends: if no partial chunks were emitted but we
            # have a final text, emit it as fallback (arch3 A2A path).
            if not emitted and last_final_text:
                yield _sse("chunk", {"text": last_final_text})
        except Exception as e:
            logger.error(f"[{arch}] stream error: {e}", exc_info=True)
            yield _sse("error", {"error": str(e)})
            return
        latency_ms = round((time.monotonic() - start) * 1000)
        yield _sse("done", {"ok": True, "latency_ms": latency_ms})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# Serve frontend at / — mount last so API routes take priority
app.mount("/", StaticFiles(directory="frontend", html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8080, reload=False)
