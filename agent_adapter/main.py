import os
import json
import logging
import requests
from flask import Flask, request, jsonify
from google.auth import default
from google.auth.transport.requests import Request
from google.auth.exceptions import DefaultCredentialsError

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# --- Global variables ---
ADK_AGENT_APP = None
INIT_ERROR = None

def initialize_vertex_ai():
    """Initialize Vertex AI client and agent app - called lazily"""
    global ADK_AGENT_APP, INIT_ERROR
    
    if ADK_AGENT_APP is not None or INIT_ERROR is not None:
        return  # Already initialized or failed
    
    try:
        # Get required environment variables
        GCP_PROJECT_ID = os.environ.get('GCP_PROJECT_ID')
        AGENT_LOCATION = os.environ.get('AGENT_LOCATION')
        AGENT_RESOURCE_ID = os.environ.get('AGENT_RESOURCE_ID')
        
        if not all([GCP_PROJECT_ID, AGENT_LOCATION, AGENT_RESOURCE_ID]):
            missing_vars = [var for var, val in [
                ('GCP_PROJECT_ID', GCP_PROJECT_ID),
                ('AGENT_LOCATION', AGENT_LOCATION),
                ('AGENT_RESOURCE_ID', AGENT_RESOURCE_ID)
            ] if not val]
            raise ValueError(f"Missing required environment variables: {missing_vars}")
        
        logger.info(f"Initializing Vertex AI for project {GCP_PROJECT_ID} in {AGENT_LOCATION}")
        
        # Import here to avoid startup failures if package is missing
        import vertexai
        from vertexai.preview import generative_models
        
        # Initialize Vertex AI
        vertexai.init(project=GCP_PROJECT_ID, location=AGENT_LOCATION)
        
        # Store the configuration for API calls
        ADK_AGENT_APP = {
            "initialized": True, 
            "project": GCP_PROJECT_ID,
            "location": AGENT_LOCATION,
            "resource_id": AGENT_RESOURCE_ID
        }
        logger.info("Vertex AI initialized successfully")
        
    except Exception as e:
        error_msg = f"Failed to initialize Vertex AI: {e}"
        logger.error(error_msg)
        INIT_ERROR = error_msg
        ADK_AGENT_APP = None

def get_access_token():
    """Get Google Cloud access token for API authentication"""
    try:
        credentials, _ = default()
        request = Request()
        credentials.refresh(request)
        return credentials.token
    except Exception as e:
        logger.error(f"Failed to get access token: {e}")
        return None

def call_adk_agent(user_utterance, session_id):
    """Call the ADK Reasoning Engine API"""
    try:
        # Check if ADK agent is initialized
        if not ADK_AGENT_APP:
            return None, "ADK Agent not initialized"
        
        # Get access token
        access_token = get_access_token()
        if not access_token:
            return None, "Failed to authenticate with Google Cloud"
        
        # Construct the API endpoint URL
        project = ADK_AGENT_APP["project"]
        location = ADK_AGENT_APP["location"] 
        resource_id = ADK_AGENT_APP["resource_id"]
        
        api_url = f"https://us-central1-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/reasoningEngines/{resource_id}:query"
        
        # Prepare the request payload
        payload = {
            "input": {
                "text": user_utterance
            }
        }
        
        # Make the API request
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        
        logger.info(f"Calling ADK API: {api_url}")
        response = requests.post(api_url, json=payload, headers=headers, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            # Extract the response text from the API result
            # Adjust this based on the actual response structure
            if "output" in result and "text" in result["output"]:
                return result["output"]["text"], None
            else:
                logger.warning(f"Unexpected API response structure: {result}")
                return str(result), None
        else:
            error_msg = f"ADK API returned status {response.status_code}: {response.text}"
            logger.error(error_msg)
            return None, error_msg
            
    except requests.exceptions.Timeout:
        error_msg = "ADK API request timed out"
        logger.error(error_msg)
        return None, error_msg
    except Exception as e:
        error_msg = f"Error calling ADK API: {e}"
        logger.error(error_msg)
        return None, error_msg

# --- Health Check Endpoint ---
@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint for startup probe"""
    return jsonify({
        "status": "healthy",
        "service": "adk-adapter-api",
        "vertex_ai_initialized": ADK_AGENT_APP is not None,
        "initialization_error": INIT_ERROR
    }), 200

# --- Session Management & Query Logic ---

@app.route('/query_agent', methods=['POST'])
def query_agent():
    # Initialize Vertex AI lazily on first request
    initialize_vertex_ai()
    
    if not ADK_AGENT_APP:
        error_response = {
            "error": "ADK Agent not available",
            "details": INIT_ERROR if INIT_ERROR else "Service not initialized",
            "adk_response_text": "I apologize, but the agent service is currently unavailable. Please try again later."
        }
        return jsonify(error_response), 503

    try:
        data = request.get_json(silent=True)
        if not data:
            return jsonify({"error": "Invalid JSON body"}), 400

        # Extract required data from Dialogflow CX request
        user_utterance = data.get('user_utterance') 
        dialogflow_session_id = data.get('session_id')
        user_id = data.get('user_id')
        
        if not all([user_utterance, dialogflow_session_id, user_id]):
            return jsonify({"error": "Missing required fields (user_utterance, session_id, user_id)"}), 400

        logger.info(f"Processing query for user {user_id}, session {dialogflow_session_id}")
        
        # Call the ADK Reasoning Engine API
        adk_response, error = call_adk_agent(user_utterance, dialogflow_session_id)
        
        if error:
            logger.error(f"ADK API error: {error}")
            return jsonify({
                "error": "ADK API unavailable",
                "details": error,
                "adk_response_text": "I apologize, but I'm having trouble processing your request right now. Please try again later.",
                "session_id": dialogflow_session_id,
                "status": "error"
            }), 503
        
        return jsonify({
            "adk_response_text": adk_response,
            "session_id": dialogflow_session_id,
            "status": "success"
        })

    except Exception as e:
        logger.error(f"Unhandled exception during query: {e}")
        return jsonify({
            "error": "Internal server error",
            "adk_response_text": "I encountered an error processing your request. Please try again."
        }), 500

@app.route('/', methods=['GET'])
def root():
    """Root endpoint for basic connectivity check"""
    return jsonify({
        "service": "adk-adapter-api",
        "status": "running",
        "endpoints": ["/health", "/query_agent"]
    })

if __name__ == '__main__':
    # Cloud Run requires binding to 0.0.0.0 and using the $PORT env var
    port = int(os.environ.get('PORT', 8080))
    logger.info(f"Starting ADK Adapter API on port {port}")
    app.run(debug=True, host='0.0.0.0', port=port)