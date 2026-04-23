import logging
import uuid
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from com.homedepot.magic_apron_assistant.utils.audit_utils.AuditContext import AuditContext
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestProcessingUtils import RequestProcessingUtils

logger = logging.getLogger(__name__)
class RequestContextMiddleware(BaseHTTPMiddleware):

    async def dispatch(self, request: Request, call_next):
        try:
            # Extract trace ID / Set request timestamp
            request_id = self._extract_trace_id(request)
            RequestContext.set_request_id(request_id)
            # Extract forced trace flag
            forced_trace = request.headers.get('x-langsmith-force-trace-maa', 'false')
            RequestContext.set_forced_trace(forced_trace.lower() == 'true')

            # Extract the variant name cookie
            x_maa_tt_search_cookie = RequestProcessingUtils.read_x_maa_tt_search_cookie(request)
            RequestContext.set_maa_variant_name(x_maa_tt_search_cookie)

            # Extract the traffic type cookie
            x_maa_traffic_type_cookie = RequestProcessingUtils.read_x_maa_traffic_type(request)
            RequestContext.set_traffic_type(x_maa_traffic_type_cookie)
            RequestContext.set_received_timestamp()

            # Process request
            response = await call_next(request)
            return response

        except Exception as e:
            logger.error(f"Middleware error: {e}")
            raise e
        finally:
            RequestContext.clear()
            AuditContext.clear()



    def _extract_trace_id(self, request: Request) -> str:
        """Extract trace ID from x-cloud-trace-context header or generate UUID."""
        try:
            header_value = request.headers.get('x-cloud-trace-context')
            if header_value:
                main_part = header_value.split(';')[0]
                if '/' in main_part:
                    trace_id, span_id = main_part.split('/', 1)
                    trace_id = trace_id.strip()
                    span_id = span_id.strip()
                    if trace_id and span_id:
                        return f"{trace_id}-{span_id}"
                    elif trace_id:
                        return trace_id
                else:
                    trace_id = main_part.strip()
                    if trace_id:
                        return trace_id
        except Exception:
            pass  # Fall through to UUID generation

        # Fallback to UUID if header is missing, invalid, or any exception occurred
        return str(uuid.uuid4())


