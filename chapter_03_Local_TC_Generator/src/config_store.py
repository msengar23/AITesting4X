import os
import json
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
ENV_PATH = BASE_DIR.parent / ".env"  # chapter_03_Local_TC_Generator/.env
CONFIG_PATH = BASE_DIR / "config.json"  # no longer read; .env is the only source

load_dotenv(ENV_PATH, override=True)  # so llm_client sees .env values at import

DEFAULTS = {
    "jira_url": "",
    "jira_email": "",
    "jira_api_token": "",
    "llm_provider": "ollama",
    "groq_api_key": "",
    "groq_model": "",
}


def load_config() -> dict:
    """Load all settings from the chapter's .env file only (config.json is ignored)."""
    load_dotenv(ENV_PATH, override=True)

    env_map = {
        "jira_url": ("JIRA_BASE_URL", "JIRA_URL"),
        "jira_email": ("JIRA_EMAIL",),
        "jira_api_token": ("JIRA_API_TOKEN",),
        "groq_api_key": ("GROQ_API_KEY",),
        "groq_model": ("GROQ_MODEL",),
        "llm_provider": ("LLM_PROVIDER",),
    }
    config = {}
    for key, names in env_map.items():
        config[key] = next((os.getenv(n) for n in names if os.getenv(n)), DEFAULTS[key])
    return config


def save_config(config: dict) -> None:
    """Persist config dict to config.json."""
    with open(CONFIG_PATH, "w") as f:
        json.dump(config, f, indent=2)


def get_setting(key: str) -> str:
    return load_config().get(key, DEFAULTS.get(key, ""))


def set_setting(key: str, value: str) -> None:
    config = load_config()
    config[key] = value
    save_config(config)
