import os
from pathlib import Path

from langchain.agents import create_agent


def load_dotenv():
    """Load simple KEY=VALUE entries from a local .env file."""
    for line in Path(".env").read_text(encoding="utf-8").splitlines() if Path(".env").exists() else []:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv()

def main():
    agent = create_agent(model=os.environ["GEMINI_LLM_MODEL"])
    query = input("Ask your question: ")
    result = agent.invoke({"messages": [("user", query)]})
    print(result["messages"][-1].text)

if __name__ == "__main__":
    main()