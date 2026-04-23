import requests
import logging
import traceback
from aiohttp import ServerTimeoutError, ClientConnectorError, ClientConnectorCertificateError, ClientResponseError

from com.homedepot.magic_apron_assistant.constants.Constants import INTENT_CLASSIFIER_MODEL_NAME
from com.homedepot.magic_apron_assistant.exceptions.base import MagicApronException
from com.homedepot.magic_apron_assistant.exceptions.external import IntentClassificationTimeOut, \
    IntentClassificationBadRequest
from com.homedepot.magic_apron_assistant.metrics.TracingUtils import TracingUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RehubConfigOrchestrator import RehubConfigOrchestrator
from com.homedepot.magic_apron_assistant.utils.exception_handling_utils.ExceptionHandlingUtils import \
    ExceptionHandlingUtils
from com.homedepot.magic_apron_assistant.utils.parallel_processing_utils.AsyncHttpClient import AsyncHttpClient
from com.homedepot.magic_apron_assistant.utils.common_utils.ConfigurationManagerUtils import ConfigurationManagerUtils
from com.homedepot.magic_apron_assistant.utils.common_utils.RequestContext import RequestContext

logger = logging.getLogger(__name__)

class IntentClassifierDetails:

    @staticmethod
    @TracingUtils.traced_process("app.get_intent_classification")
    async def get_intent_classification(maa_request, reform_question, product_label="", product_taxonomy="", description="",):
        try:

            intent_model_name = await RehubConfigOrchestrator.get_value_from_config_service(INTENT_CLASSIFIER_MODEL_NAME)

            # Prepare the request payload
            intent_classifier_request = IntentClassifierDetails.prepare_intent_classifier_request(
                maa_request=maa_request,
                product_label=product_label,
                product_taxonomy=product_taxonomy,
                description=description,
                reform_question=reform_question
            )

            # Build the service URL
            url = ConfigurationManagerUtils.get_service_url(service_name="intent-classifier")
            url = f"{url}?model_name={intent_model_name}"

            # related to LLM invocation times during peak hours
            # sum of connect, sock_connect, and sock_read is 32 seconds, the total timeout of 25 seconds acts as a hard ceiling
            #  If the socket connection and connection phases take their full 10 seconds (5+5), only 15 seconds would remain for reading data
            custom_timeout = {
                'total': 25,  # absolute maximum timeout for the entire request
                'connect': 5,  # maximum time to establish a connection
                'sock_read': 22,  # maximum time to wait for data after sending
                'sock_connect': 5  # maximum time to establish a socket connection
            }

            # Perform the POST request
            response = await AsyncHttpClient.fetch_data(
                url=url,
                payload=intent_classifier_request,
                headers={**{'Content-Type': 'application/json'}, **RequestContext.get_intent_classifier_headers()},
                verify=True, # Verify SSL certificate,
                timeout=custom_timeout
            )

            # Parse the JSON response
            data = response.json()
            if data and 'intent' in data and 'type' in data['intent']:
                intent_type = data['intent']['type']
                if intent_type:
                    intent_type = intent_type.strip()
                    if intent_type == "{}":
                        logger.error(f"Received empty intent type from intent classifier response: {data}")
                        return None
                    return intent_type
                else:
                    logger.error(f"Received {data} from intent classifier response")
                    return None
            else:
                logger.error(f"Invalid response structure: 'intent' or 'type' missing in response data.{data}")
                return None

        except ServerTimeoutError as timeout_error:
            logger.exception(ExceptionHandlingUtils.format_traceback(timeout_error))
            raise IntentClassificationTimeOut(f"Intent classification service timed out. {str(timeout_error)}")
        except ClientConnectorError as cc_error:
            logger.exception(ExceptionHandlingUtils.format_traceback(cc_error))
            raise IntentClassificationBadRequest(f"Client connection error. {str(cc_error)}")
        except ClientResponseError as cr_error:
            logger.exception(ExceptionHandlingUtils.format_traceback(cr_error))
            raise IntentClassificationBadRequest(f"Client response error. {str(cr_error)}")

        except Exception as ex:
            logger.exception(ExceptionHandlingUtils.format_traceback(ex))
            raise MagicApronException(f"Exception in get_intent_classification in IntentClassifierDetails: {str(ex)}")

        return None

    @staticmethod
    def prepare_intent_classifier_request(maa_request, product_label, product_taxonomy, description, reform_question):
        try:
            maa_request_dict = maa_request.model_dump()

            intent_classifier_request = {
                'userContext': maa_request_dict['userContext'],
                'pageContext': maa_request_dict['pageContext']
            }

            query = {
                'originalSearchText': reform_question if reform_question else maa_request_dict['questionContext'].get('userQuestion', ''),
                'recentSearchTerms': maa_request_dict['questionContext'].get('recentSearchTerms', [])
            }

            if maa_request.pageContext.pageType == "PIP":
                query['itemId'] = maa_request_dict['questionContext'].get('itemId', '')

            intent_classifier_request['query'] = query
            intent_classifier_request['userContext']['productLabel'] = product_label
            intent_classifier_request['userContext']['productTaxonomy'] = product_taxonomy
            intent_classifier_request['userContext']['productDescription'] = description

            # Format timestamp for pageContext
            timestamp = intent_classifier_request['pageContext'].get('timestamp')
            if timestamp:
                intent_classifier_request['pageContext']['timestamp'] = timestamp.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

            return intent_classifier_request

        except AttributeError as attr_error:
            logger.error(ExceptionHandlingUtils.format_traceback(attr_error,"Invalid attribute accessed in prepare_intent_classifier_request."), exc_info=attr_error)
        except Exception as ex:
            logger.exception("Exception in prepare_intent_classifier_request:", exc_info=ex)

        return None
