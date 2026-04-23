"""
Utility functions for capturing and recording module metrics for audit logging.
"""
import logging
from typing import Any, List
from langchain_core.messages import AIMessage

from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditContext import AuditContext

logger = logging.getLogger(__name__)


class AuditMetricsCaptureUtils:
    """Utility class for capturing module metrics across different agent types."""
    
    @staticmethod
    def truncate_for_audit(data: Any, max_length: int = 200) -> str:
        """
        Truncate data to a maximum length for audit logging.
        Shows first 100 and last 100 characters if data exceeds max_length.

        Args:
            data: The data to truncate (will be converted to string)
            max_length: Maximum length before truncation (default: 200)

        Returns:
            Truncated string representation of the data
        """
        try:
            if data is None:
                return ""
            data_str = str(data)
            if len(data_str) > max_length:
                return data_str[:100] + " ... " + data_str[-100:]
            return data_str
        except Exception:
            return ""

    @staticmethod
    def capture_agent_metrics(
        model_agent: Any,
        module_name: str,
        model_name: str,
        messages: List[Any],
        latency_ms: List[float],
        prompt_version: str = "v1",
        caller_function: str = None
    ) -> None:
        """
        Generic function to capture agent metrics for audit logging.
        Can be reused across all agent types (ProductAgent, future langgraph agents).
        Emits one metric per AIMessage to capture individual LLM calls with requested tools and token usage.
        
        Args:
            module_name: Name of the module/agent (e.g., 'product_agent_invoke')
            model_name: Name of the AI model used
            messages: Response from the LLM containing messages and metadata
            latency_ms: Response time in milliseconds
            hyperparams: Model hyperparameters (temperature, max_tokens, etc.)
            prompt_version: Version of the prompt (default: 'v1')
            caller_function: Name of the calling function for traceability (optional)
        """
        try:
            hyperparams = {
                'temperature': getattr(model_agent, 'temperature', None),
                'max_output_tokens': getattr(model_agent, 'max_output_tokens', None),
                'top_p': getattr(model_agent, 'top_p', None),
                'top_k': getattr(model_agent, 'top_k', None),
                'thinking_budget': getattr(model_agent, 'thinking_budget', None)
            }
            hyperparams = {k: v for k, v in hyperparams.items() if v is not None}
            for (msg, timing_ms) in zip(messages, latency_ms):
                if isinstance(msg, AIMessage):
                    usage_metadata = getattr(msg, "usage_metadata", {}) or {}
                    input_tokens = usage_metadata.get("input_tokens", 0)
                    output_tokens = usage_metadata.get("output_tokens", 0)
                    total_tokens = usage_metadata.get("total_tokens", 0)
                    input_token_details = usage_metadata.get("input_token_details", {}) or {}
                    output_token_details = usage_metadata.get("output_token_details", {}) or {}
                    thinking_tokens = output_token_details.get("reasoning", 0)
                    
                    # Extract requested tools with their arguments from tool_calls
                    tool_calls_data = []
                    tool_inputs_truncated = []
                    tool_calls = getattr(msg, "tool_calls", None) or []
                    for tc in tool_calls:
                        tool_name = tc.get("name")
                        tool_args = tc.get("args")
                        if tool_name:
                            tool_calls_data.append({
                                "tool_name": tool_name,
                                "tool_args": tool_args
                            })
                            # Capture truncated tool inputs for audit
                            tool_inputs_truncated.append({
                                "tool_name": tool_name,
                                "tool_input": AuditMetricsCaptureUtils.truncate_for_audit(tool_args)
                            })

                    # Determine metric type: LLM tool routing vs. regular response
                    metric_type = "llm_tool_routing" if tool_calls_data else "llm_response"
                    
                    metric = {
                        "name": f"{module_name}_{metric_type}",
                        "model_name": model_name,
                        "prompt_version": prompt_version,
                        "hyperparams": hyperparams or {},
                        "tools": tool_calls_data,
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "thinking_tokens": thinking_tokens,
                        "response_time_ms": timing_ms,
                        "additional_details": {
                            "caller_function": caller_function,
                            "metric_type": metric_type,
                            "input_token_details": input_token_details,
                            "output_token_details": output_token_details,
                            "tool_inputs": tool_inputs_truncated,
                            "total_tokens": total_tokens
                        }
                    }
                    
                    AuditContext.add_module_metric(metric)
                    logger.debug(f"Captured {metric_type} metric for {module_name}: {len(tool_calls_data)} tools requested")
            
        except Exception as metric_error:
            logger.error(f"Failed to capture agent metrics for {module_name}: {metric_error}")

    # New unified function for prompt inference metric capture (PromptUtils)
    @staticmethod
    def capture_prompt_inference_metrics(
        model: Any,
        response: Any,
        latency_ms: float,
        default_module_name: str,
        caller_function: str | None = None,
        prompt_version: str = "v1"
    ) -> None:
        """Capture metrics for a single prompt-based LLM invocation.

        This consolidates the inline logic previously in PromptUtils.
        """
        try:
            # Extract model name
            model_name = getattr(model, 'model_name', 'unknown')
            # Usage metadata pattern (LangChain / custom)
            usage_metadata = getattr(response, 'usage_metadata', {}) or {}
            input_tokens = usage_metadata.get('input_tokens') or usage_metadata.get('inputTokenCount') or 0
            output_tokens = usage_metadata.get('output_tokens') or usage_metadata.get('outputTokenCount') or 0
            thinking_tokens = 0
            output_token_details = usage_metadata.get('output_token_details') or {}
            if isinstance(output_token_details, dict):
                thinking_tokens = output_token_details.get('reasoning', 0)

            # Hyperparameters from model
            hyperparams = {
                'temperature': getattr(model, 'temperature', None),
                'max_output_tokens': getattr(model, 'max_output_tokens', None),
                'top_p': getattr(model, 'top_p', None),
                'top_k': getattr(model, 'top_k', None),
                'thinking_budget': getattr(model, 'thinking_budget', None)
            }
            hyperparams = {k: v for k, v in hyperparams.items() if v is not None}

            metric = {
                'name': default_module_name,
                'model_name': model_name,
                'prompt_version': prompt_version,
                'hyperparams': hyperparams,
                'tools': [],
                'input_tokens': input_tokens,
                'output_tokens': output_tokens,
                'thinking_tokens': thinking_tokens,
                'response_time_ms': latency_ms,
                'additional_details': {'caller_function': caller_function}
            }
            AuditContext.add_module_metric(metric)
        except Exception as metric_error:
            logger.error(f"Failed to capture prompt inference metrics: {metric_error}", exc_info=True)

    @staticmethod
    def capture_http_call_metric(
        url: str,
        method: str,
        latency_ms: float,
        status_code: int | None = None,
        request_body: Any = None,
        response_body: Any = None
    ) -> None:
        """Capture HTTP call metrics for audit logging.
        
        Args:
            url: The URL of the HTTP request
            method: HTTP method (GET, POST, etc.)
            latency_ms: Request latency in milliseconds
            status_code: HTTP response status code (0 for connection failures, None if not captured)
            request_body: The request body (for POST requests), will be truncated
            response_body: The response body, will be truncated
        """
        try:
            metric = {
                "url": url,
                "method": method,
                "latency_ms": latency_ms,
                "status_code": status_code
            }

            # Add truncated request body for POST requests
            if method == "POST" and request_body is not None:
                metric["request_body"] = AuditMetricsCaptureUtils.truncate_for_audit(request_body)

            # Add truncated response body
            if response_body is not None:
                metric["response_body"] = AuditMetricsCaptureUtils.truncate_for_audit(response_body)

            AuditContext.add_http_call_metric(metric)
        except Exception as audit_error:
            logger.warning(f"Failed to capture HTTP audit metric: {audit_error}")
