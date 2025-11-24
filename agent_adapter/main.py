import os
import json
import logging
import requests
from typing import Dict, Any, Optional, Tuple, Callable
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

def call_adk_agent(user_utterance, user_id):
    """Call the ADK Reasoning Engine API using async_stream_query and proper session management"""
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
        
        # Ensure session exists and get the actual session ID to use
        actual_session_id = ensure_session_exists(user_id, access_token, project, location, resource_id)
        if not actual_session_id:
            return None, f"Failed to create or find session for user {user_id}"
        
        # Use streaming query endpoint with async_stream_query class method
        api_url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/reasoningEngines/{resource_id}:streamQuery?alt=sse"
        
        # Prepare the request payload for async_stream_query
        payload = {
            "class_method": "async_stream_query",
            "input": {
                "user_id": user_id,
                "session_id": actual_session_id,
                "message": user_utterance
            }
        }
        
        # Make the streaming API request
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        
        logger.info(f"Calling ADK streaming API with session {actual_session_id}: {api_url}")
        response = requests.post(api_url, json=payload, headers=headers, timeout=60, stream=True)
        
        if response.status_code == 200:
            # Collect the streaming response
            full_response = ""
            for line in response.iter_lines():
                if line:
                    line = line.decode('utf-8')
                    logger.info(f"Streaming line: {line}")
                    # The streaming response is direct JSON, not prefixed with 'data: '
                    try:
                        data = json.loads(line)
                        # Extract text content from the streaming response
                        if isinstance(data, dict):
                            if 'content' in data and 'parts' in data['content']:
                                for part in data['content']['parts']:
                                    if 'text' in part:
                                        full_response += part['text']
                            elif 'text' in data:
                                full_response += data['text']
                        else:
                            logger.warning(f"Unexpected streaming data format: {data}")
                    except json.JSONDecodeError:
                        logger.error("Failed to decode streaming line as JSON: " + line)
                        continue
            
            return {
                "text": full_response if full_response else "NO_RESPONSE",
                "session_id": actual_session_id
            }, None
        
        else:
            error_msg = f"ADK streaming API returned status {response.status_code}: {response.text}"
            logger.error(error_msg)
            return None, error_msg
            
    except requests.exceptions.Timeout:
        error_msg = "ADK streaming API request timed out"
        logger.error(error_msg)
        return None, error_msg
    except Exception as e:
        error_msg = f"Error calling ADK streaming API: {e}"
        logger.error(error_msg)
        return None, error_msg


def ensure_session_exists(user_id, access_token, project, location, resource_id):
    """Ensure that a session exists for the user, create it if it doesn't exist"""
    try:
        # First try to list sessions for the user to see what exists
        list_url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/reasoningEngines/{resource_id}:query"
        list_payload = {
            "class_method": "async_list_sessions",
            "input": {
                "user_id": user_id
            }
        }
        
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json"
        }
        
        # Check existing sessions
        response = requests.post(list_url, json=list_payload, headers=headers, timeout=30)
        
        if response.status_code == 200:
            result = response.json()
            sessions = result.get("output", {}).get("sessions", []) if result.get("output") else []
            
            # Look for an existing session we can use
            if sessions:
                # Use the first available session
                existing_session = sessions[0]
                session_id = existing_session.get("id")
                logger.info(f"Found existing session {session_id} for user {user_id}")
                return session_id
        
        # No existing sessions found, create a new one
        logger.info(f"Creating new session for user {user_id}")
        create_payload = {
            "class_method": "async_create_session",
            "input": {
                "user_id": user_id
                # Don't provide session_id - let the system generate it
            }
        }
        
        create_response = requests.post(list_url, json=create_payload, headers=headers, timeout=30)
        
        if create_response.status_code == 200:
            result = create_response.json()
            if result.get("output") and result["output"].get("id"):
                new_session_id = result["output"]["id"]
                logger.info(f"Successfully created session {new_session_id} for user {user_id}")
                return new_session_id
            else:
                logger.error(f"Session created but no session_id returned: {result}")
                return None
        else:
            logger.error(f"Failed to create session: {create_response.status_code} - {create_response.text}")
            return None
            
    except Exception as e:
        logger.error(f"Error ensuring session exists: {e}")
        return None

