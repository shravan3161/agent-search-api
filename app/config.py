"""Application configuration loaded from environment variables."""

import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

API_HOST: str = os.getenv("API_HOST", "0.0.0.0")
API_PORT: int = int(os.getenv("API_PORT", "8000"))

DB_PATH: Path = BASE_DIR / os.getenv("DB_PATH", "data/search_api.db")
VECTOR_INDEX_PATH: Path = BASE_DIR / os.getenv("VECTOR_INDEX_PATH", "data/semantic_index.pkl")

DEFAULT_RATE_LIMIT_PER_MIN: int = min(15, int(os.getenv("DEFAULT_RATE_LIMIT_PER_MIN", "15")))
KEYWORD_WEIGHT: float = float(os.getenv("KEYWORD_WEIGHT", "0.4"))
SEMANTIC_WEIGHT: float = float(os.getenv("SEMANTIC_WEIGHT", "0.6"))
