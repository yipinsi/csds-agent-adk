"""
Arch 4 — A2A Postsale Entry (multi-agent, 2 agents)
=====================================================
The postsale agent IS the root.  It handles all order/return/store work
itself and only transfers to the presale sub-agent when the user asks a
product-discovery question.

Topology:
  entry / postsale (root)
  └── presale_sub  (MAA RouterAgent)

Hand-off rule:
  • Product discovery / "what should I buy" / specs / project guides
    → transfer_to_agent("PresaleSubAgent")
  • Everything else: handled directly by the postsale agent
"""

from arch4_a2a_postsale_entry.entry.agent import (
    root_agent,
)  # noqa: F401 — re-exported for ADK discovery

__all__ = ["root_agent"]
