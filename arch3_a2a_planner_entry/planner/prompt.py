"""Router instructions for the Arch3 Planner agent."""

from planner_assistant_prompt import PLANNER_ASSISTANT_INSTRUCTION

_PRESALE = "PresaleSubAgent"
_POSTSALE = "PostsaleSubAgent"


def _build() -> str:
    """Adapt the company planner prompt for A2A sub-agent delegation.

    - Replaces tool names with sub-agent names.
    - Rewrites tool-calling language ("Call `X` tool") to agent-transfer
      language ("Delegate to `X`"), matching how ADK's AutoFlow works:
      the LLM emits transfer_to_agent(agent_name=...) rather than a direct
      function call.
    """
    prompt = PLANNER_ASSISTANT_INSTRUCTION.replace(
        "magic_apron_retrieval", _PRESALE
    ).replace("post_sales_retrieval", _POSTSALE)

    # Action lines in few-shot examples
    prompt = prompt.replace(
        f"→ Action: Call `{_PRESALE}` tool",
        f"→ Action: Delegate to `{_PRESALE}`",
    ).replace(
        f"→ Action: Call `{_POSTSALE}` tool",
        f"→ Action: Delegate to `{_POSTSALE}`",
    )
    # Step 5 bullet points
    prompt = prompt.replace(
        f"Use `{_PRESALE}` tool",
        f"Delegate to `{_PRESALE}`",
    ).replace(
        f"Use `{_POSTSALE}` tool",
        f"Delegate to `{_POSTSALE}`",
    )
    # "Routing Instructions" section
    prompt = prompt.replace(
        f"Use the `{_PRESALE}` tool",
        f"Delegate to `{_PRESALE}`",
    ).replace(
        f"Use the `{_POSTSALE}` tool",
        f"Delegate to `{_POSTSALE}`",
    )
    # Inline lowercase: "call `X`" → "delegate to `X`"
    prompt = prompt.replace(
        f"call `{_PRESALE}`",
        f"delegate to `{_PRESALE}`",
    ).replace(
        f"call `{_POSTSALE}`",
        f"delegate to `{_POSTSALE}`",
    )
    # Classification headings
    prompt = prompt.replace(
        f"### Pre-Sales (Use `{_PRESALE}` tool)",
        f"### Pre-Sales (Delegate to `{_PRESALE}`)",
    ).replace(
        f"### Post-Sales (Use `{_POSTSALE}` tool)",
        f"### Post-Sales (Delegate to `{_POSTSALE}`)",
    )
    # Never list
    prompt = prompt.replace(
        f"ALWAYS call `{_PRESALE}` or `{_POSTSALE}`",
        f"ALWAYS delegate to `{_PRESALE}` or `{_POSTSALE}`",
    )
    return prompt


ROUTER_INSTRUCTIONS = _build()