# Validation 
from functools import wraps
def ensure_json_body() -> Callable:
    """Decorator that validates JSON body and passes it as first argument to the decorated function"""
    def decorator(f: Callable) -> Callable:
        @wraps(f)
        def decorated_function(*args: Any, **kwargs: Any) -> Any:
            data = request.get_json(silent=True) # (2) No force=True used
            if not data:
                return jsonify({"error": "Invalid JSON"}), 400 # (3) Explicitly handles parsing failure
            # Add validation logic here
            # Pass validated JSON data as first argument to the decorated function
            return f(data, *args, **kwargs)
        return decorated_function
    return decorator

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
@ensure_json_body()
def query_agent(data: Dict[str, Any]):
    if not ADK_AGENT_APP:
        error_response = {
            "error": "ADK Agent not available",
            "details": INIT_ERROR if INIT_ERROR else "Service not initialized",
            "adk_response_text": "I apologize, but the agent service is currently unavailable. Please try again later."
        }
        return jsonify(error_response), 503

    try:
        # Extract required data from Dialogflow CX request
        user_utterance = data.get('user_utterance') 
        user_id = data.get('session_id')
        
        if not all([user_utterance, user_id]):
            return jsonify({"error": "Missing required fields (user_utterance, user_id)"}), 400
        logger.info(f"Processing query for user {user_id}")
        
        # Call the ADK Reasoning Engine API with proper session management
        adk_response, error = call_adk_agent(user_utterance, user_id)
        logger.info(f"ADK response: {adk_response}, error: {error}")
        if error:
            logger.error(f"ADK API error: {error}")
            return jsonify({
                "error": "ADK API unavailable",
                "details": error,
                "adk_response_text": "I apologize, but I'm having trouble processing your request right now. Please try again later.",
                "status": "error"
            }), 503
        
        return jsonify({
            "adk_response_text": adk_response["text"],
            "session_id": adk_response["session_id"],
            "status": "success"
        })

    except Exception as e:
        logger.error(f"Unhandled exception during query: {e}")
        return jsonify({
            "error": "Internal server error",
            "adk_response_text": "I encountered an error processing your request. Please try again."
        }), 500
    
@app.route('/webhook', methods=['POST'])
@ensure_json_body()
def webhook(data: Dict[str, Any]):
    # This endpoint can be used for Dialogflow CX webhook integration
    if not data:
        return jsonify({"error": "Invalid JSON body"}), 400
    tag = data.get("fulfillmentInfo", {}).get("tag", "unknown")
    session_info = data.get("sessionInfo", {})
    session_params = session_info.get("parameters", {})
    session_id = session_info.get("session", "")

    try:
        session_name =session_id.split('/')[-1]  # Extract session name from full path
        user_utterance = data.get("text", "")
        logger.info(f"received webhook request {tag}, {session_info}, {user_utterance}, {session_params}")
        # Call the ADK Reasoning Engine API with proper session management
        adk_response, error = call_adk_agent(user_utterance, session_name)
        logger.info(f"ADK response: {adk_response}, error: {error}")

        webhook_response = {
            # This is the message Dialogflow CX will speak/display to the user
            "fulfillment_response": {
                "messages": [
                    {
                        "text": {
                            "text": [ adk_response["text"] if adk_response and error is None else "I apologize, but I'm having trouble processing your request right now. Please try again later."]
                        }
                    }
                ]
            },
            # This updates session parameters for use in subsequent steps/pages
            "session_info": {
                "session": session_name, # Required: must send back the original session name
                "parameters": {
                    # You can also update or delete existing parameters here
                    "adk_session_id": adk_response["session_id"] if adk_response else None,
                    "adk_error": error if error is not None else None
                }
            }
        }

        return jsonify(webhook_response)
    except Exception as e:
        logger.error(f"Unhandled exception during query: {e}")
        return jsonify({
            "error": "Internal server error",
        }), 500
    
@app.route('/', methods=['GET'])
def root():
    """Root endpoint for basic connectivity check"""
    return jsonify({
        "service": "adk-adapter-api",
        "status": "running",
        "endpoints": ["/health", "/query_agent"]
    })

# Initialize Vertex AI when module is imported (for Cloud Run/Gunicorn)
logger.info("Initializing Vertex AI at module import...")
initialize_vertex_ai()

if __name__ == '__main__':
    # Cloud Run requires binding to 0.0.0.0 and using the $PORT env var
    port = int(os.environ.get('PORT', 8080))
    logger.info(f"Starting ADK Adapter API on port {port}")
    app.run(debug=True, host='0.0.0.0', port=port)