import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

if not os.getenv("LANGSMITH_API_KEY"):
    os.environ["LANGSMITH_TRACING"] = "false"  # no key, so do not try to send traces

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://repair:repair@localhost:5433/repair")
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://localhost:27018")
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
LLM_STRUCTURED_METHOD = os.getenv("LLM_STRUCTURED_METHOD", "json_schema")
LLM_REQUESTS_PER_MINUTE = float(os.getenv("LLM_REQUESTS_PER_MINUTE", "10"))

SLOTS = {"09-11": "9 to 11 am", "11-13": "11 am to 1 pm", "14-16": "2 to 4 pm", "16-18": "4 to 6 pm"}


def tomorrow() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
