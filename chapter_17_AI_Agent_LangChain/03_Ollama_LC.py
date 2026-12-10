try:
    from langchain_ollama import ChatOllama  # pyright: ignore[reportMissingImports]
except ModuleNotFoundError as exc:
    raise ModuleNotFoundError(
        "The langchain-ollama package is required. Install it with: "
        "python -m pip install langchain-ollama"
    ) from exc

llm = ChatOllama(
    model="gemma3:1b",
    temperature=0,
)

messages = [
    (
        "system",
        "You are a helpful assistant ",
    ),
    ("human", "program to reverse string in python"),
]
ai_msg = llm.invoke(messages)
print(ai_msg.content)