import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables from root .env file
BASE_DIR = Path(__file__).resolve().parent.parent  # Go up one more level to reach project root
ENV_PATH = BASE_DIR / ".env"

load_dotenv(dotenv_path=ENV_PATH)

# Expose variables so other modules can just `from config import ...`
CLIENT_ID = os.getenv("CLIENT_ID")
CLIENT_SECRET = os.getenv("CLIENT_SECRET")
SCOPE = os.getenv("SCOPE")
COOKIE = os.getenv("COOKIE")
IDENTITY_SERVICE = os.getenv("IDENTITY_SERVICE")
GOOGLE_GENAI_USE_VERTEXAI = os.getenv("GOOGLE_GENAI_USE_VERTEXAI")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")

# Optionally validate required variables
required_vars = ["CLIENT_ID", "CLIENT_SECRET", "SCOPE", "GOOGLE_API_KEY"]
missing = [v for v in required_vars if globals().get(v) is None]
if missing:
    raise RuntimeError(f"Missing required environment variables in .env: {missing}")