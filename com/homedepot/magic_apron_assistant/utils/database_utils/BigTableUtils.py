import datetime
import hashlib
import json
import logging
import re
import pickle
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext
from google.cloud import bigtable
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils

logger = logging.getLogger(__name__)

class BigTableUtils:
    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super().__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self):
        if not hasattr(self, "_initialized"):
            if not ConfigurationManagerUtils.config_data:
                raise ValueError("ConfigurationManagerUtils is not initialized. Call initialize() before using BigTableUtils.")

            self.config = ConfigurationManagerUtils.config_data
            self.project = self.config.get('gcp').get('project')
            self.bigtable_instance_id = self.config.get('gcp').get('bigtable').get('instance_id')
            self.user_conversation_details_bigtable = self.config.get('gcp').get('bigtable').get('user_conversation_details_table')
            self.agent_interaction_details_bigtable = self.config.get('gcp').get('bigtable').get('agent_interaction_details_table')

            # Initialize Bigtable client and tables
            self.client = bigtable.Client(project=self.project, admin=True)
            self.instance_id = self.client.instance(instance_id=self.bigtable_instance_id)
            self.user_conversation_details_table = self.instance_id.table(
                table_id=self.user_conversation_details_bigtable,
                app_profile_id='microservices-app-profile'
            )
            self.agent_interaction_details_table = self.instance_id.table(
                table_id=self.agent_interaction_details_bigtable,
                app_profile_id='microservices-app-profile'
            )
            self._initialized = True  # Mark the instance as initialized
            logger.info("BigTableUtils initialized successfully.")

    @staticmethod
    def sanitize_string(value):
        """
        Sanitize string to ensure it is UTF-8 compatible by removing non-UTF-8 characters.
        """
        if isinstance(value, str):
            # Remove non-printable ASCII and unsupported characters
            sanitized = re.sub(r'[^\x20-\x7E]+', '', value)
            return sanitized
        return str(value)

    @staticmethod
    def sanitize_row_key(row_key):
        """
        Sanitize row key to ensure it's safe for BigTable.
        """
        if not row_key:
            return None

        # Convert to string if not already
        key_str = str(row_key)

        # Remove Unicode replacement characters and other problematic characters
        # Keep alphanumeric, hyphens, underscores, and dots
        sanitized = re.sub(r'[^\w\-\.#]', '', key_str)

        # Ensure it's not empty after sanitization
        if not sanitized:
            # Fallback to a hash of the original if completely sanitized away
            sanitized = hashlib.md5(key_str.encode('utf-8', errors='ignore')).hexdigest()

        return sanitized

    @staticmethod
    async def log_user_conversation_details(validated_input_data, final_output, model_name,  reformulated_question, summarized_answer,request_context):
        if not final_output:
            logger.error("Final output is empty. Skipping Bigtable write.")
            return

        try:
            # Extract user identities and determine row key
            user_identities = final_output.get("userContext", {}).get("userIdentities", {})
            svocid = user_identities.get("svocId")
            mcvisid = user_identities.get("mcvisId")
            page_type = validated_input_data.pageContext.pageType
            customer_type=request_context.get("customer_type","")
            # Determine row_key with precedence for svocid
            raw_row_key = None
            if svocid:
                raw_row_key = svocid
            elif mcvisid:
                raw_row_key = mcvisid
            else:
                logger.error("Neither svocId nor mcvisId is present. Skipping Bigtable write.")
                return

            # Sanitize the row key before using it
            row_key = BigTableUtils.sanitize_row_key(raw_row_key)
            if not row_key:
                logger.error(
                    f"Row key became empty after sanitization. Original: {raw_row_key}. Skipping Bigtable write.")
                return

            # Only log if sanitization actually changed the key
            if row_key != raw_row_key:
                logger.info(f"Using sanitized row key: {row_key} (original: {raw_row_key})")

            # Create a direct row with sanitized key
            row = BigTableUtils._instance.user_conversation_details_table.direct_row(row_key)

            if mcvisid:
                row.set_cell("user_data", "mcvisId", BigTableUtils.sanitize_string(mcvisid))
            if svocid:
                row.set_cell("user_data", "svocId", BigTableUtils.sanitize_string(svocid))
            if reformulated_question:
                row.set_cell("user_data", "reformulatedUserQuestion",
                             BigTableUtils.sanitize_string(reformulated_question))
            if summarized_answer:
                row.set_cell("user_data", "summarizedAnswers", BigTableUtils.sanitize_string(summarized_answer))
            if customer_type:
                row.set_cell("user_data", "customerType", BigTableUtils.sanitize_string(customer_type))

            # Flatten userContext, pageContext, and responseSummary
            for section, column_family in [
                ("userContext", "user_data"),
                ("pageContext", "user_data"),
                ("responseSummary", "user_data")
            ]:
                if section in final_output:
                    for key, value in final_output[section].items():
                        if section == "userContext" and key == "userIdentities":
                            continue
                        if key =="timestamp":
                            key= "lastUpdated"
                        row.set_cell(column_family, key, BigTableUtils.sanitize_string(value))

            # Store relatedContent, suggestedQuestions, and followUpQuestions as JSON strings
            if "relatedContent" in final_output:
                related_content = json.dumps(final_output["relatedContent"], ensure_ascii=False)
                row.set_cell("user_data", "relatedContent", related_content.encode("utf8"))
            if "suggestedQuestions" in final_output:
                suggested_qs = json.dumps(final_output["suggestedQuestions"], ensure_ascii=False)
                row.set_cell("user_data", "suggestedQuestions", suggested_qs.encode("utf8"))

            if "suggestedQuestionsMetadata" in final_output:
                suggested_qs_metadata = json.dumps(final_output["suggestedQuestionsMetadata"], ensure_ascii=False)
                row.set_cell("user_data", "suggestedQuestionsMetadata", suggested_qs_metadata.encode("utf8"))

            if "followUpQuestions" in final_output:
                followup_qs = json.dumps(final_output["followUpQuestions"], ensure_ascii=False)
                row.set_cell("user_data", "followUpQuestions", followup_qs.encode("utf8"))

            if page_type == "PIP":
                item_id = validated_input_data.questionContext.itemId
                row.set_cell("user_data", "itemId", BigTableUtils.sanitize_string(item_id))

            # Commit the row
            row.commit()
            logger.info(f"Data inserted successfully into BigTable Table {BigTableUtils._instance.user_conversation_details_bigtable}.")

        except Exception as e:
            logger.exception(f"Exception in log_user_conversation_details in BigTableUtils: {e} ", exc_info=True)

    @staticmethod
    def get_data_by_userid(user_id, num_versions):
        """
        Retrieves data from Bigtable using user_id as the row key with a limit on the number of versions.

        Args:
            user_id (str): The user_id (row key) to retrieve data for.
            num_versions (int): The maximum number of versions to retrieve per column.

        Returns:
            dict: The retrieved data as a dictionary, or None if no data is found.
        """
        try:
            # Sanitize the user_id before using it as row key
            sanitized_user_id = BigTableUtils.sanitize_row_key(user_id)
            if not sanitized_user_id:
                logger.error(f"User ID became empty after sanitization. Original: {user_id}")
                return None

            row = BigTableUtils._instance.user_conversation_details_table.read_row(sanitized_user_id)
            if row is None:
                logger.warning(f"No data found for user_id: {sanitized_user_id}")
                return None

            # Convert row data to a dictionary
            row_data = {}
            for column_family, cells in row.cells.items():
                row_data[column_family] = {}
                for column, cell_values in cells.items():
                    # Limit the number of versions to num_versions
                    limited_cells = cell_values[:int(num_versions)]
                    row_data[column_family][column.decode('utf-8')] = [
                        {
                            "value": str(cell.value.decode('utf-8')),
                            "timestamp": cell.timestamp.timestamp()
                        }
                        for cell in limited_cells
                    ]

            json_output = json.dumps(row_data, indent=4)
            return json_output

        except Exception as e:
            logger.info("Exception in get_data_by_userid in BigTableUtils: ")
            return None

    @staticmethod
    def get_chat_history_by_userid(user_id: str, num_versions=5):
        try:
            """Fetch and return the stored list (or [] if nothing there)."""
            # Sanitize the user_id before using it as row key
            sanitized_user_id = BigTableUtils.sanitize_row_key(user_id)
            if not sanitized_user_id:
                logger.error(f"User ID became empty after sanitization. Original: {user_id}")
                return None

            row = BigTableUtils._instance.user_conversation_details_table.read_row(sanitized_user_id)
            if row is None:
                logger.warning(f"No data found for user_id: {sanitized_user_id}")
                return []

            row_data = {}
            for column_family, cells in row.cells.items():
                row_data[column_family] = {}
                for column, cell_values in cells.items():
                    # Only process necessary columns
                    col_name = column.decode("utf-8")
                    if column_family == "interaction_details" and col_name not in [
                        "work_flow_type", "agent_type", "agent_version",
                        "human_message", "ai_messages", "tool_messages", "agent_message"
                    ]:
                        continue
                    if column_family == "user_data" and col_name not in ["sessionId"]:
                        continue

                    # Limit the number of versions to num_versions
                    limited_cells = list(reversed(cell_values[:int(num_versions)]))
                    row_data[column_family][col_name] = [
                        {
                            "value": cell.value.decode("utf-8"),
                            "timestamp": cell.timestamp.timestamp()
                        }
                        for cell in limited_cells
                    ]

            return row_data

        except Exception as e:
            logger.exception("Exception in get_chat_history_by_userid in BigTableUtils: ", exc_info=True)
            return None
        
    @staticmethod
    def get_agentchat_history_by_user_id_and_session_id(user_id: str, session_id: str, num_versions=5):
        """
        Retrieves chat history from agent_interaction_details table using user_id#session_id as row key.

        Column Family: 
            product_expert_agent: pea_lg
                av: agent_version
                hm: human_message
                aim: ai_message
                am: agent_message
                tm: tool_message

        Args:
            user_id (str): The user_id (mcvisId or svocId)
            session_id (str): The session_id
            num_versions (int): The maximum number of versions to retrieve per column
            
        Returns:
            dict: The retrieved data as a dictionary, or None if no data is found.
        """
        try:
            # Create row key in format "user_id#session_id"
            raw_row_key = f"{user_id}#{session_id}"
            
            # Sanitize the row key before using it
            sanitized_row_key = BigTableUtils.sanitize_row_key(raw_row_key)
            if not sanitized_row_key:
                logger.error(f"Row key became empty after sanitization. Original: {raw_row_key}")
                return None

            # Read from agent_interaction_details table
            row = BigTableUtils._instance.agent_interaction_details_table.read_row(sanitized_row_key)
            if row is None:
                logger.warning(f"No data found for row_key: {sanitized_row_key}")
                return {}

            row_data = {}
            for column_family, cells in row.cells.items():
                row_data[column_family] = {}
                for column, cell_values in cells.items():
                    # Only process relevant columns from agent_interaction_details
                    col_name = column.decode("utf-8")
                    if column_family == "pea_lg" and col_name not in [
                        "av", "hm", "aim", "tm", "am"
                    ]:
                        continue

                    # Limit the number of versions to num_versions and reverse for chronological order
                    limited_cells = list(reversed(cell_values[:int(num_versions)]))
                    row_data[column_family][col_name] = [
                        {
                            "value": cell.value.decode("utf-8"),
                            "timestamp": cell.timestamp.timestamp()
                        }
                        for cell in limited_cells
                    ]

            return row_data

        except Exception as e:
            logger.exception(f"Exception in get_chat_history_by_userid_and_session_id in BigTableUtils: {e}", exc_info=True)
            return None

    @staticmethod
    def check_existing_session(user_id: str, session_id: str) -> bool:
        """
        Checks whether a user_id + session_id composite key already has a row in
        agent_interaction_details_table, used to distinguish a new user/session
        (no prior record) from a returning one.

        Note: This targets the same ADK interaction BigTable table used by
        BigTableSessionService (_BT) inside the router agent. However, since this
        check is called outside of the agent context (e.g. from GenerateQuestions /
        DataFormatUtils), we go through BigTableUtils directly rather than
        instantiating the agent session service.

        Args:
            user_id (str): The user identifier (svocId or mcvisId).
            session_id (str): The session identifier.

        Returns:
            bool: True  - existing session record found (returning user).
                  False - no record found (new user / new session).
        """
        try:
            raw_row_key = f"{user_id}#{session_id}"
            sanitized_row_key = BigTableUtils.sanitize_row_key(raw_row_key)
            if not sanitized_row_key:
                logger.error(f"Row key became empty after sanitization. Original: {raw_row_key}")
                return False

            row = BigTableUtils._instance.agent_interaction_details_table.read_row(sanitized_row_key)
            exists = row is not None
            logger.info(f"check_existing_session row_key='{sanitized_row_key}': {exists}")
            return exists

        except Exception as e:
            logger.exception(f"Exception in check_existing_session in BigTableUtils: {e}", exc_info=True)
            return False

