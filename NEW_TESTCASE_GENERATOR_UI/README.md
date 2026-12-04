# NEW_TESTCASE_GENERATOR_UI

Streamlit app that re-implements the n8n agent `03_FetchJIRACreateTCAIAgent_Local_LLM_ollama.json`:
JIRA ID (or pasted requirement) → local Ollama LLM → test cases (Markdown / CSV download).

## Run
```
pip install -r requirements.txt
ollama pull llama3.2:3b      # or any model
streamlit run app.py
```

Open the **Settings** tab and save each value one by one; they are written to `.env`
(`JIRA_BASE_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`).
Choose Groq (needs `GROQ_API_KEY`) or local Ollama in the Generate tab. JIRA is only needed for JIRA IDs.
