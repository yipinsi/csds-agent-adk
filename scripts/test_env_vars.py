#!/usr/bin/env python3
"""Test script to verify environment variables are correctly loaded from base64 encoded JSON.

This simulates what happens during deployment to verify the parse_env_vars function
works correctly and that os.environ.get() calls will find the variables.
"""

import os
import sys
from pathlib import Path

# Add parent directory to path to import the deployment module
sys.path.insert(0, str(Path(__file__).parent.parent))

from resolutions_agent.utils.deployment import parse_env_vars


def test_base64_parsing():
    """Test that base64 encoded environment variables work correctly."""
    
    # This is the actual base64 string generated from your .env file
    base64_secret = "ewogICJHT09HTEVfR0VOQUlfVVNFX1ZFUlRFWEFJIjogIlRydWUiLAogICJHT09HTEVfQ0xPVURfUFJPSkVDVCI6ICJoZC1jb250YWN0Y3RyLWRldiIsCiAgIkdPT0dMRV9DTE9VRF9MT0NBVElPTiI6ICJ1cy1jZW50cmFsMSIsCiAgIkdPT0dMRV9DTE9VRF9MTE1fTkFNRSI6ICJnZW1pbmktMi41LWZsYXNoIiwKICAiR09PR0xFX0FQSV9LRVkiOiAiQUl6YVN5QkltRnVaRTdFaEZ0Tlc0U0ptU1hWSzc1MTJITDJLbHlnIiwKICAiT0NDX0JBU0VfVVJMIjogImh0dHBzOi8vdGhkaXZyLW9yZGVyLXdlYmhvb2staW4ubnAtY29udGFjdGN0cmFwcHMtZGV2LmdjcC5ob21lZGVwb3QuY29tIiwKICAiT0NDX1NUQVRJQ19BVVRIX0dVSUQiOiAiZDcyOTRlODEtNGFlMS00MDk5LTkwN2MtYThlYTQ3MDdmZjljIiwKICAiT0NDX1NFU1NJT05fSUQiOiAiZjY5YjFlLWUwMC1mMWQtYjRhLTdjODIwNGNmOSIsCiAgIlJFVFVSTlNfSURFTlRJVFlfU0VSVklDRSI6ICJodHRwczovL2lkZW50aXR5LnNlcnZpY2UuaG9tZWRlcG90LmRldi9vYXV0aDIvdjEvdG9rZW4iLAogICJSRVRVUk5TX0NMSUVOVF9JRCI6ICJzcGlmZmU6Ly9ob21lZGVwb3QuZGV2L2NjeGFiLWNoYXRib3QtYWdlbnQiLAogICJSRVRVUk5TX0NMSUVOVF9TRUNSRVQiOiAibnB+OFF+ZWpicXBremp0ZFhWZlctbk9pUm13VDVHc2tRamFla2E1diIsCiAgIlJFVFVSTlNfU0NPUEUiOiAic3BpZmZlOi8vaG9tZWRlcG90LmRldi9ob21lLXJldHVybnMtYXBpLy5kZWZhdWx0IiwKICAiUkVUVVJOU19DT09LSUUiOiAieC10aGQtaWRlbnRpdHk9dGVzdHVzZXI7IFVTRVJfTERBUF9JRD10ZXN0dXNlciIsCiAgIlZFUlRFWF9TRUFSQ0hfUFJPSkVDVF9JRCI6ICJucC1jb250YWN0Y3RyYXBwcy1kZXYiLAogICJWRVJURVhfU0VBUkNIX0xPQ0FUSU9OIjogImdsb2JhbCIsCiAgIlZFUlRFWF9TRUFSQ0hfRU5HSU5FX0lEIjogImFka19wb2xpY2llc19hcHBfc2NoZW1hIiwKICAiVkVSVEVYX1NFQVJDSF9EQVRBX1NUT1JFX0lEIjogImFka19wb2xpY2llc19zY2hlbWEiLAogICJWRVJURVhfU0VBUkNIX1NFUlZJTkdfQ09ORklHIjogImRlZmF1bHRfY29uZmlnIgp9"
    
    print("🧪 Testing base64 environment variable parsing...\n")
    
    # Step 1: Parse the base64 string (this is what happens during deployment)
    print("1️⃣ Parsing base64 encoded JSON...")
    env_vars = parse_env_vars(f"base64:{base64_secret}")
    print(f"   ✅ Parsed {len(env_vars)} environment variables\n")
    
    # Step 2: Simulate what Vertex AI does - set these as environment variables
    print("2️⃣ Setting environment variables (simulating Vertex AI runtime)...")
    for key, value in env_vars.items():
        os.environ[key] = value
    print(f"   ✅ Set {len(env_vars)} environment variables\n")
    
    # Step 3: Test that os.environ.get() works (like your tools do)
    print("3️⃣ Testing os.environ.get() calls (like your tools)...\n")
    
    test_cases = [
        ("OCC_STATIC_AUTH_GUID", "d7294e81-4ae1-4099-907c-a8ea4707ff9c"),
        ("OCC_BASE_URL", "https://thdivr-order-webhook-in.np-contactctrapps-dev.gcp.homedepot.com"),
        ("RETURNS_CLIENT_SECRET", "np~8Q~ejbqpkzjtdXVfW-nOiRmwT5GskQjaeka5v"),
        ("VERTEX_SEARCH_ENGINE_ID", "adk_policies_app_schema"),
    ]
    
    all_passed = True
    for key, expected_value in test_cases:
        # This is exactly how your tools access the variables
        actual_value = os.environ.get(key, "DEFAULT_VALUE")
        
        if actual_value == expected_value:
            print(f"   ✅ {key}: {actual_value[:50]}{'...' if len(actual_value) > 50 else ''}")
        else:
            print(f"   ❌ {key}: Expected '{expected_value}', got '{actual_value}'")
            all_passed = False
    
    print("\n" + "="*80)
    if all_passed:
        print("\n🎉 SUCCESS! All environment variables are accessible via os.environ.get()")
        print("\n✅ Your tools will work exactly the same in Vertex AI Agent Engine")
        print("   as they do locally with your .env file!\n")
        return 0
    else:
        print("\n❌ FAILED! Some environment variables were not accessible")
        return 1


if __name__ == "__main__":
    exit(test_base64_parsing())
