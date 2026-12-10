import os

from langchain_deepseek import ChatDeepSeek

# Load .env values without requiring the optional python-dotenv package.
def load_env(path=".env"):
    if not os.path.exists(path):
        return

    with open(path, encoding="utf-8") as env_file:
        for line in env_file:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue

            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            os.environ.setdefault(key, value)


load_env()

llm = ChatDeepSeek(
    model="deepseek-chat",
    temperature=0,
    max_tokens=None,
    timeout=None,
    max_retries=2,
)

messages = [
    ("system", "You are a helpful coding assistant."),
    ("human", "Write a Python function for reversing a string."),
]

response = llm.invoke(messages)
print(response.content)
