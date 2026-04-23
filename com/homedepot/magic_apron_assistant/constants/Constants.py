# Graph QL urls
METADATA_SERVER = "http://metadata.google.internal/computeMetadata/v1/"
METADATA_FLAVOR = {"Metadata-Flavor": "Google"}
SERVICE_NAME = "magic-apron-assistant"
LOG_LEVEL = "INFO"

# Constants for GPT models
AZURE_OPENAI_ENDPOINT = "https://np-hd-magic-apron-openai-east-us.openai.azure.com/"
AZURE_OPENAI_API_VERSION = "2024-02-15-preview"
# AZURE_OPENAI_API_KEY removed: use os.environ['AZURE_OPENAI_API_KEY'] at runtime.
GPT_TEMPERATURE = 0.3
GPT_MAX_TOKENS = 500

# Constants for GPT models
DEMO_AZURE_OPENAI_ENDPOINT="https://oai-east2.openai.azure.com/"
DEMO_AZURE_OPENAI_API_VERSION="2024-08-01-preview"
# DEMO_AZURE_OPENAI_API_KEY removed: use os.environ['DEMO_AZURE_OPENAI_API_KEY'] at runtime.
DEMO_AZURE_OPENAI_API_MODEL_NAME = "gpt-4o-08-06-ptu-prod"


AB_COOKIE_LLM_MODEL_CONFIG_KEY = "abCookieValuesByLlmModel"
AB_XTT_MAA_COOKIE = "x-tt-maa"
AB_X_MAA_TT_SEARCH_COOKIE = "x-maa-ttsearch"
X_MAA_TRAFFIC_TYPE = "x-maa-external-service"

# Thinking Configuration
# The following can be removed if we go to ReAct or if we make code change in Intent Classifier
QIC_THINKING_BUDGET_KEY = "thinking_budget_setting_enabled"


DEFAULT_MODEL_NAME = "default_model_name"
INTENT_CLASSIFIER_MODEL_NAME = "intent_classifier_model_name"

#
DEFAULT_STORE_ID = "8119"
DEFAULT_STORE_ZIP = "30339"
GRAPHQL_HEADERS = {"x-experience-name": "graphqlApi"}
GM_EXPERIENCE_HEADERS = {"X-Experience-Name": "general-merchandise"}

# debug
VERBOSE = False
EXTRACT_PROMPTS = False

# langsmith configs
LANGSMITH_TRACE = True  # set this to true to start tracing
LANGCHAIN_TRACING_V2 = "false"
LANGCHAIN_API_KEY = "dummy"

# Vector Endpoint
QNA_ID = "ir_pipeline_magicapron_qna_v2"
INSTANCE_ID = "ir-test-gs"
TABLE_ID = "ir-pipeline-qna"

# Chat History:
NUM_VERSION = 15
SUMMARIZED =True
REFORMULATED =True

# Variable to change length of question summarization
ANSWER_SUMMARIZATION_LENGTH = 200

# Intents
INTENT_GENERIC = "Generic"
INTENT_GUIDE = "Project Completion Guide"
INTENT_SEARCH_REC = "Product Search Rec"
INTENT_SEARCH = "Product Search"
INTENT_REC = "Product Recommendation"
INTENT_RETURN = "Return Policy"
INTENT_POLICY_AND_CUSTOMER_SERVICE_INFO = "Policy and Customer Service Info"
INTENT_FULFILMENT = "Fulfillment"
INTENT_PRODUCT_INFO = "Product Information"
INTENT_SUPER_SKU = "SuperSKU"
INTENT_HOME_SERVICES = "Home Services"

# Agent bigtable
WORK_FLOW_TYPE = "MAA"
AGENT_TYPE = "maa_langgraph_react"
AGENT_VERSION = "0.1"

# HTTP Content Types
CONTENT_TYPE_JSON = "application/json"
CONTENT_TYPE_FORM_URLENCODED = "application/x-www-form-urlencoded"


# GraphQL allows up to 16 itemIds per request
BATCH_SIZE = 16
SEARCH_GRAPHQL_HEADERS = {
    "x-experience-name": "graphqlApi",
    "Content-Type": CONTENT_TYPE_JSON,
}
JSON_HEADERS = {"Content-Type": CONTENT_TYPE_JSON}


VANTAGE_IDENTITY_SERVICE_URL = "https://identity.service.homedepot.com/oauth2/v1/token"
VANTAGE_IDENTITY_MAA_SERVICE_NAME = "magic-apron-assistant-api-service"
VANTAGE_IDENTITY_MAA_CLIENT_ID = (
    f"spiffe://homedepot.com/{VANTAGE_IDENTITY_MAA_SERVICE_NAME}"
)
SSKU_CLIENT_ID = "69fc36da-ed2f-45b8-b336-a81b687b42fa"

HOME_SERVICES_API_CLIENT_ID = "37BA690B8B5CC75CA59120D851701FB1"

# Installation Services ISQ
ISQ_INSTALLATION_QUESTION = "Do you offer installation for this?"

# Base product columns to always keep in search token optimization
SEARCH_BASE_PRODUCT_COLUMNS = [
    'product_id',
    'currentPrice',
    'originalPrice',
    'brandName',
    'productName',
    'totalReviews',
    'averageRating',
]

B2B_user="B2B"