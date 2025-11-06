#!/usr/bin/env python3
"""
Remote client for interacting with the deployed Vertex AI Reasoning Engine.

Usage:
    python remote_client.py create-session --user-id SVOCID0123456789
    python remote_client.py send --user-id SVOCID0123456789 --session-id session_abc123 --message "Hello there!"
    python remote_client.py list-sessions --user-id SVOCID0123456789
    python remote_client.py get-session --user-id SVOCID0123456789 --session-id session_abc123
"""

import argparse
import json
import os
import sys
from typing import Optional

import requests
from google.auth import default
from google.auth.transport.requests import Request


class ReasoningEngineClient:
    def __init__(self, project_id: str, location: str, resource_id: str):
        """Initialize the reasoning engine client."""
        self.project_id = project_id
        self.location = location
        self.resource_id = resource_id
        
        # Get credentials
        credentials, _ = default()
        if hasattr(credentials, 'refresh'):
            credentials.refresh(Request())
        
        self.token = credentials.token
        
        # Base URL for the reasoning engine
        self.base_url = f"https://{location}-aiplatform.googleapis.com/v1/projects/{project_id}/locations/{location}/reasoningEngines/{resource_id}"
        
        print(f"Connected to reasoning engine: {resource_id}")

    def _get_headers(self):
        """Get authorization headers."""
        return {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json"
        }

    def _make_request(self, method: str, payload: dict) -> dict:
        """Make a request to the reasoning engine."""
        url = f"{self.base_url}:query"
        response = requests.post(url, headers=self._get_headers(), json=payload)
        response.raise_for_status()
        return response.json()

    def _make_stream_request(self, method: str, payload: dict):
        """Make a streaming request to the reasoning engine."""
        url = f"{self.base_url}:streamQuery?alt=sse"
        response = requests.post(url, headers=self._get_headers(), json=payload, stream=True)
        response.raise_for_status()
        
        for line in response.iter_lines():
            if line:
                line = line.decode('utf-8')
                if line.startswith('data: '):
                    try:
                        data = json.loads(line[6:])  # Remove 'data: ' prefix
                        yield data
                    except json.JSONDecodeError:
                        continue

    def create_session(self, user_id: str, session_id: Optional[str] = None, state: Optional[dict] = None) -> dict:
        """Create a new session."""
        print(f"Creating session for user: {user_id}")
        
        input_params = {"user_id": user_id}
        if session_id:
            input_params["session_id"] = session_id
        if state:
            input_params["state"] = state
            
        payload = {
            "class_method": "async_create_session",
            "input": input_params
        }
        
        response = self._make_request("async_create_session", payload)
        print(f"✅ Session created successfully!")
        return response

    def send_message(self, user_id: str, session_id: str, message: str) -> None:
        """Send a message to the agent and stream the response."""
        print(f"Sending message to session {session_id}: '{message}'")
        print("-" * 50)
        
        payload = {
            "class_method": "async_stream_query",
            "input": {
                "user_id": user_id,
                "session_id": session_id,
                "message": message
            }
        }
        
        for event in self._make_stream_request("async_stream_query", payload):
            # Extract and print text content
            if isinstance(event, dict):
                # Try different possible structures for the event
                if 'content' in event and event['content']:
                    content = event['content']
                    if 'parts' in content:
                        for part in content['parts']:
                            if 'text' in part:
                                print(part['text'], end='', flush=True)
                elif 'text' in event:
                    print(event['text'], end='', flush=True)
                elif 'output' in event:
                    print(f"Output: {event['output']}")
                else:
                    # Print the raw event for debugging
                    print(f"Event: {event}")
        
        print("\n" + "-" * 50)
        print("✅ Message sent and response received!")

    def list_sessions(self, user_id: str) -> dict:
        """List all sessions for a user."""
        print(f"Listing sessions for user: {user_id}")
        
        payload = {
            "class_method": "async_list_sessions",
            "input": {"user_id": user_id}
        }
        
        response = self._make_request("async_list_sessions", payload)
        print(f"✅ Found sessions for user {user_id}")
        return response

    def get_session(self, user_id: str, session_id: str) -> dict:
        """Get a specific session."""
        print(f"Getting session {session_id} for user: {user_id}")
        
        payload = {
            "class_method": "async_get_session",
            "input": {"user_id": user_id, "session_id": session_id}
        }
        
        response = self._make_request("async_get_session", payload)
        print(f"✅ Retrieved session {session_id}")
        return response

    def delete_session(self, user_id: str, session_id: str) -> None:
        """Delete a session."""
        print(f"Deleting session {session_id} for user: {user_id}")
        
        payload = {
            "class_method": "async_delete_session",
            "input": {"user_id": user_id, "session_id": session_id}
        }
        
        self._make_request("async_delete_session", payload)
        print(f"✅ Session {session_id} deleted successfully!")


def main():
    parser = argparse.ArgumentParser(description="Remote client for Vertex AI Reasoning Engine")
    
    # Global arguments
    parser.add_argument("--project-id", default=os.getenv("PROJECT_ID", "1038850785679"), 
                       help="GCP Project ID (default: from PROJECT_ID env var)")
    parser.add_argument("--location", default=os.getenv("LOCATION", "us-central1"),
                       help="GCP Location (default: from LOCATION env var)")
    parser.add_argument("--resource-id", default=os.getenv("RESOURCE_ID", "546611210632560640"),
                       help="Reasoning Engine Resource ID (default: from RESOURCE_ID env var)")
    parser.add_argument("--user-id", required=True, help="User ID for the session")
    
    # Subcommands
    subparsers = parser.add_subparsers(dest="command", help="Available commands")
    
    # Create session command
    create_parser = subparsers.add_parser("create-session", help="Create a new session")
    create_parser.add_argument("--session-id", help="Optional session ID (will be generated if not provided)")
    create_parser.add_argument("--state", help="Optional initial state as JSON string")
    
    # Send message command
    send_parser = subparsers.add_parser("send", help="Send a message to the agent")
    send_parser.add_argument("--session-id", required=True, help="Session ID to send message to")
    send_parser.add_argument("--message", required=True, help="Message to send")
    
    # List sessions command
    list_parser = subparsers.add_parser("list-sessions", help="List all sessions for a user")
    
    # Get session command
    get_parser = subparsers.add_parser("get-session", help="Get a specific session")
    get_parser.add_argument("--session-id", required=True, help="Session ID to retrieve")
    
    # Delete session command
    delete_parser = subparsers.add_parser("delete-session", help="Delete a session")
    delete_parser.add_argument("--session-id", required=True, help="Session ID to delete")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        sys.exit(1)
    
    # Initialize client
    try:
        client = ReasoningEngineClient(args.project_id, args.location, args.resource_id)
    except Exception as e:
        print(f"❌ Failed to initialize client: {e}")
        sys.exit(1)
    
    try:
        # Execute command
        if args.command == "create-session":
            state = json.loads(args.state) if args.state else None
            result = client.create_session(args.user_id, args.session_id, state)
            print(json.dumps(result, indent=2))
            
        elif args.command == "send":
            client.send_message(args.user_id, args.session_id, args.message)
            
        elif args.command == "list-sessions":
            result = client.list_sessions(args.user_id)
            print(json.dumps(result, indent=2))
            
        elif args.command == "get-session":
            result = client.get_session(args.user_id, args.session_id)
            print(json.dumps(result, indent=2))
            
        elif args.command == "delete-session":
            client.delete_session(args.user_id, args.session_id)
            
    except Exception as e:
        print(f"❌ Error executing command: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()