"""
Arch 3 — Postsale sub-agent (A2A peer)
Wraps the standalone CustomerServiceRouter for order/return/store questions.
"""

import os
from dotenv import load_dotenv

load_dotenv(".localenv")

from postsale_agent.agent import code_pipeline_agent

# Expose as a named sub-agent so the planner can reference it by name.
root_agent = code_pipeline_agent
root_agent.name = "PostsaleSubAgent"
