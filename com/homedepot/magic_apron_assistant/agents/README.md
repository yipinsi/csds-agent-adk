
# Magic Apron Assistant - Agents Architecture

## Overview

The Magic Apron Assistant agents module implements a multi-agent system using Google ADK (Agent Development Kit) to handle various customer queries at The Home Depot. The architecture follows a router-based pattern where specialized agents handle specific domains.

## Architecture

```
agents/
├── product_agent/ # Product search, recommendations, and specifications
├── router_agent/  # Query routing and intent classification
├── paint_agent/   # Paint-specific queries and visualizations
└── common/        # Shared tools and utilities
```

## Agent Structure

### Product Agent (`product_agent/`)

Handles all product-related queries including search, recommendations, specifications, fulfillment options, and project guidance.

```
product_agent/
├── init.py
├── ProductAgent.py # Agent definition for the Product Agent
├── prompts.py # Prompts specific to the Product Agent
├── tools/ # Tools ONLY used by the Product Agent
│ ├── init.py
│ └── (example)find_product_tool.py
├── utils/ # Helpers ONLY used by the Product Agent
│ ├── init.py
│ └── (example)format_product_data.py
└──
```

### Router Agent (`router_agent/`)

Routes incoming queries to the appropriate specialized agent based on user intent and chat history.

**Structure:**

```
router_agent/
├── init.py
├── RouterAgent.py # Agent definition for the Routing Agent
├── RouterAgentPrompts.py # Prompts specific to the Routing Agent
├── tools/ # Tools ONLY used by the Routing Agent
│ ├── init.py
│ └── (example) classify_intent_tool.py
└── utils/ # Helpers ONLY used by the Routing Agent
│ ├── init.py
└──
```

### Paint Agent (`paint_agent/`)

Specialized agent for paint-related queries, color matching, and visualizations.

**Structure:**

```
paint_agent/
├── init.py
├── agent.py
├── prompts.py
├── tools/
│ ├── init.py
│ └── [paint-specific tools]
└── utils/
├── init.py
└── [paint-specific utilities]
```

### Common Utilities (`common/`)

Shared resources, helpers and tools used across multiple agents.

**Structure:**

```
common/
├── init.py
├── tools/ # Generic tools that ANY agent could use
│ ├── init.py
│ └── (example) get_current_time_tool.py
└── utils/ # Generic helpers used anywhere
│ ├── init.py
│ ├── (example) api_client.py
└──
```

---

## Architectural Decision Framework

*Source: Internal Confluence Page - Agent Architecture Guidelines*

### Definitions & Thresholds
Start with the simplest solution. **Over-agentification is a common anti-pattern.**

*   **Workflow:** LLMs orchestrated through predefined code paths (no autonomy).
*   **Agent:** Autonomous systems where LLMs dynamically direct their own processes.
*   **Tool:** Single, discrete operation; stateless; called by others.
*   **Sub-Agent:** Delegated specialized domain task; operates under a supervisor.

**The 10-Tool Rule:** A single agent performance degrades significantly with >10 tools.

### Decision Checklist

| Component Type | Criteria (Meet ~4-5 to qualify) |
| :--- | :--- |
| **TOOL** | • Single discrete operation<br>• Stateless & Deterministic<br>• Fast execution<br>• No reasoning beyond parameter extraction |
| **AGENT** | • Requires dynamic decision-making<br>• Multi-step reasoning across tools<br>• Needs state/memory across interactions<br>• Handles ambiguity & planning |
| **SUB-AGENT** | • Parent agent has >10 tools<br>• Specialized domain knowledge needed<br>• Can run in parallel<br>• Distinct security boundaries |

### Progression Strategy

1.  **Tool:** Single API integration.
2.  **Workflow:** 3-5 related APIs, linear flow.
3.  **Agent:** Dynamic multi-step task, single domain (5-10 tools).
4.  **Sub-Agents:** Cross-domain coordination (>10 tools/agent).

---

## Guidance for Humans and Coding Agents

> **AI Coding Agents**: Read this section before generating or modifying any code in this directory.

### Folder Structure Rules

| ✅ DO | ❌ DON'T |
|-------|----------|
| Create a self-contained directory `agents/<agent_name>/` for new agents | Add loose files directly to `agents/` |
| Include `README.md` and `input_output_contract.md` in your agent directory | Create an agent without documentation |
| Create a nested package `agents/<agent_name>/<agent_package>/` for implementation | Put all code in a single flat file |
| Put agent-specific tools in `agents/<agent_name>/<agent_package>/tools.py` | Place agent-specific tools in `agents/common/tools/` |
| Follow the `paint_agent/` structure as the canonical example | Follow the `product_agent/` or `router_agent/` patterns (legacy, minimal) |

### Before Building New Tools or Services

| ✅ DO | ❌ DON'T |
|-------|----------|
| Check `agents/common/tools/` for existing shared tools | Duplicate functionality that exists in `common/` |
| Check `agents/common/utils/` for session management (`BigTableSessionServices.py`, `FileSessionUtils.py`, `universal.py`) | Build custom session/state management |
| Reuse `agents/common/utils/LangsmithPlugins.py` for tracing | Create new tracing implementations |

### Code Standards

| ✅ DO | ❌ DON'T |
|-------|----------|
| Use `google.adk.agents.LlmAgent` for agent definitions | Use custom agent base classes |
| Define a `create_<agent_name>_agent()` factory function | Instantiate agents inline |
| Keep prompts in a dedicated `config.py` or `prompts.py` | Inline large prompt strings in `agent.py` |
| Export `root_agent` at module level for API server compatibility | Forget to export the agent instance |
| Place tests in `agents/tests/` or `agents/<agent_name>/tests/` | Scatter tests elsewhere |

### Infrastructure Protection

| ✅ DO | ❌ DON'T |
|-------|----------|
| Treat `agents/common/` as **read-only** unless you have explicit approval | Modify shared utils/tools to fit a single agent's needs |
| Create local wrappers in your agent directory if you need custom behavior | Change shared code that could break other agents |