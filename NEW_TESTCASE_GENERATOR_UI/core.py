"""Core logic: .env handling, JIRA fetch, Ollama test-case generation.

Mirrors the n8n agent (03_FetchJIRACreateTCAIAgent_Local_LLM_ollama.json):
  chat input (JIRA id) -> JIRA 'get issue' tool -> Ollama LLM -> test plan / test cases.
"""
from __future__ import annotations

import re
from pathlib import Path

import requests
from dotenv import dotenv_values, set_key, unset_key

ENV_PATH = Path(__file__).parent / ".env"

# key -> (label, default, secret?, help)
ENV_FIELDS = {
    "LLM_PROVIDER": ("LLM Provider (groq or ollama)", "groq", False,
                     "Which LLM backend to use by default"),
    "GROQ_API_KEY": ("Groq API Key", "", True, "Create at console.groq.com/keys"),
    "GROQ_MODEL": ("Groq Model", "openai/gpt-oss-120b", False,
                   "e.g. openai/gpt-oss-120b, llama-3.3-70b-versatile"),
    "JIRA_BASE_URL": ("JIRA Base URL", "https://your-domain.atlassian.net", False,
                      "e.g. https://yourcompany.atlassian.net"),
    "JIRA_EMAIL": ("JIRA Email", "", False, "Atlassian account email"),
    "JIRA_API_TOKEN": ("JIRA API Token", "", True,
                       "Create at id.atlassian.com > Security > API tokens"),
    "OLLAMA_BASE_URL": ("Ollama URL", "http://localhost:11434", False,
                        "Local Ollama server address"),
    "OLLAMA_MODEL": ("Ollama Model", "llama3.2:3b", False,
                     "Any model pulled locally (ollama pull <name>)"),
}

SYSTEM_PROMPT = (
    "You are a senior QA engineer. Given a requirement or JIRA issue, create a "
    "complete, professional set of test cases. Cover positive, negative, boundary, "
    "and edge scenarios. Output ONLY a Markdown table with columns: "
    "| TC ID | Title | Preconditions | Steps | Expected Result | Priority | Type |. "
    "Use TC IDs like TC-001. Put steps in one cell separated by <br>."
)


# ---------- .env ----------
def load_env() -> dict:
    ENV_PATH.touch(exist_ok=True)
    vals = dotenv_values(ENV_PATH)
    return {k: vals.get(k) or "" for k in ENV_FIELDS} | {
        k: v for k, v in vals.items() if k not in ENV_FIELDS and v is not None
    }


def save_env_value(key: str, value: str) -> None:
    ENV_PATH.touch(exist_ok=True)
    set_key(str(ENV_PATH), key, value, quote_mode="never")


def delete_env_value(key: str) -> None:
    ENV_PATH.touch(exist_ok=True)
    unset_key(str(ENV_PATH), key)


