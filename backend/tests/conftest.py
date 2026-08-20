import os

os.environ["LLM_PROVIDER"] = "mock"
os.environ["API_KEY"] = ""

# Ensure Settings picks up the test env before app modules are imported.
from app.config import get_settings

get_settings.cache_clear()
