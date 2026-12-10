import os
from pathlib import Path
from langchain.agents import create_agent


def load_dotenv():
    env_file = Path(__file__).resolve().parent / ".env"
    if not env_file.is_file():
        return

    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip("\"'")
        os.environ.setdefault(key.strip().removeprefix("export "), value)


load_dotenv()


def main():
    agent = create_agent(model=os.environ["GEMINI_LLM_MODEL"])
    # query = input("Ask your question: ")
    print("\nStreaming Response:")
    for token, metadata in agent.stream(
        {
            "messages": [
                {"role": "system", "content": "You are a software testing instructor."},
                {"role": "user", "content": "Explain LLM Eval in 1000 words blog"},
            ]
        },
        stream_mode="messages",
    ):
        print(token.text, end="", flush=True)
    print()


if __name__ == "__main__":
    main()