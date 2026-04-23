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

**Topology:** Single agent · no sub-agents · `BuiltInPlanner`

```
user ──► PlannerToolAgent ──► [postsale tools | ask_presale_agent stub]
```

A brand-new `LlmAgent` with `BuiltInPlanner` holds every postsale tool directly **plus** a stub tool `ask_presale_agent` that will call the deployed MAA API endpoint. The planner reasons about which tool to call. There are no agent hand-offs.

| | |
|---|---|
| **Entry point** | `arch1_planner_entry_tool/agent.py` |
| **Presale wiring** | `tools/remote_tools.py` → `ask_presale_agent()` stub (raises `NotImplementedError` until endpoint is wired) |
| **Run** | `adk web --agent arch1_planner_entry_tool` |

---

### Arch 2 — `arch2_postsale_entry_tool`

**Topology:** Single agent · no sub-agents · no separate planner

```
user ──► PostsaleEntryToolAgent ──► [postsale tools | ask_presale_agent stub]
```

The postsale agent unchanged — same instructions, same model config — with `ask_presale_agent` appended to its tool list. No new agent is created. The LLM decides when to call the presale stub vs. its own tools.

| | |
|---|---|
| **Entry point** | `arch2_postsale_entry_tool/agent.py` |
| **Presale wiring** | `tools/remote_tools.py` → `ask_presale_agent()` stub |
| **Run** | `adk web --agent arch2_postsale_entry_tool` |

---

### Arch 3 — `arch3_a2a_planner_entry`

**Topology:** 3 agents · silent planner root · 2 A2A sub-agents

```
user ──► PlannerRouter (temperature=0, max_tokens=50)
              ├── transfer_to_agent("PresaleSubAgent")  ──► MAA RouterAgent
              └── transfer_to_agent("PostsaleSubAgent") ──► CustomerServiceRouter
```

A dedicated silent router agent classifies each user message and immediately hands off to the correct sub-agent via `transfer_to_agent`. The router never answers the user directly. Both sub-agents are full live agents (not stubs).

| | |
|---|---|
| **Entry point** | `arch3_a2a_planner_entry/agent.py` (re-exports from `planner/`) |
| **Router** | `planner/agent.py` — `temperature=0`, `max_output_tokens=50` |
| **Sub-agents** | `presale_a2a/agent.py`, `postsale_a2a/agent.py` |
| **Run** | `adk web --agent arch3_a2a_planner_entry` |

---

### Arch 4 — `arch4_a2a_postsale_entry`

**Topology:** 2 agents · postsale as root · presale as A2A sub-agent

```
user ──► PostsaleEntryAgent (handles order/return/store directly)
              └── transfer_to_agent("PresaleSubAgent") ──► MAA RouterAgent
                      (only on product-discovery questions)
```

The postsale agent is the root and handles everything itself except product-discovery questions, which it delegates to the presale sub-agent. No separate router LLM call is needed for order/service intents.

| | |
|---|---|
| **Entry point** | `arch4_a2a_postsale_entry/agent.py` (re-exports from `entry/`) |
| **Root** | `entry/agent.py` — full postsale agent + `sub_agents=[presale_sub]` |
| **Sub-agent** | `presale_a2a/agent.py` |
| **Run** | `adk web --agent arch4_a2a_postsale_entry` |

---

## Running with ADK

```bash
# Standalone
adk web --agent postsale_agent --port 8000
adk web --agent presale_agent  --port 8001

# Architecture experiments (pick one)
adk web --agent arch1_planner_entry_tool   --port 8002
adk web --agent arch2_postsale_entry_tool  --port 8003
adk web --agent arch3_a2a_planner_entry    --port 8004
adk web --agent arch4_a2a_postsale_entry   --port 8005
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
| `MAA_API_URL` | *(arch1/arch2)* Deployed MAA endpoint URL — set when wiring the stub |
| `MAA_API_TOKEN` | *(arch1/arch2)* Bearer token for deployed MAA endpoint |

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
| **Presale wiring** | API stub | API stub | Live MAA | Live MAA |
| **Routing mechanism** | Tool selection by planner | Tool selection by LLM | Dedicated silent router | LLM decides transfer |
| **Complexity** | Low | Lowest | Medium | Medium |
| **Best for evaluating** | Planner overhead vs. raw tool-call | Minimal change to postsale | A2A routing accuracy | Postsale-first hand-off latency |

**Arch 1 vs. Arch 2:** Both are single-agent. Arch 1 adds a `BuiltInPlanner` on a fresh agent; Arch 2 extends the existing postsale agent in-place. Arch 2 requires the least code change from the postsale baseline.

**Arch 3 vs. Arch 4:** Both use live A2A hand-offs. Arch 3 adds a cheap router call for every turn; Arch 4 eliminates that extra call for postsale intents at the cost of the postsale LLM having to know when to hand off.
