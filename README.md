# cs-ds-multi-agent-workbench

A local research workbench for evaluating **multi-agent architectures** that combine Home Depot's two AI customer-service systems:

| Agent | Source | Capability |
|---|---|---|
| **postsale_agent** | `csds-resolutions-bot` | Order status, cancellations, returns, store lookup, product search |
| **presale_agent** | `magic-apron-assistant` (MAA) | Product discovery, specs, buying guides, project advice |

The repo contains two **standalone** agents (run and test individually) and four **architecture experiments** that integrate them in different topologies. The goal is to measure quality, latency, cost, and routing accuracy across topologies before picking one for production.

---

## Table of Contents

1. [Prerequisites](#prerequisites)
2. [Setup](#setup)
3. [Project structure](#project-structure)
4. [Standalone agents](#standalone-agents)
5. [Architecture experiments](#architecture-experiments)
6. [Running with ADK](#running-with-adk)
7. [Environment variables](#environment-variables)
8. [Tests](#tests)
9. [Architecture decision guide](#architecture-decision-guide)

---

## Prerequisites

| Tool | Version |
|---|---|
| Python | 3.13+ |
| Google ADK | 1.31.1 |
| GCP project | `np-contactctrapps-dev` (dev) |
| `gcloud` CLI | authenticated with your HD account |

---

## Setup

```bash
# 1. Clone and enter the repo
git clone <repo-url>
cd cs-ds-multi-agent-workbench

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Copy and fill in the local env file
cp .localenv.example .localenv   # or edit .localenv directly
```

Authenticate with GCP:

```bash
gcloud auth application-default login
gcloud config set project np-contactctrapps-dev
```

---

## Project structure

```
cs-ds-multi-agent-workbench/
│
├── postsale_agent/                  # Standalone postsale agent (order/return/store)
│   ├── agent.py                     # root_agent = CustomerServiceRouter (LlmAgent)
│   ├── callbacks/callbacks.py       # guardrails, usage logger
│   └── tools/                       # check_order_status, cancel_order, get_return_eligibility, …
│
├── presale_agent/                   # Standalone presale agent (MAA wrapper)
│   └── agent.py                     # root_agent = create_router_agent() from MAA
│
├── com/homedepot/magic_apron_assistant/   # MAA source (vendored)
│
├── arch1_planner_entry_tool/        # Arch 1 — single planner agent, all tools merged
├── arch2_postsale_entry_tool/       # Arch 2 — postsale agent + presale stub tool
├── arch3_a2a_planner_entry/         # Arch 3 — silent planner router + 2 A2A sub-agents
├── arch4_a2a_postsale_entry/        # Arch 4 — postsale as root + presale A2A sub-agent
│
├── .localenv                        # Local secrets and env vars (git-ignored)
├── requirements.txt                 # Pinned dependencies
└── pytest.ini
```

---

## Standalone agents

These are fully functional independently and are the foundation for all four architecture experiments.

### postsale_agent

Handles order management and post-purchase customer service.

```bash
adk web --agent postsale_agent --port 8000
```

**Capabilities:** order status/tracking · order cancellation · identity verification (zip) · return eligibility · product lookup · store search · RAG-backed resolution guidance · revenue retention intercept

### presale_agent

Wraps the Magic Apron Assistant for product discovery.

```bash
adk web --agent presale_agent --port 8001
```

**Capabilities:** product search · specs · buying guides · project inspiration · fulfillment availability · return policy · store inventory

> **Local dev note:** SSL verification is disabled (`AsyncHttpClient.ssl_context = False`) because HD's internal APIs use a private CA not present on developer machines. Do not use this flag in any deployed environment.

---

## Architecture experiments

All four architectures present the same combined capability surface to the end user. They differ only in **topology** — how the two agents are wired together.

---

### Arch 1 — `arch1_planner_entry_tool`

**Topology:** Single agent · no sub-agents · `BuiltInPlanner` · both capabilities via remote API calls

```
user ──► PlannerToolAgent ──► ask_postsale_agent() ──► CES deployed NGA agent
                          └── ask_presale_agent()  ──► MAA stage API
```

A brand-new `LlmAgent` with `BuiltInPlanner` exposes **exactly two tools** — both backed by remote APIs. No local postsale tool imports whatsoever. The planner reasons which API to call (or both, for mixed requests).

| | |
|---|---|
| **Entry point** | `arch1_planner_entry_tool/agent.py` |
| **Postsale wiring** | `tools/remote_tools.py` → `ask_postsale_agent()` → CES `runSession` API |
| **Presale wiring** | `tools/remote_tools.py` → `ask_presale_agent()` → live MAA stage API |
| **Auth** | ADC bearer token via `google.auth.default()` (no service account JSON needed) |
| **Run** | `adk web .` (no sub-servers needed) |

**Implementation notes:**

- **CES session continuity:** `ask_postsale_agent` generates a UUID session ID on first call and reuses it via `ToolContext.state["_ces_session_id"]` — the deployed NGA agent maintains its own conversation history per session.
- **MAA session continuity:** same pattern with `ToolContext.state["_maa_session_id"]` — MAA BigTable-backed history preserved across turns.
- **Response synthesis:** the planner LLM reads the full tool response as context and composes a natural, conversational reply — it does not relay raw output verbatim. This is the same pattern arch2 uses for the postsale LLM.
- **Cross-domain context bridging:** each backend is blind to the other's session history. When the customer switches intent (e.g. from order return to product search), the planner enriches the tool call argument with key facts from the prior domain (product name, brand, order number, return reason) so the receiving backend has the context it needs. Intra-domain follow-ups are passed as-stated since each backend remembers its own prior turns.
- **Mixed domain:** planner calls postsale first, then presale, and combines both answers into one coherent response.
- **Required env vars:** `CES_PROJECT`, `CES_LOCATION`, `CES_APP_ID`, `CES_DEPLOYMENT_ID` (see `.localenv` table).

---

### Arch 2 — `arch2_postsale_entry_tool`

**Topology:** Single agent · no sub-agents · no separate planner

```
user ──► PostsaleEntryToolAgent ──► [postsale tools | ask_presale_agent → MAA stage API]
```

The postsale agent unchanged — same instructions, same model config — with `ask_presale_agent` appended to its tool list. No new agent is created. The LLM decides when to call the MAA tool vs. its own tools.

| | |
|---|---|
| **Entry point** | `arch2_postsale_entry_tool/agent.py` |
| **Presale wiring** | `tools/remote_tools.py` → `ask_presale_agent()` → live MAA stage API |
| **Run** | `adk web .` (no sub-servers needed) |

**Implementation notes:**

- **MAA is stateful:** each call to `ask_presale_agent` reuses the same `sessionId` (stored in ADK session state via `ToolContext`) so MAA's BigTable-backed conversation history is maintained across turns — the LLM does not need to repeat prior MAA context in `user_question`. However, when the customer's product question references something from a prior postsale turn (product name, order details, return reason), the postsale LLM enriches `user_question` with those facts before calling MAA, since MAA has no visibility into the postsale conversation.
- **Tool scoping:** `search_products_by_name` / `get_product_by_id` are locked to order-referenced lookups only; `search_stores_by_zipcode` / `get_store_by_id` are locked to return/order-related store lookups only. All product discovery goes through `ask_presale_agent`.
- **Response parsing:** returns `responseSummary.summaryAnswer` + `recommendations.bestMatch` (★) + `relatedSearchResults` (up to 5) + `suggestedQuestions` as a single formatted markdown string.

---

### Arch 3 — `arch3_a2a_planner_entry`

**Topology:** 3 agents · silent planner root · 2 A2A sub-agents running as independent uvicorn servers

```
user ──► PlannerRouter (temperature=0)
              ├── transfer_to_agent("PresaleSubAgent")  ──► MAA RouterAgent  (port 8082)
              └── transfer_to_agent("PostsaleSubAgent") ──► CustomerServiceRouter (port 8081)
```

A dedicated router agent classifies each user message and hands off to the correct sub-agent via `transfer_to_agent`. The router may greet on first contact and ask a single clarifying question when intent is ambiguous, but never answers domain questions itself. Both sub-agents run as live A2A servers.

| | |
|---|---|
| **Entry point** | `arch3_a2a_planner_entry/agent.py` (re-exports from `planner/`) |
| **Router** | `planner/agent.py` — `PlannerRouter`, `temperature=0` |
| **Router prompt** | `planner/prompt.py` — 5 mixed-domain scenarios, mid-conversation intent switch rules |
| **Sub-agents** | `presale_a2a/agent.py` (port `PRESALE_A2A_PORT`, default 8082), `postsale_a2a/agent.py` (port `POSTSALE_A2A_PORT`, default 8081) |
| **`use_legacy`** | `False` (new A2A extension negotiation path) |

**How to run:**

```bash
# Terminal 1 — start both sub-agent A2A servers
./arch3_a2a_planner_entry/run_subagents.sh

# Terminal 2 — start the planner router via ADK
adk web .
# then select arch3_a2a_planner_entry in the UI
```

**Implementation notes:**

- **Double-answer fix:** ADK's parent agent loop gives the planner an extra LLM turn after every sub-agent response (by design — intended for in-process sub-agents that need summarization). For `RemoteA2aAgent` this causes double answers. Fixed via `before_model_callback` on `PlannerRouter`: scans session events since the last user message; if a sub-agent already produced a text response, returns `LlmResponse(content=None)` which hits ADK's internal skip guard — no LLM call is made and no ghost event is emitted.
- **Mixed-domain routing:** 5 explicit scenarios in `planner/prompt.py` covering damaged-item returns, cancellations, cross-domain switches, and mid-conversation intent changes.

---

### Arch 4 — `arch4_a2a_postsale_entry`

**Topology:** 2 agents · postsale as root · presale as A2A sub-agent on a separate uvicorn server

```
user ──► PostsaleEntryAgent (handles order/return/store directly)
              └── transfer_to_agent("PresaleSubAgent") ──► MAA RouterAgent (port 8083)
                      (product discovery only — after post-sale issue is resolved)
```

The postsale agent is the root and handles all order, return, cancellation, and store work directly. It delegates to `PresaleSubAgent` only for product discovery — and only after the post-sale issue is fully resolved. No separate router LLM call is needed for order/service intents.

| | |
|---|---|
| **Entry point** | `arch4_a2a_postsale_entry/agent.py` (re-exports from `entry/`) |
| **Root** | `entry/agent.py` — full postsale agent + `_PRESALE_ADDENDUM` instructions + `sub_agents=[presale_sub]` |
| **Sub-agent** | `presale_a2a/agent.py` (port `PRESALE_A2A_PORT_ARCH4`, default 8083) |
| **`use_legacy`** | `False` (new A2A extension negotiation path) |

**How to run:**

```bash
# Terminal 1 — start the presale A2A server
./arch4_a2a_postsale_entry/run_subagents.sh

# Terminal 2 — start the postsale entry agent via ADK
adk web .
# then select arch4_a2a_postsale_entry in the UI
```

**Implementation notes:**

- **Double-answer fix:** Same `before_model_callback` pattern as Arch 3 — `_skip_if_presale_answered` returns `LlmResponse(content=None)` when `PresaleSubAgent` has already responded in the current turn.
- **Sticky presale session:** If the last message in the conversation was from `PresaleSubAgent` (e.g. it asked a clarifying question), the root agent re-delegates the user's follow-up reply to `PresaleSubAgent` instead of handling it with its own tools. Delegation continues until the customer explicitly changes topic to an order or return.
- **Tool scope constraints:** `search_products_by_name` / `get_product_by_id` are scoped to order-referenced product lookups only; `search_stores_by_zipcode` / `get_store_by_id` are scoped to return drop-off and order-related store lookups only. All general product discovery goes to `PresaleSubAgent`.
- **Mixed-domain sequences:** `_PRESALE_ADDENDUM` in `entry/agent.py` defines 5 scenarios (damaged item → replacement, cancelled order → new product, return + buy elsewhere, pure presale, intent switches) mirroring Arch 3's routing rules.

---

---

## Running with ADK

```bash
# Standalone agents
adk web --agent postsale_agent --port 8000
adk web --agent presale_agent  --port 8001

# Arch 1 & 2 — single agent, no sub-servers needed
adk web --agent arch1_planner_entry_tool   --port 8002
adk web --agent arch2_postsale_entry_tool  --port 8003

# Arch 3 — start sub-agent servers first, then the planner
./arch3_a2a_planner_entry/run_subagents.sh &   # starts ports 8081 (postsale) and 8082 (presale)
adk web .                                       # select arch3_a2a_planner_entry in the UI

# Arch 4 — start presale server first, then the postsale entry agent
./arch4_a2a_postsale_entry/run_subagents.sh &  # starts port 8083 (presale)
adk web .                                       # select arch4_a2a_postsale_entry in the UI
```

All commands must be run from the repo root with the `.venv` active and `.localenv` present.

---

## Environment variables

Stored in `.localenv` (git-ignored). Copy from `.localenv.example` and fill in your values.

| Variable | Description |
|---|---|
| `GOOGLE_GENAI_USE_VERTEXAI` | Set `True` to route through Vertex AI |
| `GOOGLE_CLOUD_PROJECT` | GCP project ID (`np-contactctrapps-dev` for local dev) |
| `GOOGLE_CLOUD_LOCATION` | Vertex AI region (`us-central1`) |
| `GOOGLE_CLOUD_LLM_NAME` | Model name (`gemini-2.5-flash`) |
| `OCC_BASE_URL` | Order management API base URL |
| `OCC_STATIC_AUTH_GUID` | Static auth GUID for OCC API |
| `OCC_SESSION_ID` | Session ID for OCC API |
| `PRESALE_MODEL_NAME` | Model alias for MAA (`flash25`) |
| `POSTSALE_A2A_PORT` | *(arch3)* Port for `PostsaleSubAgent` A2A server (default `8081`) |
| `PRESALE_A2A_PORT` | *(arch3)* Port for `PresaleSubAgent` A2A server (default `8082`) |
| `PRESALE_A2A_PORT_ARCH4` | *(arch4)* Port for `PresaleSubAgent` A2A server (default `8083`) |
| `MAA_API_URL` | *(arch1, arch2)* MAA retrieval-details endpoint (`https://api.edge-stage.homedepot.com/magic-apron-assistant/retrieval-details`) |
| `MAA_COOKIE` | *(arch1, arch2)* Cookie header for MAA stage routing (`x-maa-ttsearch=TokenOptTest`) |
| `MAA_MCVIS_ID` | *(arch1, arch2)* Adobe mcvisId for MAA requests — hardcoded for stage testing |
| `MAA_TIMEOUT_SECONDS` | *(arch1, arch2)* HTTP timeout for MAA calls in seconds (default `30`) |
| `CES_PROJECT` | *(arch1)* GCP project for CES deployed NGA agent (`st-hd-contactcenter`) |
| `CES_LOCATION` | *(arch1)* CES API region (`us`) |
| `CES_APP_ID` | *(arch1)* CES app UUID |
| `CES_DEPLOYMENT_ID` | *(arch1)* CES deployment UUID |
| `CES_TIMEOUT_SECONDS` | *(arch1)* HTTP timeout for CES calls in seconds (default `30`) |

---

## Tests

```bash
# Run all tests
pytest

# Postsale agent only
pytest postsale_agent/ -v

# With coverage
pytest --cov=postsale_agent --cov-report=term-missing
```

The postsale agent has 21 passing unit tests. Presale and architecture experiment tests are pending.

---

## Architecture decision guide

| | Arch 1 | Arch 2 | Arch 3 | Arch 4 |
|---|---|---|---|---|
| **Agents** | 1 | 1 | 3 | 2 |
| **LLM calls per turn** | 1 | 1 | 2 (router + specialist) | 1–2 |
| **Postsale wiring** | CES `runSession` API | Local tools | Live sub-agent via A2A | Local tools |
| **Presale wiring** | MAA stage API | MAA stage API | Live MAA via A2A | Live MAA via A2A |
| **Routing mechanism** | Tool selection by planner | Tool selection by LLM | Dedicated silent router | LLM decides transfer |
| **Sub-agent servers** | None | None | 2 (ports 8081, 8082) | 1 (port 8083) |
| **Double-answer mitigation** | N/A | N/A | `before_model_callback` | `before_model_callback` |
| **Complexity** | Low | Lowest | Medium | Medium |
| **Best for evaluating** | Planner overhead + CES vs local-tool latency | Minimal change to postsale baseline | A2A routing accuracy | Postsale-first hand-off latency |

**Arch 1 vs. Arch 2:** Both are single-agent with no sub-agent servers, and both synthesize a natural reply from tool context. The key difference is wiring: Arch 1 is a **pure remote-tool** design — postsale goes to the deployed CES NGA agent, presale goes to MAA, with zero local tool imports; cross-domain context bridging is the planner LLM's responsibility since the two backends are completely isolated. Arch 2 keeps all local postsale tools and only adds `ask_presale_agent` — postsale context is always in the LLM's own memory, so bridging is implicit. Arch 2 requires the least code change from the postsale baseline; Arch 1 gives the cleanest separation between postsale and presale concerns.

**Arch 3 vs. Arch 4:** Both use live A2A hand-offs with `use_legacy=False`. Arch 3 adds a cheap router LLM call for every turn; Arch 4 eliminates that extra call for postsale intents at the cost of the postsale LLM having to know when to hand off. Both use a `before_model_callback` to suppress ADK's extra parent LLM turn after a `RemoteA2aAgent` responds — a known design gap in ADK 1.31.1 where the framework always gives the parent another turn after a sub-agent finishes (intended for in-process sub-agents that summarize; not needed for A2A where the sub-agent's response is the final answer).
