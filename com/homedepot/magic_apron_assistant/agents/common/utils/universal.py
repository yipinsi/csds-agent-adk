# universal.py
from __future__ import annotations
from typing import Any, Dict, Optional
from enum import Enum
from pydantic import BaseModel
from google.adk.events import Event


class Role(str, Enum):
    user = "user"
    agent = "agent"
    system = "system"
    tool = "tool"


def _role_from_event(evt: Event) -> Role:
    if getattr(evt, "author", None) == "user":
        return Role.user
    if getattr(evt, "author", None) == "system":
        return Role.system
    return Role.agent


def adk_event_to_framework_mirror(evt: Event) -> Dict[str, Any]:
    """
    Minimal ADK-native mirror so Event.model_validate() can reconstruct it.
    """
    out: Dict[str, Any] = {
        "id": getattr(evt, "id", None),
        "timestamp": getattr(evt, "timestamp", 0.0),
        "author": getattr(evt, "author", None),
        "invocation_id": getattr(evt, "invocation_id", None),
    }

    # content
    parts_list = []
    if getattr(evt, "content", None) and getattr(evt.content, "parts", None):
        for part in evt.content.parts:
            p: Dict[str, Any] = {}
            if getattr(part, "text", None):
                p["text"] = part.text
            if getattr(part, "function_call", None):
                f = part.function_call
                p["function_call"] = {
                    "id": getattr(f, "id", None),
                    "name": getattr(f, "name", None),
                    "args": getattr(f, "args", None),
                }
            if getattr(part, "function_response", None):
                f = part.function_response
                p["function_response"] = {
                    "id": getattr(f, "id", None),
                    "name": getattr(f, "name", None),
                    "response": getattr(f, "response", None),
                }
            if p:
                parts_list.append(p)
    out["content"] = {
        "role": getattr(evt.content, "role", None) if getattr(evt, "content", None) else None,
        "parts": parts_list,
    }

    # actions
    actions = getattr(evt, "actions", None)
    if actions and getattr(actions, "state_delta", None):
        out["actions"] = {"state_delta": actions.state_delta}
    else:
        out["actions"] = {}

    return out

