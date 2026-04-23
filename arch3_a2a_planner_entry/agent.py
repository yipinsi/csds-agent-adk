"""
Arch 3 — A2A Planner Router (multi-agent, 3 agents)
=====================================================
A silent router LlmAgent (temperature=0, tiny budget) sits at the root
and decides which specialist sub-agent to hand the conversation to.
The two sub-agents are self-contained peers — neither knows about the other.

Topology:
  planner (root)
  ├── presale_sub  (MAA RouterAgent)
  └── postsale_sub (CustomerServiceRouter)

Hand-off rule:
  • Product discovery / "what should I buy" / specs / project guides
    → transfer_to_agent("PresaleSubAgent")
  • Everything else (orders, returns, stores, smalltalk)
    → transfer_to_agent("PostsaleSubAgent")
"""

from arch3_a2a_planner_entry.planner.agent import (
    root_agent,
)  # noqa: F401 — re-exported for ADK discovery

__all__ = ["root_agent"]
