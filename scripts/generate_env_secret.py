#!/usr/bin/env python3
"""Generate base64 encoded JSON secret from .env file for GitHub Actions.

This script reads a .env file and converts it to a base64 encoded JSON string
that can be stored as a single GitHub Secret.

Usage:
    python scripts/generate_env_secret.py [--env-file PATH]
    
Example:
    python scripts/generate_env_secret.py --env-file .env
"""

import argparse
import base64
import json
import re
from pathlib import Path


def parse_env_file(env_file: Path) -> dict[str, str]:
    """Parse .env file and return dictionary of key-value pairs.
    
    Args:
        env_file: Path to .env file
        
    Returns:
        Dictionary of environment variables
    """
    env_vars = {}
    
    with open(env_file) as f:
        for line in f:
            line = line.strip()
            
            # Skip empty lines and comments
            if not line or line.startswith('#'):
                continue
            
            # Parse KEY=VALUE pairs
            match = re.match(r'^([A-Za-z_][A-Za-z0-9_]*)=(.*)$', line)
            if match:
                key, value = match.groups()
                # Remove matching wrapping quotes if present
                if (len(value) >= 2) and ((value[0] == value[-1]) and value[0] in ("'", '"')):
                    value = value[1:-1]
                env_vars[key] = value
    
    return env_vars


def generate_base64_secret(env_vars: dict[str, str]) -> str:
    """Convert environment variables dictionary to base64 encoded JSON.
    
    Args:
        env_vars: Dictionary of environment variables
        
    Returns:
        Base64 encoded JSON string
    """
    json_str = json.dumps(env_vars, indent=2)
    encoded = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')
    return encoded


def main():
    parser = argparse.ArgumentParser(
        description='Generate base64 encoded JSON secret from .env file'
    )
    parser.add_argument(
        '--env-file',
        type=Path,
        default=Path('.env'),
        help='Path to .env file (default: .env)'
    )
    parser.add_argument(
        '--output',
        choices=['base64', 'json'],
        default='base64',
        help='Output format (default: base64)'
    )
    
    args = parser.parse_args()
    
    if not args.env_file.exists():
        print(f"❌ Error: {args.env_file} not found")
        return 1
    
    # Parse .env file
    env_vars = parse_env_file(args.env_file)
    
    if not env_vars:
        print("❌ Error: No environment variables found in .env file")
        return 1
    
    print(f"\n✅ Parsed {len(env_vars)} environment variables from {args.env_file}")
    print("\nVariables found:")
    for key in sorted(env_vars.keys()):
        # Mask sensitive values in output
        if any(x in key.upper() for x in ['SECRET', 'KEY', 'PASSWORD', 'TOKEN', 'GUID']):
            print(f"  - {key}: ****")
        else:
            print(f"  - {key}: {env_vars[key][:50]}{'...' if len(env_vars[key]) > 50 else ''}")
    
    print("\n" + "="*80)
    
    if args.output == 'json':
        print("\n📋 JSON format (for reference):\n")
        print(json.dumps(env_vars, indent=2))
    
    # Generate base64 secret
    base64_secret = generate_base64_secret(env_vars)
    
    print("\n🔐 Base64 encoded secret for GitHub Actions:\n")
    print(base64_secret)
    
    print("\n" + "="*80)
    print("\n📝 Next steps:")
    print("1. Go to your GitHub repository Settings → Secrets and variables → Actions")
    print("2. Click 'New repository secret'")
    print("3. Name: AGENT_ENV_VARS_B64")
    print("4. Value: Copy the base64 string above")
    print("5. Click 'Add secret'")
    print("\nYou can also create environment-specific secrets:")
    print("  - AGENT_ENV_VARS_B64_DV (for development)")
    print("  - AGENT_ENV_VARS_B64_ST (for staging)")
    print("  - AGENT_ENV_VARS_B64_PR (for production)")
    print("\n✨ Done! Your deployment workflow will now use this single secret.\n")
    
    return 0


if __name__ == '__main__':
    exit(main())
