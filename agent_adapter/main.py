import os
import json
import logging
import httpx
import re
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
from google.auth import default
from google.auth.transport.requests import Request as AuthRequest

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# --- Global variables ---
ADK_AGENT_APP = None
INIT_ERROR = None
HTTP_CLIENT = None

# --- Global static variables ---
NO_RESPONSE_RECEIVED = "NO_RESPONSE_RECEIVED"
CONNECTION_TIMEOUT = 120  # seconds
CONNECTION_CLOSED = "CONNECTION_CLOSED"
STREAMING_ERROR_CODE = 498
CLOSED_MESSAGE ="the client has been closed"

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
        auth_request = AuthRequest()
        credentials.refresh(auth_request)
        return credentials.token
    except Exception as e:
        logger.error(f"Failed to get access token: {e}")
        return None

def get_adk_url(project, location, resource_id, streaming=False):
    mode = "streamQuery?alt=sse" if streaming else "query"
    return f"https://{location}-aiplatform.googleapis.com/v1/projects/{project}/locations/{location}/reasoningEngines/{resource_id}:{mode}" 

def get_auth_headers(access_token):
    return {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json"
    }

async def create_adk_session(user_id, project, location, resource_id, access_token):
    query_url = get_adk_url(project, location, resource_id)
    # No existing sessions found, create a new one
    logger.info(f"Creating new session for user {user_id}")
    create_payload = {
        "class_method": "async_create_session",
        "input": {
            "user_id": user_id
        }
    }
    create_response = await HTTP_CLIENT.post(query_url, json=create_payload, headers=get_auth_headers(access_token))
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

async def delete_adk_session(user_id, session_id, project, location, resource_id, access_token):

    query_url = get_adk_url(project, location, resource_id)
    logger.info(f"Deleting session {session_id} for user {user_id}")
    create_payload = {
        "class_method": "async_delete_session",
        "input": {
            "user_id": user_id,
            "session_id": session_id

        }
    }
    create_response = await HTTP_CLIENT.post(query_url, json=create_payload, headers=get_auth_headers(access_token))
    if create_response.status_code == 200:
        return True
    else:
        logger.error(f"Failed to delete session: {create_response.status_code} - {create_response.text}")
        return False
    
async def query_adk_agent(api_url, user_id, user_utterance, actual_session_id, access_token):

    headers = get_auth_headers(access_token)
    payload = {
        "class_method": "async_stream_query",
        "input": {
            "user_id": user_id,
            "session_id": actual_session_id,
            "message": user_utterance
        }
    }

    async with HTTP_CLIENT.stream('POST', api_url, json=payload, headers=headers) as response:
        if response.status_code == 200:
            # Collect the streaming response
            full_response = ""
            async for line in response.aiter_lines():
                if line:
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
                            elif 'code' in data and 'message' in data:
                                # POSSIBLE ERROR CONDITION
                                logger.error(f"Error in streaming response: {data['code']} - {data['message']}")
                                if CLOSED_MESSAGE in data['message']:
                                    return None, CONNECTION_CLOSED                                
                        else:
                            logger.warning(f"Unexpected streaming data format: {data}")
                    except json.JSONDecodeError:
                        logger.error("Failed to decode streaming line as JSON: " + line)
                        continue

            # Detect conversation signals
            signal = "continue"
            if "<<ESCALATE>>" in full_response:
                signal = "escalate"
                logger.info("🚨 ESCALATION SIGNAL DETECTED")
            elif "<<RESOLVED>>" in full_response:
                signal = "resolved"
                logger.info("✅ RESOLUTION SIGNAL DETECTED")

            # Strip markers from text
            clean_text = re.sub(r'\s*<<(ESCALATE|RESOLVED)>>\s*', '', full_response).strip()

            return {
                "text": clean_text,
                "session_id": actual_session_id,
                "signal": signal
            }, None if clean_text else NO_RESPONSE_RECEIVED

        else:
            response_text = await response.aread()
            error_msg = f"ADK streaming API returned status {response.status_code}: {response_text.decode()}"
            logger.error(error_msg)
            return None, error_msg

