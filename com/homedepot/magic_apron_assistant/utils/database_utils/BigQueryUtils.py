import json
import logging
import re
from datetime import datetime, timezone

from google.cloud import bigquery
from pydantic import ValidationError

from com.homedepot.magic_apron_assistant.utils.audit_utils.models.AuditLogModel import AuditLogEntry, ModuleDetail
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.validators.UserFeedbackDetailsInput import UserFeedbackDetailsInput

logger = logging.getLogger(__name__)


class BigQueryUtils:
    _instance = None
    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):
            if not ConfigurationManagerUtils.config_data:
                raise ValueError(
                    "ConfigurationManagerUtils is not initialized. Call initialize() before using BigQueryUtils.")

            self.config = ConfigurationManagerUtils.config_data
            gcp_config = self.config.get('gcp', {})
            bigquery_config = gcp_config.get('bigquery', {})
            
            self.client = bigquery.Client(gcp_config.get('project'))
            self.dataset = self.client.dataset(bigquery_config.get('dataset'))
            self.user_conversation_details_table = self.dataset.table(
                bigquery_config.get('user_conversation_details_table'))
            self.user_feedback_details_table = self.dataset.table(
                bigquery_config.get('user_feedback_details_table'))
            self.magic_apron_platform_audit_details = self.dataset.table(
                bigquery_config.get('magic_apron_platform_audit_details', 
                'magic_apron_platform_audit_details'))
            self._initialized = True

    @staticmethod
    def convert_url_to_str(obj):
        """
        Recursively converts all 'Url' objects, datetimes, and objects with __dict__ to strings
        within nested structures for serialization.
        """
        if isinstance(obj, dict):
            return {k: BigQueryUtils.convert_url_to_str(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [BigQueryUtils.convert_url_to_str(i) for i in obj]
        elif obj.__class__.__name__ == "Url":
            return str(obj)
        elif isinstance(obj, datetime):
            return obj.isoformat()
        elif hasattr(obj, "__dict__"):
            return BigQueryUtils.convert_url_to_str(vars(obj))
        else:
            return obj

    @staticmethod
    def sanitize_for_bigquery(value):
        """
        Sanitize string values to ensure they are valid UTF-8 for BigQuery.
        """
        if value is None:
            return ""

        if not isinstance(value, str):
            value = str(value)

        # Remove or replace problematic Unicode characters
        # This removes Unicode replacement characters and other non-printable characters
        sanitized = re.sub(r'[\ufffd\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]', '', value)

        # Ensure valid UTF-8 encoding
        try:
            # Try to encode/decode to catch any remaining issues
            sanitized = sanitized.encode('utf-8', errors='ignore').decode('utf-8')
        except UnicodeError:
            # Fallback: keep only ASCII characters
            sanitized = re.sub(r'[^\x20-\x7E]', '', sanitized)
            logger.warning(f"Had to fallback to ASCII-only for value: {value[:100]}...")

        return sanitized

    @staticmethod
    def sanitize_json_for_bigquery(obj):
        """
        Recursively sanitize a JSON object to ensure all string values are BigQuery-compatible.
        """
        if isinstance(obj, dict):
            return {key: BigQueryUtils.sanitize_json_for_bigquery(value) for key, value in obj.items()}
        elif isinstance(obj, list):
            return [BigQueryUtils.sanitize_json_for_bigquery(item) for item in obj]
        elif isinstance(obj, str):
            return BigQueryUtils.sanitize_for_bigquery(obj)
        else:
            return obj

    @staticmethod
    def safe_json_dumps(obj):
        """
        Safely convert object to JSON string with proper UTF-8 handling.
        """
        try:
            # First sanitize the object
            sanitized_obj = BigQueryUtils.sanitize_json_for_bigquery(obj)
            # Then convert to JSON with ensure_ascii=False to preserve UTF-8
            return json.dumps(sanitized_obj, indent=4, ensure_ascii=False)
        except (TypeError, ValueError) as e:
            logger.error(f"Failed to serialize object to JSON: {e}")
            return json.dumps({"error": "Failed to serialize data"}, ensure_ascii=False)

    @staticmethod
    def format_intent_as_string(intent):
        """
        Format intent into a string if it isn't already.
        Handles None, dict, list, and other types.
        """
        if intent is None:
            return ""
        if isinstance(intent, str):
            return intent
        if isinstance(intent, list):
            return ", ".join(set(intent))
        if isinstance(intent, dict):
            try:
                return json.dumps(intent, ensure_ascii=False)
            except (TypeError, ValueError):
                return str(intent)
        return str(intent)

    @staticmethod
    async def log_user_conversation_details(validated_input_data, final_output, model_name, reformulated_question,
                                            summarized_answer, intent, request_context):
        try:
            # Sanitize input parameters once at the beginning
            clean_final_output = BigQueryUtils.sanitize_json_for_bigquery(final_output)
            clean_model_name = BigQueryUtils.sanitize_for_bigquery(model_name)
            clean_reformulated_question = BigQueryUtils.sanitize_for_bigquery(reformulated_question)
            clean_summarized_answer = BigQueryUtils.sanitize_for_bigquery(summarized_answer)
            clean_item_id = BigQueryUtils.sanitize_for_bigquery(validated_input_data.questionContext.itemId)
            clean_customer_type= BigQueryUtils.sanitize_for_bigquery(request_context.get("customer_type", ""))
            # Setting few fields useful for A/B testing metrics
            clean_final_output["maa_version"] = BigQueryUtils.sanitize_for_bigquery(ConfigurationManagerUtils.get_version())
            clean_final_output["maa_variant_name"] = BigQueryUtils.sanitize_for_bigquery(request_context.get("maa_variant_name"))
            clean_final_output["maa_traffic_type"] = BigQueryUtils.sanitize_for_bigquery(request_context.get("maa_traffic_type"))
            clean_final_output["request_id"] = BigQueryUtils.sanitize_for_bigquery(request_context.get("request_id",""))
            received_timestamp = request_context.get("received_timestamp", datetime.now(timezone.utc).isoformat())

            # Use the clean data throughout
            user_context = clean_final_output.get("userContext", {})
            user_identities = user_context.get("userIdentities", {})
            page_context = clean_final_output.get("pageContext", {})
            env = ConfigurationManagerUtils.environment_details

            bigquery_input_details = {
                "mcvis_id": user_identities.get("mcvisId", ""),
                "svoc_id": user_identities.get("svocId", ""),
                "user_question": clean_final_output.get("responseSummary", {}).get("userQuestion", ""),
                "reformulated_user_question": clean_reformulated_question,
                "summarized_answers": clean_summarized_answer,
                "page_type": page_context.get("pageType", ""),
                "item_id": clean_item_id,
                "referrer_page": page_context.get("referrerPage", ""),
                "last_updated": page_context.get("timestamp", ""),
                "received_timestamp": received_timestamp,
                "session_id": user_context.get("sessionId", ""),
                "store_id": user_context.get("storeId", ""),
                "zip_code": user_context.get("zipCode", ""),
                "device_type": user_context.get("deviceType", ""),
                "language_code": user_context.get("language", ""),
                "output_details": json.dumps(clean_final_output, indent=4, ensure_ascii=False),
                "model_name": clean_model_name,
                "intent": BigQueryUtils.format_intent_as_string(intent),
                "env":env,
                "customer_type": clean_customer_type
            }

            bigquery_input = [bigquery_input_details]
            job_exec_info = BigQueryUtils._instance.client.insert_rows_json(
                BigQueryUtils._instance.user_conversation_details_table, bigquery_input)

            if not job_exec_info:  # Empty list means success
                logger.info(
                    f"Data inserted successfully in BigQuery Table {BigQueryUtils._instance.user_conversation_details_table}.")
            else:
                logger.error(f"Failed to insert data into BigQuery table. Errors: {job_exec_info}")

        except Exception as e:
            logger.exception(f"Exception in BigQuery log_user_conversation_details: {e}", exc_info=True)

    @staticmethod
    async def log_user_feedback_details(validated_input_data, model_name,request_id,request_context):
        try:
            # Sanitize input parameter once at the beginning
            clean_validated_input_data = BigQueryUtils.sanitize_json_for_bigquery(validated_input_data)
            clean_model_name = BigQueryUtils.sanitize_for_bigquery(model_name)
            clean_request_id = BigQueryUtils.sanitize_for_bigquery(request_id)
            clean_customer_type = BigQueryUtils.sanitize_for_bigquery(request_context.get("customer_type", ""))
            # Use the clean data throughout
            user_context = clean_validated_input_data.get("userContext", {})
            user_identities = user_context.get("userIdentities", {})
            page_context = clean_validated_input_data.get("pageContext", {})
            question_context = clean_validated_input_data.get("questionContext", {})
            response_summary = clean_validated_input_data.get("responseSummary", {})
            related_content = clean_validated_input_data.get("relatedContent", {})
            feedback_summary = clean_validated_input_data.get("feedbackSummary", {})

            # Get version and variant from config/context and sanitize
            clean_version_name = BigQueryUtils.sanitize_for_bigquery(ConfigurationManagerUtils.get_version())
            clean_maa_variant_name = BigQueryUtils.sanitize_for_bigquery(request_context.get("maa_variant_name"))

            # Construct output_details JSON
            output_details_dict = {
                "AssistantSummary": {
                    "userContext": user_context,
                    "pageContext": page_context,
                    "questionContext": question_context,
                    "responseSummary": response_summary,
                    "relatedContent": related_content
                },
                "metadata": {"version": clean_version_name},
            }
            output_details_dict = BigQueryUtils.convert_url_to_str(output_details_dict)
            output_details_json = json.dumps(output_details_dict, ensure_ascii=False)

            # Determine item_id based on page type
            item_id = question_context.get("itemId") if (page_context.get("pageType") == "PIP") else ""

            # Mapping for BigQuery input
            bigquery_input_details = UserFeedbackDetailsInput(
                mcvis_id=user_identities.get("mcvisId", ""),
                request_id=clean_request_id,
                svoc_id=user_identities.get("svocId", ""),
                session_id=user_context.get("sessionId", ""),
                store_id=user_context.get("storeId", ""),
                zip_code=user_context.get("zipCode", ""),
                device_type=user_context.get("deviceType", ""),
                language_code=user_context.get("language", ""),
                page_type=page_context.get("pageType", ""),
                referrer_page=page_context.get("referrerPage", ""),
                item_id=item_id,
                last_updated=page_context.get("timestamp", None),
                received_timestamp=datetime.now(timezone.utc).isoformat(),
                user_question=question_context.get("userQuestion", ""),
                summary_answer=response_summary.get("summaryAnswer", ""),
                output_details=output_details_json,
                feedback_type=feedback_summary.get("feedbackType", ""),
                feedback_aspects=feedback_summary.get("feedbackAspects", ""),
                feedback_message=feedback_summary.get("feedbackMessage", ""),
                feedback_source=feedback_summary.get("feedbackSource", ""),
                maa_variant_name=clean_maa_variant_name,
                model_name=clean_model_name,
                customer_type=clean_customer_type
            )

            bigquery_input = [BigQueryUtils.convert_url_to_str(bigquery_input_details.model_dump())]
            job_exec_info = BigQueryUtils._instance.client.insert_rows_json(
                BigQueryUtils._instance.user_feedback_details_table, bigquery_input)

            # Improved error handling
            if not job_exec_info:  # Empty list means success
                logger.info(
                    f"Feedback inserted successfully in BigQuery Table {BigQueryUtils._instance.user_feedback_details_table}.")
            else:
                logger.error(f"Failed to insert feedback data into BigQuery table. Errors: {job_exec_info}")

        except Exception as e:
            logger.error(f"Exception in BigQuery log_user_feedback_details: {ExceptionHandlingUtils.format_traceback(e)}")
            raise e

    @staticmethod
    async def fetch_bigquery_data(project_id, dataset_id, table_id):

       try:

            query = f"""
                WITH latest_dtl AS (
                    SELECT store_number, MAX(last_updated) AS last_updated
                    FROM `{project_id}.{dataset_id}.{table_id}`
                    GROUP BY store_number
                )
                SELECT DISTINCT
                    a.store_number,
                    a.last_updated,
                    a.top_ranked_search_terms
                FROM `{project_id}.{dataset_id}.{table_id}` a
                INNER JOIN latest_dtl b
                    ON a.store_number = b.store_number
                    AND a.last_updated = b.last_updated
                """
            query_job = BigQueryUtils._instance.client.query(query)

            return query_job
       except Exception as e:
            logger.error(ExceptionHandlingUtils.format_traceback(e, "fetch_bigquery_data"))
            return None

    @staticmethod
    async def log_audit_metrics(validated_input_data, final_output, audit_context, request_context):
        try:
            # Reuse existing sanitization logic - same pattern as other methods
            clean_final_output = BigQueryUtils.sanitize_json_for_bigquery(final_output)
            clean_validated_input = BigQueryUtils.sanitize_json_for_bigquery(validated_input_data)

            # Get question metrics and module metrics from AuditContext
            question_metrics = audit_context.get("question_metrics", {})
            module_metrics = audit_context.get("module_metrics", {})
            device_type = audit_context.get("device_type", "")
            device_type = "" if device_type is None else device_type
            clean_customer_type = BigQueryUtils.sanitize_for_bigquery(request_context.get("customer_type", ""))

            user_context = clean_final_output.get("userContext", {})
            user_identities = user_context.get("userIdentities", {})

            application_name = (ConfigurationManagerUtils.config_data.get("config_service", {}).get("application_name", "magic_apron_assistant"))
            application_version = ConfigurationManagerUtils.get_version()

            request_id = request_context.get("request_id", "")
            raw_total_response_time = question_metrics.get("total_response_time_in_ms", "")
            
            if isinstance(raw_total_response_time, (int, float)):
                total_response_time_in_ms = str(raw_total_response_time)
            elif isinstance(raw_total_response_time, str):
                total_response_time_in_ms = str(raw_total_response_time).replace(" ms", "").strip()
            else:
                total_response_time_in_ms = ""

            response_code = str(audit_context.get("response_code", ""))
            x_maa_ttsearch_cookie = request_context.get("maa_variant_name", "")
            x_maa_ttsearch_cookie = "" if x_maa_ttsearch_cookie is None else x_maa_ttsearch_cookie

            x_maa_traffic_type_cookie = request_context.get("maa_traffic_type", "")
            x_maa_traffic_type_cookie = "" if x_maa_traffic_type_cookie is None else x_maa_traffic_type_cookie
            received_timestamp = request_context.get("received_timestamp", datetime.now(timezone.utc).isoformat())

            cookie = {
                "x_maa_ttsearch": x_maa_ttsearch_cookie,
                "x_maa_external_service": x_maa_traffic_type_cookie
            }

            user_question = (
                clean_final_output.get("responseSummary", {}).get("userQuestion")
                or clean_validated_input.get("questionContext", {}).get("userQuestion")
                or ""
            )

            mcvis_id = user_identities.get("mcvisId", "")
            session_id = user_context.get("sessionId", "")
            env = ConfigurationManagerUtils.environment_details


            # Build module_details array with enrichment
            module_details_for_validation = []
            
            for metric in module_metrics:  
                # Auto-enrich additional_details if present
                additional_details = metric.get("additional_details", {})
                if isinstance(additional_details, dict):
                    # Add model_override_used if not present
                    if "model_override_used" not in additional_details:
                        model_override = request_context.get("model_override_name", "")
                        additional_details["model_override_used"] = bool(model_override)

                # Keep raw types for validation
                module_detail_for_validation = {
                    "name": metric.get("name", ""),
                    "model_name": metric.get("model_name", ""),
                    "prompt_version": metric.get("prompt_version", "v1"),
                    "hyperparams": metric.get("hyperparams", {}),
                    "tools": metric.get("tools", []),
                    "input_token_count": metric.get("input_tokens", 0),
                    "output_token_count": metric.get("output_tokens", 0),
                    "thinking_tokens": metric.get("thinking_tokens", 0),
                    "response_time": f"{metric.get('response_time_ms', 0):.2f} ms",
                    "additional_details": additional_details
                }
                module_details_for_validation.append(module_detail_for_validation)

            http_call_metrics = audit_context.get("http_call_metrics", [])
            if isinstance(http_call_metrics, list):
                for http_call in http_call_metrics:
                    if isinstance(http_call, dict):
                        http_module = {
                            "name": http_call.get("url", ""),
                            "model_name": "http_call",
                            "prompt_version": "v1",
                            "hyperparams": {},
                            "tools": [],
                            "input_token_count": 0,
                            "output_token_count": 0,
                            "thinking_tokens": 0,
                            "response_time": f"{http_call.get('latency_ms', 0):.2f} ms",
                            "additional_details": {
                                "status_code": http_call.get("status_code", 0),
                                "method": http_call.get("method", ""),
                                "request_body": http_call.get("request_body", ""),
                                "response_body": http_call.get("response_body", "")
                            }
                        }
                        module_details_for_validation.append(http_module)

            # Validate data with Pydantic model before insertion
            try:
                audit_entry = AuditLogEntry(
                    application_name=application_name,
                    application_version=application_version,
                    application_endpoint=audit_context.get("application_endpoint", ""),
                    cookie=cookie,
                    device_type=device_type,
                    request_id=request_id,
                    mcvis_id=mcvis_id,
                    session_id=session_id,
                    user_question=user_question,
                    total_response_time_in_ms=total_response_time_in_ms,
                    response_code=response_code,
                    module_details=[ModuleDetail(**m) for m in module_details_for_validation],
                    env=env,
                    customer_type=clean_customer_type,
                )
                
                # Convert validated model to dict for BigQuery (with JSON-stringified fields)
                module_details_for_bigquery = []
                for module in audit_entry.module_details:
                    module_details_for_bigquery.append({
                        "name": module.name,
                        "model_name": module.model_name,
                        "prompt_version": module.prompt_version,
                        "hyperparams": BigQueryUtils.safe_json_dumps(module.hyperparams),
                        "tools": BigQueryUtils.safe_json_dumps(module.tools),
                        "input_token_count": module.input_token_count,
                        "output_token_count": module.output_token_count,
                        "thinking_tokens": module.thinking_tokens,
                        "response_time": module.response_time,
                        "additional_details": BigQueryUtils.safe_json_dumps(module.additional_details)
                    })
                
                bigquery_input_details = {
                    "application_name": audit_entry.application_name,
                    "application_version": audit_entry.application_version,
                    "application_endpoint": audit_entry.application_endpoint,
                    "cookie": BigQueryUtils.safe_json_dumps(audit_entry.cookie),
                    "device_type": audit_entry.device_type,
                    "request_id": audit_entry.request_id,
                    "mcvis_id": audit_entry.mcvis_id,
                    "session_id": audit_entry.session_id,
                    "user_question": audit_entry.user_question,
                    "total_response_time_in_ms": audit_entry.total_response_time_in_ms,
                    "timestamp": received_timestamp,
                    "response_code": audit_entry.response_code,
                    "module_details": module_details_for_bigquery,
                    "env": audit_entry.env,
                    "customer_type": clean_customer_type
                }
                
            except ValidationError as e:
                logger.error(f"Audit log validation failed: {e.errors()}")
                raise

            bigquery_input = [bigquery_input_details]

            errors = BigQueryUtils._instance.client.insert_rows_json(
                BigQueryUtils._instance.magic_apron_platform_audit_details, bigquery_input, row_ids=[None]
            )

            if errors:
                logger.error(f"Errors occurred while inserting audit metrics to BigQuery: {errors}")
            else:
                logger.info("Audit metrics successfully inserted into BigQuery.")

        except Exception as e:
            logger.exception(f"Exception in BigQuery log_audit_metrics: {e}", exc_info=True)
            raise