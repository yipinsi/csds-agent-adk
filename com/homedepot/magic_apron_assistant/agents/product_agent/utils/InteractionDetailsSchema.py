from __future__ import annotations
from typing import Any, Dict, Optional,List
from pydantic import BaseModel, Field, model_validator

from com.homedepot.magic_apron_assistant.constants.Constants import WORK_FLOW_TYPE, AGENT_TYPE, AGENT_VERSION

class AIStep(BaseModel):
    ai_message: Dict[str, Any]
    agent_order: int

class ToolStep(BaseModel):
    tool_name: Optional[str] = None
    tool_message: Dict[str, Any]
    agent_order: int
    tool_order: int

class InteractionDetailsSchema(BaseModel):
    """
    Bigtable column family.
    """
    work_flow_type: str = WORK_FLOW_TYPE
    agent_type: str = AGENT_TYPE
    agent_version: str = AGENT_VERSION

    human_message: Dict[str, Any]
    ai_messages: Optional[List[AIStep]] = None
    tool_messages: Optional[List[ToolStep]] = None
    agent_message: Optional[Dict[str, Any]] = None

    @model_validator(mode="before")
    @classmethod
    def _from_chat_history(cls, chat: Any):
        # If already formatted dict
        if isinstance(chat, dict):
            return chat

        # If a list of LangChain messages, parse it
        if isinstance(chat, list) and chat:
            human: Optional[Dict[str, Any]] = None
            ai: Optional[List[Dict[str, Any]]] = []
            tool: Optional[List[Dict[str, Any]]] = []
            agent: Optional[Dict[str, Any]] = None

            def msg_type(m: Any) -> str:
                t = getattr(m, "type", None)
                if isinstance(t, str) and t:
                    return t.lower()
                nm = type(m).__name__.lower()
                if "human" in nm: return "human"
                if "tool" in nm: return "tool"
                if "ai" in nm: return "ai"
                return nm

            agent_order = 0
            tool_order: Dict[int, int] = {}

            for i, msg in enumerate(chat):
                name = msg_type(msg)
                msg_dict = msg.__dict__
                if name == "human":
                    human = msg_dict
                elif name == "ai":
                    fn_call = msg_dict.get("additional_kwargs", {}).get("function_call")
                    if fn_call:
                        agent_order += 1
                        ai.append({"ai_message":msg_dict,
                                   "agent_order":agent_order
                        })
                        tool_order.setdefault(agent_order, 0)
                    else:
                        agent = msg_dict
                elif name == "tool":
                    tool_order[agent_order] = tool_order.get(agent_order, 0) + 1
                    tool.append({"tool_name":msg_dict.get("name", ""),
                                  "tool_message":msg_dict,
                                  "agent_order":agent_order,
                                  "tool_order":tool_order[agent_order]
                    })

            return {
                "work_flow_type": WORK_FLOW_TYPE,
                "agent_type": AGENT_TYPE,
                "agent_version": AGENT_VERSION,
                "human_message": human,
                "ai_messages": ai,
                "tool_messages": tool,
                "agent_message": agent,
            }

        # other - let pydantic raise an error
        return chat

    @classmethod
    def from_chat_history(cls, chat: List[Any]) -> "InteractionDetailsSchema":
        return cls.model_validate(chat)