"""
ADK Audit Plugin for capturing LLM call metrics and tool routing decisions.

This plugin implements the ADK BasePlugin interface to intercept model callbacks
and capture audit metrics for BigQuery logging via AuditContext.
"""
import time
import logging
from typing import Dict, Any

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.tools import BaseTool, ToolContext

from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditContext import AuditContext
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditMetricsCaptureUtils import AuditMetricsCaptureUtils

logger = logging.getLogger(__name__)


class AdkAuditPlugin(BasePlugin):
    """
    Captures ADK agent execution metrics for audit logging.
    
    This plugin intercepts LLM model callbacks to capture:
    - Model name and hyperparameters
    - Token usage (input, output, thinking tokens)
    - Inference latency
    - Tool routing decisions (from LLM response)
    - Tool execution inputs and outputs (truncated to 200 chars)

    All metrics are stored in AuditContext for asynchronous BigQuery logging.
    Failures in this plugin are isolated and do not affect agent execution.
    """
    
    def __init__(self):
        """Initialize the plugin with timing state storage."""
        super().__init__(name="adk_audit_plugin")
        self._timing_state: Dict[str, Dict[str, Any]] = {}
        self._tool_state: Dict[str, Dict[str, Any]] = {}  # Tool execution state
        logger.info("[AdkAuditPlugin] Initialized")
    
    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> None:
        """
        Capture LLM call initiation and hyperparameters.
        
        Args:
            callback_context: Context with invocation_id for correlation
            llm_request: LLM request containing model config and hyperparameters
        """
        try:
            invocation_id = callback_context.invocation_id
            
            # Extract hyperparameters from GenerateContentConfig
            hyperparams = {}
            if hasattr(llm_request, 'config') and llm_request.config:
                config = llm_request.config
                
                # Core sampling parameters
                for param in ['temperature', 'max_output_tokens', 'top_p', 'top_k']:
                    value = getattr(config, param, None)
                    if value is not None:
                        hyperparams[param] = value
                
                # Thinking config (for reasoning models)
                thinking_config = getattr(config, 'thinking_config', None)
                if thinking_config:
                    thinking_budget = getattr(thinking_config, 'thinking_budget', None)
                    if thinking_budget is not None:
                        hyperparams['thinking_budget'] = thinking_budget
            
            # Store timing context for correlation in after_model_callback
            self._timing_state[invocation_id] = {
                'model_call_start': time.time(),
                'hyperparams': hyperparams,
                'model_name': llm_request.model if hasattr(llm_request, 'model') else 'unknown'
            }
            
            logger.debug(f"[AdkAuditPlugin] Started timing for {invocation_id}, model={llm_request.model}")
            
        except Exception as e:
            # Isolate errors - do not break agent execution
            logger.error(f"[AdkAuditPlugin] Error in before_model_callback: {e}", exc_info=True)
    
    async def after_model_callback(
        self, *, callback_context: CallbackContext, llm_response: LlmResponse
    ) -> None:
        """
        Capture LLM response metrics and tool routing decisions.
        
        Args:
            callback_context: Context with invocation_id for correlation
            llm_response: LLM response containing usage metadata and tool routing
        """
        try:
            invocation_id = callback_context.invocation_id
            
            # Retrieve timing context
            timing_ctx = self._timing_state.pop(invocation_id, None)
            if not timing_ctx:
                logger.warning(f"[AdkAuditPlugin] No timing context for {invocation_id} - metric skipped")
                return
            
            # Calculate latency in milliseconds
            latency_ms = (time.time() - timing_ctx['model_call_start']) * 1000
            
            # Extract token counts and additional metadata from GenerateContentResponseUsageMetadata
            input_tokens = 0
            output_tokens = 0
            thinking_tokens = 0
            cached_tokens = 0
            total_tokens = 0
            
            usage = getattr(llm_response, 'usage_metadata', None)
            if usage:
                input_tokens = getattr(usage, 'prompt_token_count', 0) or 0
                output_tokens = getattr(usage, 'candidates_token_count', 0) or 0
                thinking_tokens = getattr(usage, 'thoughts_token_count', 0) or 0
                cached_tokens = getattr(usage, 'cached_content_token_count', 0) or 0
                total_tokens = getattr(usage, 'total_token_count', 0) or 0
            else:
                logger.warning(f"[AdkAuditPlugin] Missing usage_metadata for {invocation_id} - tokens set to 0")
            
            # Extract tool routing decisions from Content.parts[].function_call (NOT function execution)
            tools = []
            if hasattr(llm_response, 'content') and llm_response.content:
                parts = getattr(llm_response.content, 'parts', None)
                
                # Validate parts exists and is iterable
                if parts and hasattr(parts, '__iter__'):
                    try:
                        for part in parts:
                            # Check if this part has a function_call
                            fc = getattr(part, 'function_call', None)
                            if fc and hasattr(fc, 'name'):
                                # Only capture tool name (NOT args per user request)
                                tools.append({
                                    'tool_name': fc.name
                                })
                    except Exception as fc_error:
                        logger.warning(f"[AdkAuditPlugin] Error parsing function_calls for {invocation_id}: {fc_error}")
                        tools = []  # Reset to empty on malformed data
            
            # Build ModuleDetail-compatible metric
            metric = {
                'name': 'adk_router_agent_llm_call',
                'model_name': timing_ctx['model_name'],
                'prompt_version': 'v1',
                'hyperparams': timing_ctx['hyperparams'],
                'tools': tools,
                'input_tokens': str(input_tokens),
                'output_tokens': str(output_tokens),
                'thinking_tokens': str(thinking_tokens),
                'response_time_ms': latency_ms,
                'additional_details': {
                    'invocation_id': invocation_id,
                    'agent_name': 'router_agent',
                    'metric_type': 'adk_llm_call',
                    'cached_content_tokens': str(cached_tokens),
                    'total_tokens': str(total_tokens)
                }
            }
            
            # Store in AuditContext for BigQuery logging
            AuditContext.add_module_metric(metric)
            
            logger.info(
                f"[AdkAuditPlugin] Captured metric for {invocation_id}: "
                f"{input_tokens} input + {output_tokens} output + {thinking_tokens} thinking tokens, "
                f"{len(tools)} tool routing decisions, "
                f"{round(latency_ms, 2)}ms latency"
            )
            
        except Exception as e:
            # Isolate errors - do not break agent execution
            logger.error(f"[AdkAuditPlugin] Error in after_model_callback: {e}", exc_info=True)

    async def before_tool_callback(
        self, *, tool: BaseTool, tool_args: Dict[str, Any], tool_context: ToolContext
    ) -> None:
        """
        Capture tool execution start time and input arguments.

        Args:
            tool: The tool being executed
            tool_args: Arguments passed to the tool
            tool_context: Context with invocation_id for correlation
        """
        try:
            invocation_id = tool_context.invocation_id
            tool_key = f"{invocation_id}_{tool.name}"

            # Store tool start time and truncated input
            self._tool_state[tool_key] = {
                'tool_start': time.time(),
                'tool_name': tool.name,
                'tool_input': AuditMetricsCaptureUtils.truncate_for_audit(tool_args),
                'invocation_id': invocation_id
            }

            logger.debug(f"[AdkAuditPlugin] Started tool timing for {tool.name} in {invocation_id}")

        except Exception as e:
            # Isolate errors - do not break agent execution
            logger.error(f"[AdkAuditPlugin] Error in before_tool_callback: {e}", exc_info=True)

    async def after_tool_callback(
        self, *, tool: BaseTool, tool_args: Dict[str, Any], result: Dict[str, Any], tool_context: ToolContext
    ) -> None:
        """
        Capture tool execution metrics including latency and truncated outputs.

        Args:
            tool: The tool that was executed
            tool_args: Arguments passed to the tool
            result: The tool execution result
            tool_context: Context with invocation_id for correlation
        """
        try:
            invocation_id = tool_context.invocation_id
            tool_key = f"{invocation_id}_{tool.name}"

            # Retrieve tool state
            tool_state = self._tool_state.pop(tool_key, None)
            if not tool_state:
                logger.warning(f"[AdkAuditPlugin] No tool state for {tool.name} in {invocation_id} - metric skipped")
                return

            # Calculate latency in milliseconds
            latency_ms = (time.time() - tool_state['tool_start']) * 1000

            # Build tool execution metric
            metric = {
                'name': f'adk_tool_execution_{tool.name}',
                'model_name': 'tool_execution',
                'prompt_version': 'v1',
                'hyperparams': {},
                'tools': [{'tool_name': tool.name}],
                'input_tokens': '0',
                'output_tokens': '0',
                'thinking_tokens': '0',
                'response_time_ms': latency_ms,
                'additional_details': {
                    'invocation_id': invocation_id,
                    'metric_type': 'adk_tool_execution',
                    'tool_name': tool.name,
                    'tool_input': tool_state['tool_input'],
                    'tool_output': AuditMetricsCaptureUtils.truncate_for_audit(result)
                }
            }

            # Store in AuditContext for BigQuery logging
            AuditContext.add_module_metric(metric)

            logger.info(
                f"[AdkAuditPlugin] Captured tool metric for {tool.name} in {invocation_id}: "
                f"{round(latency_ms, 2)}ms latency"
            )

        except Exception as e:
            # Isolate errors - do not break agent execution
            logger.error(f"[AdkAuditPlugin] Error in after_tool_callback: {e}", exc_info=True)