# ---------- JIRA ----------
def _adf_to_text(node) -> str:
    """Flatten Atlassian Document Format into plain text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_adf_to_text(n) for n in node)
    t = node.get("type")
    if t == "text":
        return node.get("text", "")
    if t == "hardBreak":
        return "\n"
    inner = _adf_to_text(node.get("content"))
    if t == "listItem":
        return f"- {inner.strip()}\n"
    if t in {"paragraph", "heading", "codeBlock", "blockquote"}:
        return inner + "\n"
    return inner


def fetch_jira_issue(issue_key: str, env: dict) -> dict:
    base = env.get("JIRA_BASE_URL", "").rstrip("/")
    email, token = env.get("JIRA_EMAIL", ""), env.get("JIRA_API_TOKEN", "")
    if not (base and email and token):
        raise ValueError("JIRA settings are incomplete. Fill them in the Settings tab.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]+-\d+", issue_key):
        raise ValueError(f"'{issue_key}' is not a valid JIRA ID (expected e.g. KAN-7).")
    r = requests.get(
        f"{base}/rest/api/3/issue/{issue_key}",
        auth=(email, token),
        headers={"Accept": "application/json"},
        params={"fields": "summary,description,issuetype,priority,status,labels"},
        timeout=30,
    )
    if r.status_code == 404:
        raise ValueError(f"Issue {issue_key} not found (or no permission).")
    if r.status_code in (401, 403):
        raise ValueError("JIRA authentication failed. Check email / API token.")
    r.raise_for_status()
    f = r.json()["fields"]
    return {
        "key": issue_key.upper(),
        "summary": f.get("summary") or "",
        "type": (f.get("issuetype") or {}).get("name", ""),
        "priority": (f.get("priority") or {}).get("name", ""),
        "status": (f.get("status") or {}).get("name", ""),
        "labels": f.get("labels") or [],
        "description": _adf_to_text(f.get("description")).strip(),
    }


def issue_to_requirement(issue: dict) -> str:
    return (
        f"JIRA ID: {issue['key']}\nType: {issue['type']}\nPriority: {issue['priority']}\n"
        f"Status: {issue['status']}\nSummary: {issue['summary']}\n\n"
        f"Description:\n{issue['description'] or '(no description)'}"
    )


# ---------- Ollama ----------
def list_ollama_models(env: dict) -> list[str]:
    url = (env.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
    r = requests.get(f"{url}/api/tags", timeout=5)
    r.raise_for_status()
    return [m["name"] for m in r.json().get("models", [])]


GROQ_URL = "https://api.groq.com/openai/v1"


def list_groq_models(env: dict) -> list[str]:
    key = env.get("GROQ_API_KEY", "")
    if not key:
        raise ValueError("GROQ_API_KEY missing")
    r = requests.get(f"{GROQ_URL}/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
    r.raise_for_status()
    return sorted(m["id"] for m in r.json().get("data", []))


def generate_test_cases(requirement: str, env: dict, model: str | None = None,
                        extra: str = "", count: int = 10, temperature: float = 0.3,
                        provider: str | None = None) -> str:
    provider = (provider or env.get("LLM_PROVIDER") or "groq").lower()
    user = f"Generate about {count} test cases for:\n\n{requirement}"
    if extra.strip():
        user += f"\n\nAdditional instructions: {extra.strip()}"
    messages = [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user}]

    if provider == "groq":
        key = env.get("GROQ_API_KEY", "")
        if not key:
            raise ValueError("GROQ_API_KEY is missing. Add it in the Settings tab.")
        model = model or env.get("GROQ_MODEL") or "openai/gpt-oss-120b"
        r = requests.post(f"{GROQ_URL}/chat/completions",
                          headers={"Authorization": f"Bearer {key}"},
                          json={"model": model, "messages": messages,
                                "temperature": temperature},
                          timeout=120)
        if r.status_code == 401:
            raise ValueError("Groq rejected the API key.")
        if r.status_code >= 400:
            raise ValueError(f"Groq error {r.status_code}: {r.text[:300]}")
        return r.json()["choices"][0]["message"]["content"].strip()

    url = (env.get("OLLAMA_BASE_URL") or "http://localhost:11434").rstrip("/")
    model = model or env.get("OLLAMA_MODEL") or "llama3.2:3b"
    try:
        r = requests.post(
            f"{url}/api/chat",
            json={"model": model, "stream": False,
                  "options": {"temperature": temperature}, "messages": messages},
            timeout=600,
        )
    except requests.ConnectionError:
        raise ConnectionError(f"Cannot reach Ollama at {url}. Is it running (`ollama serve`)?")
    if r.status_code == 404:
        raise ValueError(f"Model '{model}' not found. Run: ollama pull {model}")
    r.raise_for_status()
    return r.json()["message"]["content"].strip()


def markdown_table_to_rows(md: str) -> list[list[str]]:
    rows = []
    for line in md.splitlines():
        line = line.strip()
        if line.startswith("|") and not re.fullmatch(r"\|[\s:\-|]+\|?", line):
            rows.append([c.strip().replace("<br>", "\n") for c in line.strip("|").split("|")])
    return rows
