from importlib import import_module
import os

try:
    load_dotenv = import_module("dotenv").load_dotenv
except ModuleNotFoundError:
    def load_dotenv():
        env_path = os.path.join(os.path.dirname(__file__), ".env")
        try:
            with open(env_path, encoding="utf-8") as env_file:
                for line in env_file:
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        key, value = line.split("=", 1)
                        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))
        except FileNotFoundError:
            pass

load_dotenv()

def main():
    ChatGroq = import_module("langchain_groq").ChatGroq
    llm = ChatGroq(model=os.getenv('LLM_MODEL'), temperature=1)
    query = input("Enter a question related to qa")
    response = llm.invoke(query)
    print(response)

if __name__ == "__main__":
    main()