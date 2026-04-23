from typing import Optional

from starlette.requests import Request

from com.homedepot.magic_apron_assistant.constants.Constants import AB_XTT_MAA_COOKIE, AB_X_MAA_TT_SEARCH_COOKIE, X_MAA_TRAFFIC_TYPE
from com.homedepot.magic_apron_assistant.utils.common_utils.LLMModelRegistry import LLMModelRegistry
import logging
import base64
import json

logger = logging.getLogger(__name__)

class RequestProcessingUtils:

    @staticmethod
    async def read_all_cookies(cur_request: Request):
        if cur_request:
            all_cookies = cur_request.cookies
            return all_cookies
        else:
            return None

    @staticmethod
    async def read_xttmaa_cookie(cur_request: Request) -> Optional[str]:
        if cur_request:
            x_tt_maa = cur_request.cookies.get(AB_XTT_MAA_COOKIE, None)
            return x_tt_maa
        else:
            return None

    @staticmethod
    def read_x_maa_traffic_type(cur_request: Request) -> Optional[str]:
        if cur_request:
            x_maa_traffic_type = cur_request.cookies.get(X_MAA_TRAFFIC_TYPE, "customer")
            return x_maa_traffic_type
        else:
            return None


    @staticmethod
    async def get_model_for_xttmaa_cookie(cur_cookie_value: str) -> Optional[str]:
        """
        Checks if the x-tt-maa cookie from the request exists in the LLMModelRegistry
        and returns the corresponding model name if it does.

        Args:
            cur_cookie_value: cookie value in  current request

        Returns:
            The model name if the cookie value is in the registry, None otherwise
        """

        try:

            model_name = await LLMModelRegistry.get_model_for_cookie(cur_cookie_value)
            return model_name
        except Exception as e:
            logger.error(f"Error getting model for x-tt-maa cookie: {e}", exc_info=True)
            return None
        
    @staticmethod
    def read_x_maa_tt_search_cookie(cur_request: Request) -> Optional[str]:
        if cur_request:
            x_maa_tt_search = cur_request.cookies.get(AB_X_MAA_TT_SEARCH_COOKIE, None)
            return x_maa_tt_search
        else:
            return None

    @staticmethod
    def trim_bearer_token(token: str) -> str:
        """
        Returns the raw token value, removing an optional 'Bearer' scheme
        (case-insensitive) and trimming surrounding whitespace.
        """
        if not token:
            return ""

        stripped_token = token.strip()

        # Split once on any whitespace: "<scheme> <credentials>"
        parts = stripped_token.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()

        return stripped_token

    @staticmethod
    def extract_customer_type_from_header(request: Request) -> str:
        """extracts customer type from request header"""
        decoding_failure= ""
        default_customer_type = "B2C"
        try:
            extracted_customer_type_from_header = request.headers.get('x-customer-type') or ""
            if extracted_customer_type_from_header.strip():
                logger.info("extracted customer type value from header X-Customer-Type")
                return extracted_customer_type_from_header.strip().upper()
        except Exception as e:
            logger.error(f"error encountered while extracting header X-Customer-Type, attempting to decode X-Thd-Customer-Token {e}")
        try:
            header_value = request.headers.get('x-thd-customer-token') or ""
            if header_value.strip():
                try:
                    access_token = RequestProcessingUtils.trim_bearer_token(header_value)
                    split_access_token = access_token.split('.')
                    # The payload is the 1st part
                    base64_encoded_payload = split_access_token[0]
                    # Pad base64 if necessary
                    padding = '=' * ((4 - len(base64_encoded_payload) % 4) % 4)
                    payload_bytes = base64.urlsafe_b64decode(base64_encoded_payload + padding)
                    payload_json_str = payload_bytes.decode('utf-8')
                    payload = json.loads(payload_json_str)
                    extracted_customer_type = payload.get('c') or ""

                    if extracted_customer_type.strip():
                        logger.info(f"extracted customer type from header X-Thd-Customer-Token {extracted_customer_type}")
                        return extracted_customer_type.strip().upper()
                    else:
                        logger.warning(f"customer type not found in decoded X-Thd-Customer-Token payload")
                        return decoding_failure
                except Exception as e:
                    logger.error(f"error encountered while decoding X-Thd-Customer-Token {e}")
                    return decoding_failure
            else:
                logger.warning("X-Thd-Customer-Token header not found, defaulting customer type to B2C")
                return default_customer_type
        except Exception as e:
            logger.error(f"error encountered while extracting header X-Thd-Customer-Token, defaulting to B2C {e}")
            return decoding_failure



