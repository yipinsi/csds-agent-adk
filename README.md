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
6. [Running the comparison workbench](#running-the-comparison-workbench)
7. [Architecture decision guide](#architecture-decision-guide)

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
├── arch1_planner_entry_tool/        # Arch 1 — Agent as Tool — Planner Router
├── arch2_postsale_entry_tool/       # Arch 2 — Agent as Tool — Postsale Root
├── arch3_a2a_planner_entry/         # Arch 3 — A2A — Planner Router
├── arch4_a2a_postsale_entry/        # Arch 4 — A2A — Postsale Root
│
├── main.py                          # FastAPI backend — runs all 4 archs, SSE streaming
├── frontend/index.html              # Side-by-side comparison UI
├── run_server.sh                    # One-command launcher (auth + A2A servers + backend)
│
├── .localenv                        # Local secrets and env vars (git-ignored)
├── .localenv.example                # Template with masked secrets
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

> **Local dev note:** SSL verification is disabled (`AsyncHttpClient.ssl_context = False`) because HD's internal APIs use a private CA not present on developer machines. 

---

## Architecture experiments

All four architectures present the same combined capability surface to the end user. They differ only in **topology** — how the two agents are wired together.

---

### Arch 1 — `arch1_planner_entry_tool`

**Topology:** Single agent · no sub-agents · `BuiltInPlanner` · both capabilities via remote API calls

```mermaid
flowchart LR
    User([User]) --> Planner[PlannerToolAgent<br/><small>BuiltInPlanner · gemini-2.5-flash</small>]
    Planner -->|ask_postsale_agent| CES[CES NGA Agent<br/><small>runSession API</small>]
    Planner -->|ask_presale_agent| MAA[Magic Apron Assistant<br/><small>MAA stage API</small>]
    CES -.->|response| Planner
    MAA -.->|response| Planner
    Planner -->|synthesized reply| User
```

A brand-new `LlmAgent` with `BuiltInPlanner` exposes **exactly two tools** — both backed by remote APIs. No local postsale tool imports whatsoever. The planner reasons which API to call (or both, for mixed requests).

| | |
|---|---|
| **Entry point** | `arch1_planner_entry_tool/agent.py` |
| **Postsale wiring** | `tools/remote_tools.py` → `ask_postsale_agent()` → NGA `runSession` API |
| **Presale wiring** | `tools/remote_tools.py` → `ask_presale_agent()` → live MAA stage API |
| **Auth** | ADC bearer token via `google.auth.default()` (no service account JSON needed) |
| **Run** | `adk web .` (no sub-servers needed) |

**Implementation notes:**

- **CES session continuity:** `ask_postsale_agent` generates a UUID session ID on first call and reuses it via `ToolContext.state["_ces_session_id"]` — the deployed NGA agent maintains its own conversation history per session.
- **MAA session continuity:** same pattern with `ToolContext.state["_maa_session_id"]` — MAA BigTable-backed history preserved across turns.
- **Response synthesis:** the planner LLM reads the full tool response as context and composes a natural, conversational reply.
- **Cross-domain context bridging:** each backend is blind to the other's session history. When the customer switches intent (e.g. from order return to product search), the planner enriches the tool call argument with key facts from the prior domain (product name, brand, order number, return reason) so the receiving backend has the context it needs. 
- **Mixed domain:** planner calls postsale first, then presale, and combines both answers into one coherent response.

---

### Arch 2 — `arch2_postsale_entry_tool`

**Topology:** Single agent · no sub-agents · no separate planner

```mermaid
flowchart LR
    User([User]) --> Postsale[PostsaleEntryToolAgent<br/><small>gemini-2.5-flash</small>]
    Postsale -->|local tools| Tools[check_order_status<br/>cancel_order<br/>get_return_eligibility<br/>...]
    Postsale -->|ask_presale_agent| MAA[Magic Apron Assistant<br/><small>MAA stage API</small>]
    Tools -.->|response| Postsale
    MAA -.->|response| Postsale
    Postsale -->|synthesized reply| User
```

The postsale agent unchanged — same instructions, same model config — with `ask_presale_agent` appended to its tool list. The LLM decides when to call the MAA tool vs. its own tools.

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

```mermaid
flowchart LR
    User([User]) --> Router[PlannerRouter<br/><small>silent router · temperature=0</small>]
    Router -->|transfer_to_agent| Postsale[PostsaleSubAgent<br/><small>A2A · port 8081</small>]
    Router -->|transfer_to_agent| Presale[PresaleSubAgent<br/><small>A2A · port 8082</small>]
    Postsale -.->|A2A response| Router
    Presale -.->|A2A response| Router
    Router -->|passthrough reply| User
```

A dedicated router agent classifies each user message and hands off to the correct sub-agent via `transfer_to_agent`. The router may greet on first contact and ask a single clarifying question when intent is ambiguous, but never answers domain questions itself. Both sub-agents run as live A2A servers.

| | |
|---|---|
| **Entry point** | `arch3_a2a_planner_entry/agent.py` |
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

- **Mixed-domain routing:** 5 explicit scenarios in `planner/prompt.py` covering damaged-item returns, cancellations, cross-domain switches, and mid-conversation intent changes.

---

### Arch 4 — `arch4_a2a_postsale_entry`

**Topology:** 2 agents · postsale as root · presale as A2A sub-agent on a separate uvicorn server

```mermaid
flowchart LR
    User([User]) --> Postsale[PostsaleEntryAgent<br/><small>handles orders directly</small>]
    Postsale -->|local tools| Tools[check_order_status<br/>cancel_order<br/>get_return_eligibility<br/>...]
    Postsale -->|transfer_to_agent| Presale[PresaleSubAgent<br/><small>A2A · port 8083</small>]
    Tools -.->|response| Postsale
    Presale -.->|A2A response| Postsale
    Postsale -->|reply| User
```

The postsale agent is the root and handles all order, return, cancellation, and store work directly. It delegates to `PresaleSubAgent` only for product discovery. No separate router LLM call is needed for order/service intents.

| | |
|---|---|
| **Entry point** | `arch4_a2a_postsale_entry/agent.py` |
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

- **Sticky presale session:** If the last message in the conversation was from `PresaleSubAgent` (e.g. it asked a clarifying question), the root agent re-delegates the user's follow-up reply to `PresaleSubAgent` instead of handling it with its own tools. Delegation continues until the customer explicitly changes topic to an order or return.
- **Tool scope constraints:** `search_products_by_name` / `get_product_by_id` are scoped to order-referenced product lookups only; `search_stores_by_zipcode` / `get_store_by_id` are scoped to return drop-off and order-related store lookups only. All general product discovery goes to `PresaleSubAgent`.
- **Mixed-domain sequences:** `_PRESALE_ADDENDUM` in `entry/agent.py` defines 5 scenarios (damaged item → replacement, cancelled order → new product, return + buy elsewhere, pure presale, intent switches) mirroring Arch 3's routing rules.

---

---

## Running the comparison workbench

Run all 4 architectures side by side to compare response quality, routing accuracy, and latency.

```bash
./run_server.sh
```

This single script:
1. Checks GCP authentication (re-authenticates if expired)
2. Starts all A2A sub-agent servers (ports 8081, 8082, 8083)
3. Launches the eval comparison server on `http://localhost:8080`

Open `http://localhost:8080` in your browser to access the comparison workbench.

**Backend** (`main.py`) — a FastAPI server that loads all 4 architecture agents in-process, each with its own `Runner` and `InMemorySessionService`. Exposes SSE streaming endpoints so the frontend can query all 4 architectures simultaneously from a single user input. Arch 3 and Arch 4 agents delegate to their A2A sub-agent servers over HTTP; Arch 1 and Arch 2 make direct API calls with no sub-servers.

**Frontend** (`frontend/index.html`) — a single-page comparison UI with 4 side-by-side chat panels. Each panel streams responses in real time, shows latency metrics, and supports independent follow-up conversations per architecture. Useful for visually comparing response quality, routing accuracy, and latency across topologies.

---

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
| **Mixed-domain in one turn** | ✅ Calls both tools | ✅ Calls both tools | ❌ One sub-agent per turn | ❌ One sub-agent per turn |
| **Complexity** | Low | Lowest | Medium | Medium |
| **Best for evaluating** | Planner overhead + CES vs local-tool latency | Minimal change to postsale baseline | A2A routing accuracy | Postsale-first hand-off latency |

**Arch 1 vs. Arch 2:** Both are single-agent with no sub-agent servers, and both synthesize a natural reply from tool context. The key difference is wiring: Arch 1 is a **pure remote-tool** design — postsale goes to the deployed CES NGA agent, presale goes to MAA, with zero local tool imports; cross-domain context bridging is the planner LLM's responsibility since the two backends are completely isolated. Arch 2 keeps all local postsale tools and only adds `ask_presale_agent` — postsale context is always in the LLM's own memory, so bridging is implicit. Arch 2 requires the least code change from the postsale baseline; Arch 1 gives the cleanest separation between postsale and presale concerns.

**Arch 3 vs. Arch 4:** Both use live A2A hand-offs with `use_legacy=False`, and both are limited to **one sub-agent per turn** (`transfer_to_agent` delegates to a single agent) — mixed-domain requests require two turns. Arch 3 adds a cheap router LLM call for every turn; Arch 4 eliminates that extra call for postsale intents at the cost of the postsale LLM having to know when to hand off. Both use a `before_model_callback` to suppress ADK's extra parent LLM turn after a `RemoteA2aAgent` responds — a known design gap in ADK 1.31.1 where the framework always gives the parent another turn after a sub-agent finishes (intended for in-process sub-agents that summarize; not needed for A2A where the sub-agent's response is the final answer).
