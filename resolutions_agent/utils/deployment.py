# Copyright 2025 Google LLC
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

import base64
import datetime
import json
import logging
from typing import Any


def parse_env_vars(env_vars_string: str | None) -> dict[str, str]:
    """Parse environment variables from multiple formats.

    Supports:
    1. JSON string: '{"KEY1": "value1", "KEY2": "value2"}'
    2. Base64 encoded JSON: 'base64:eyJLRVkxIjogInZhbHVlMSJ9'
    3. Comma-separated KEY=VALUE: 'KEY1=value1,KEY2=value2'

    Args:
        env_vars_string: Environment variables in one of the supported formats

    Returns:
        Dictionary of environment variables with keys and values stripped of whitespace
    """
    env_vars = {}
    if not env_vars_string:
        return env_vars

    # Try base64 encoded format
    if env_vars_string.startswith("base64:"):
        try:
            decoded = base64.b64decode(env_vars_string[7:]).decode("utf-8")
            env_vars = json.loads(decoded)
            logging.info(f"Parsed {len(env_vars)} environment variables from base64 encoded JSON")
            return env_vars
        except Exception as e:
            logging.error(f"Failed to parse base64 encoded environment variables: {e}")
            raise

    # Try JSON format
    if env_vars_string.strip().startswith("{"):
        try:
            env_vars = json.loads(env_vars_string)
            logging.info(f"Parsed {len(env_vars)} environment variables from JSON")
            return env_vars
        except json.JSONDecodeError as e:
            logging.error(f"Failed to parse JSON environment variables: {e}")
            raise

    # Fall back to comma-separated KEY=VALUE format
    for pair in env_vars_string.split(","):
        if "=" in pair:
            key, value = pair.split("=", 1)
            env_vars[key.strip()] = value.strip()
        else:
            logging.warning(f"Skipping malformed environment variable pair: {pair}")
    
    logging.info(f"Parsed {len(env_vars)} environment variables from KEY=VALUE format")
    return env_vars


def write_deployment_metadata(
    remote_agent: Any,
    metadata_file: str = "deployment_metadata.json",
) -> None:
    """Write deployment metadata to file.

    Args:
        remote_agent: The deployed agent engine resource
        metadata_file: Path to write the metadata JSON file
    """
    metadata = {
        "remote_agent_engine_id": remote_agent.api_resource.name,
        "deployment_timestamp": datetime.datetime.now().isoformat(),
    }

    with open(metadata_file, "w") as f:
        json.dump(metadata, f, indent=2)

    logging.info(f"Agent Engine ID written to {metadata_file}")


def print_deployment_success(
    remote_agent: Any,
    location: str,
    project: str,
) -> None:
    """Print deployment success message with console URL.

    Args:
        remote_agent: The deployed agent engine resource
        location: GCP region where the agent was deployed
        project: GCP project ID
    """
    # Extract agent engine ID for console URL
    agent_engine_id = remote_agent.api_resource.name.split("/")[-1]
    console_url = f"https://console.cloud.google.com/vertex-ai/agents/locations/{location}/agent-engines/{agent_engine_id}?project={project}"
    print(
        "\n✅ Deployment successful! Test your agent: notebooks/adk_app_testing.ipynb"
    )
    service_account = remote_agent.api_resource.spec.service_account
    print(f"Service Account: {service_account}")
    print(f"\n📊 View in console: {console_url}\n")
