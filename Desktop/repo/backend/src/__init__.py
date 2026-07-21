"""ASL backend package."""

import logging

from dotenv import load_dotenv

from src.config import BASE_DIR

# Load environment variables once, as early as possible for the whole package.
load_dotenv(BASE_DIR / ".env")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
)