async def call_adk_agent(user_utterance, user_id, session_id=None):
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
        if not session_id:
            actual_session_id = await ensure_session_exists(user_id, access_token, project, location, resource_id)
        else:
            logger.info(f"Using provided session ID {session_id} for user {user_id}")
            actual_session_id = session_id

        if not actual_session_id:
            return None, f"Failed to create or find session for user {user_id}"

        # Use streaming query endpoint with async_stream_query class method
        api_url = get_adk_url(project, location, resource_id, streaming=True)

        logger.info(f"Calling ADK streaming API with session {actual_session_id}: {api_url}")
        response, err = await query_adk_agent(api_url, user_id, user_utterance, actual_session_id, access_token)
        # retry once if connection was closed
        if err == CONNECTION_CLOSED:
            logger.info("Retrying ADK streaming API call due to closed connection...")
            #clear old session 
            deleted = await delete_adk_session(user_id, actual_session_id, project, location, resource_id, access_token)
            if deleted:
                logger.info(f"Deleted session {actual_session_id} due to closed connection")
            #create new session
            new_session_id = await create_adk_session(user_id, project, location, resource_id, access_token)
            response, err = await query_adk_agent(api_url, user_id, user_utterance, new_session_id, access_token)
            if err:
                logger.error(f"FATAL: Retry after connection closed failed: {err}")
            
        return response, err
    except httpx.TimeoutException:
        error_msg = "ADK streaming API request timed out"
        logger.error(error_msg)
        return None, error_msg
    except Exception as e:
        error_msg = f"Error calling ADK streaming API: {e}"
        logger.error(error_msg)
        return None, error_msg


async def ensure_session_exists(user_id, access_token, project, location, resource_id):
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
        response = await HTTP_CLIENT.post(list_url, json=list_payload, headers=headers)

        if response.status_code == 200:
            result = response.json()
            sessions = result.get("output", {}).get("sessions", []) if result.get("output") else []

            # Look for an existing session we can use
            if sessions:
                # Use the first available session
                existing_session = sessions[0]
                session_id = existing_session.get("id")
                logger.info(f"Found existing session {existing_session} for user {user_id}")
                return session_id

        # No existing sessions found, create a new one
        logger.info(f"Creating new session for user {user_id}")
        return await create_adk_session(user_id, project, location, resource_id, access_token)

    except Exception as e:
        logger.error(f"Error ensuring session exists: {e}")
        return None

# --- Initialize FastAPI app with lifespan ---
@asynccontextmanager
async def lifespan(app: FastAPI):
    global HTTP_CLIENT
    # Startup
    logger.info("Initializing Vertex AI at startup...")
    initialize_vertex_ai()
    logger.info("Creating shared HTTP client...")
    HTTP_CLIENT = httpx.AsyncClient(timeout=120.0)
    yield
    # Shutdown
    logger.info("Shutting down...")
    if HTTP_CLIENT:
        await HTTP_CLIENT.aclose()
        logger.info("HTTP client closed")

app = FastAPI(lifespan=lifespan)

# --- Health Check Endpoint ---
@app.get('/health')
async def health_check():
    """Health check endpoint for startup probe"""
    return {
        "status": "healthy",
        "service": "adk-adapter-api",
        "vertex_ai_initialized": ADK_AGENT_APP is not None,
        "initialization_error": INIT_ERROR
    }

# --- Webhook Endpoint ---
@app.post('/webhook')
async def webhook(request: Request):
    try:
        data = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {str(e)}")

    tag = data.get("fulfillmentInfo", {}).get("tag", "unknown")
    session_info = data.get("sessionInfo", {})
    session_params = session_info.get("parameters", {})
    session_id = session_info.get("session", "")
    try:
        # use Dialogflow session id as user_id
        user_id = session_id.split('/')[-1]
        user_utterance = data.get("text", "")
        logger.info(f"received webhook request {tag}, {session_info}, {user_utterance}, {session_params}")

        adk_session_id = session_params.get("adk_session_id")
        adk_response, error = await call_adk_agent(user_utterance, user_id, session_id=adk_session_id)
        logger.info(f"ADK response: {adk_response}, error: {error}")
        # TODO temporarily 500 fatal if error used for load testing
        '''
        if error is not None:
            return JSONResponse(
                        content={"error": "error"},
                        status_code=500
                    )
        '''
        webhook_response = {
            "fulfillment_response": {
                "messages": [
                    {
                        "text": {
                            "text": [adk_response["text"] if adk_response and error is None else "I apologize, but I'm having trouble processing your request right now. Please try again later."]
                        }
                    }
                ]
            },
            "session_info": {
                "session": user_id,
                "parameters": {
                    "adk_session_id": adk_response["session_id"] if adk_response else None,
                    "adk_error": error if error is not None else None,
                    "conversation_signal": adk_response["signal"] if adk_response else "escalate"
                }
            }
        }

        return webhook_response
    except Exception as e:
        logger.error(f"Unhandled exception during query: {e}")
        return JSONResponse(
            content={"error": "Internal server error"},
            status_code=500
        )

@app.get('/')
async def root():
    """Root endpoint for basic connectivity check"""
    return {
        "service": "adk-adapter-api",
        "status": "running",
        "endpoints": ["/health", "/query_agent"]
    }

if __name__ == '__main__':
    import uvicorn
    # Cloud Run requires binding to 0.0.0.0 and using the $PORT env var
    port = int(os.environ.get('PORT', 8080))
    logger.info(f"Starting ADK Adapter API on port {port}")
    uvicorn.run(app, host='0.0.0.0', port=port)
