"""
Arch 3 — Postsale sub-agent (A2A peer)
Wraps the standalone CustomerServiceRouter for order/return/store questions.

Serve with:
  uvicorn arch3_a2a_planner_entry.postsale_a2a.agent:a2a_app --host localhost --port 8002
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from google.adk.a2a.utils.agent_to_a2a import to_a2a
from postsale_agent.agent import code_pipeline_agent

root_agent = code_pipeline_agent
root_agent.name = "PostsaleSubAgent"

a2a_app = to_a2a(root_agent, port=int(os.environ.get("POSTSALE_A2A_PORT", 8081)))
