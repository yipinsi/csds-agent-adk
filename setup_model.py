#!/usr/bin/env python3
"""Script to download and save the sentence transformer model locally."""

import os
import ssl
from sentence_transformers import SentenceTransformer

def main():
    # Handle SSL issues in corporate environment
    try:
        ssl._create_default_https_context = ssl._create_unverified_context
    except Exception as e:
        print(f"SSL context setup failed: {e}")

    # Create model directory
    model_dir = "./resolutions_agent/qdrant_db/models/"
    os.makedirs(os.path.dirname(model_dir), exist_ok=True)

    print("Downloading and saving sentence transformer model...")

    try:
        # Download the model
        model = SentenceTransformer("nomic-ai/nomic-embed-text-v1.5", trust_remote_code=True)

        # Save it locally
        model.save(model_dir)

        print(f"Successfully saved model to {model_dir}")

        # Test loading the saved model
        test_model = SentenceTransformer(model_dir, trust_remote_code=True)
        test_embedding = test_model.encode("test sentence")
        print(f"Model test successful! Embedding shape: {test_embedding.shape}")

    except Exception as e:
        print(f"Error: {e}")
        return 1

    return 0

if __name__ == "__main__":
    exit(main())