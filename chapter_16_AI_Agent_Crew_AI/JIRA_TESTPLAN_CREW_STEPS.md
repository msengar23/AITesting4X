# AI-Powered QA Test Engineering Hub
## CrewAI + Jira MCP + Playwright (Python) + Allure

**Input:** a Jira ticket ID (e.g. `KAN-14`), several ticket IDs, or a JQL query
**Output (per ticket):**

| Output | Where |
|--------|-------|
| `test_plan.md`, `test_cases.md`, `playwright_tests.md` | `outputs/<KEY>/` |
| A runnable Playwright framework (pytest) | `automation/<KEY>/` |
| Raw test results and an Allure HTML report | `automation/<KEY>/allure-results/`, `automation/<KEY>/allure-report/` |

**Pipeline**

| # | Stage | Job | Output |
|---|-------|-----|--------|
| 1 | Jira Analyst agent | Fetch the ticket through the Jira MCP server (REST API as fallback), extract requirements | requirements summary |
| 2 | Test Plan Writer agent | Write a 12-section test plan | `test_plan.md` |
| 3 | Test Case Writer agent | Write a test cases table | `test_cases.md` |
| 4 | Playwright Coder agent | Convert **every** test case into a Python Playwright test with Allure markers | `playwright_tests.md` |
| 5 | Framework builder | Wrap the generated code in a pytest + Playwright + Allure framework | `automation/<KEY>/` |
| 6 | Test runner | Run the tests in Chromium with pytest | `allure-results/` |
| 7 | Allure | Build and open the HTML report | `allure-report/` |

Stages 1 to 4 are done by `crew_pipeline.py`. Stages 5 to 7 are done by `automation_runner.py`. Both are driven from the Streamlit UI in `app.py`, or from the command line.

> Everything in this guide has been run on this machine with ticket `KAN-14` and the login page `https://app.wingify.com/#/login`. Known limits are listed in Part L. Read them before you trust a green report.

---

## Part A. Prerequisites

### Step A1. Software
| Needed | Check with | Notes |
|--------|-----------|-------|
| Python 3.10 to 3.14 | `uv run python --version` | the chapter `.venv` uses 3.14 |
| `uv` | `uv --version` | manages the environment |
| Java | `java -version` | required by Allure |
| Allure CLI | `allure --version` | 2.43.0 is installed here |
| A Jira Cloud account with project access | | project key in this guide: `KAN` |
| A Groq API key | | used by CrewAI |

### Step A2. Create a Jira API token
1. Open https://id.atlassian.com/manage-profile/security/api-tokens
2. Click **Create API token**, name it (e.g. `crewai-testplan`), set an expiry.
3. Copy the token immediately. It is shown only once.

### Step A3. Fill in the chapter `.env`
File: `chapter_16_AI_Agent_Crew_AI/.env`. Rules: no quotes, no spaces around `=`, never commit it.

```
JIRA_URL=https://<your-site>.atlassian.net
JIRA_USERNAME=<your Atlassian email>
JIRA_API_TOKEN=<token from Step A2>
GROQ_API_KEY=<your Groq key>
GROQ_MODEL=openai/gpt-oss-120b
GROQ_BASE_URL=https://api.groq.com/openai/v1
TEST_USERNAME=<login email used by the automated tests>
TEST_PASSWORD=<login password used by the automated tests>
```

- `TEST_USERNAME` and `TEST_PASSWORD` are read by the framework's `conftest.py` and given to tests as fixtures. They are never written into the generated code, the Jira ticket or the report.
- If either is empty, tests that need them are **skipped** with a message, not failed.

### Step A4. Choose a Groq model that works
`llama-3.3-70b-versatile` was no longer available to this Groq account (404). List what your key can use:

```
uv run python -c "import os,requests;from dotenv import load_dotenv;load_dotenv();r=requests.get(os.getenv('GROQ_BASE_URL')+'/models',headers={'Authorization':'Bearer '+os.getenv('GROQ_API_KEY')});print('\n'.join(sorted(m['id'] for m in r.json()['data'])))"
```

Use `openai/gpt-oss-120b`. `qwen/qwen3.8-27b` was rejected as "request too large" on the free tier, which allows 8,000 tokens per minute.

### Step A5. Install the Python packages
From the chapter folder:

```
uv add "crewai-tools[mcp]" streamlit pytest-playwright allure-pytest
uv run playwright install chromium
```

| Package | Why |
|---------|-----|
| `crewai`, `crewai-tools[mcp]` | agents, tasks, `MCPServerAdapter` |
| `python-dotenv`, `requests` | `.env` loading, Jira REST fallback |
| `streamlit` | the UI |
| `pytest-playwright` | Playwright with pytest fixtures (`page`, `base_url`) |
| `allure-pytest` | writes Allure results from pytest |

---

## Part B. Jira MCP server (primary data source)

### Step B1. What MCP does here
The `mcp-atlassian` server exposes Jira as tools. The Analyst agent calls one of them (`jira_get_issue`) to read the ticket.

### Step B2. Install the server permanently
```
uv tool install mcp-atlassian
```
Running it through `uvx` on every start re-downloads packages and exceeded the adapter's 30 second connect limit. Installing it once makes startup fast.

### Step B3. Connect with the correct parameter type
In `crew_pipeline.py`, the server is described with `StdioServerParameters`, **not a plain dict** (a dict is treated as a network connection and fails with `sse_client() got an unexpected keyword argument 'command'`):

```python
from mcp import StdioServerParameters
server_params = StdioServerParameters(
    command="mcp-atlassian",
    args=[],
    env={**os.environ, "JIRA_URL": ..., "JIRA_USERNAME": ..., "JIRA_API_TOKEN": ...},
)
```

`**os.environ` is needed so the process can find `PATH` on Windows.

### Step B4. Expose only the tools you need
```python
with MCPServerAdapter(server_params, "jira_get_issue", "jira_search", connect_timeout=120) as mcp_tools:
```
- The server exposes 65 tools, including write and delete tools such as `jira_delete_issue`. Passing the two tool names keeps the agent read-only.
- Sending all 65 tools to Groq also failed: one tool had a schema Groq rejects (`jira_update_proforma_form_answers`).
- `connect_timeout=120` gives the server time to start.

### Step B5. Tell the model exactly how to call `jira_get_issue`
With `openai/gpt-oss-120b`, Groq requires **every** argument of the tool to be present. The Analyst prompt therefore lists them all with valid values (`max_epic_children: 1`, because `0` is below the minimum). If you leave arguments out, you get `missing properties: 'fields', 'expand', ...`.

### Step B6. Connection lifetime
The whole crew run happens inside the `with MCPServerAdapter(...)` block. Outside it the tools stop working.

---

## Part C. Jira REST API fallback

If MCP fails for any reason, `crew_pipeline.py` falls back to the REST API and still runs the four agents.

1. `fetch_issue_via_api(issue_key)` calls `{JIRA_URL}/rest/api/3/issue/{key}` with basic auth (email + API token) and a 30 second timeout.
2. `adf_to_text()` converts Jira's Atlassian Document Format description into plain text.
3. A non-200 response raises an error with the status code. No invented ticket content is ever used.
4. The fallback writes `outputs/<KEY>/run_info.txt`. The UI uses that file to show "MCP failed; REST fallback was used". The file is deleted at the start of each run so it always reflects the current run.

---

## Part D. The four agents and their tasks

All agents use the Groq LLM built in `make_llm()` (`openai/` prefix plus `GROQ_MODEL`, `temperature=0.1`).

### Step D1. Jira Analyst
- Gets the MCP tools (only this agent does).
- Extracts: summary, description, acceptance criteria, user roles, business rules, validations, edge cases, open questions, assumptions.
- If acceptance criteria are absent it must say "No acceptance criteria provided".

### Step D2. Test Plan Writer
Writes a Markdown plan with 12 numbered headings in order: introduction, scope, out of scope, strategy and test types, environment and tools, entry criteria, exit criteria, test data, roles, risks, schedule, deliverables. Unknown details are written as "Insufficient information to determine".

### Step D3. Test Case Writer
One Markdown table with columns ID, Title, Priority (P0/P1/P2), Type, Preconditions, Steps, Test Data, Expected Result. IDs are `TC-001`, `TC-002`, and so on.

### Step D4. Playwright Coder
Converts **every** row of the test case table (P0, P1 and P2) into one Python test. Earlier it converted only P0 and P1, and some runs produced just one test.

Rules in the prompt:
- Use the `page` and `base_url` fixtures from pytest-playwright. No custom browser setup.
- Test function names contain the case ID (`test_tc_001_...`).
- Allure decorators on every test: `@allure.feature`, `@allure.story`, `@allure.title("TC-001 - ...")`, `@allure.severity` (CRITICAL for P0, NORMAL for P1, MINOR for P2), and a marker `@pytest.mark.p0/p1/p2`.
- Steps wrapped in `with allure.step(...)`.
- Page Object classes defined above the tests.
- Valid-login tests take the `test_username` and `test_password` fixtures. Credentials are never hard-coded, printed, or put in step names.
- A step that cannot be automated from the available facts calls `pytest.skip("reason")`. No test body is just `pass`.

### Step D5. Give the Playwright Coder verified facts: `app_hints.md`
Language models guess selectors, and wrong guesses fail every test. `app_hints.md` holds facts checked against the real app, and `crew_pipeline.py` injects it into the Playwright Coder's prompt.

What it contains for the login page:
- Base URL `https://app.wingify.com`, path `/#/login` (a hash route).
- A `LoginPage` class to copy verbatim, using the unique ids `#login-username`, `#login-password`, `#checkbox-remember` and `#js-login-btn`.
- Why: the page also has hidden forgot-password and SSO forms with the same labels and button text. `get_by_label("Email address")` and `get_by_role("button", name="Sign in")` match 4 elements and fail in Playwright strict mode.
- `#checkbox-remember` is hidden by the page's styling. Assert the visible "Remember me" label, and use the input only for state.
- The failed-login message, as reported by the user: "Your email, password, IP address or location did not match". Assert it with `expect(page.get_by_text("did not match")).to_be_visible()`. Do not pass `ignore_case`, which does not exist.
- What is **not** known (post-login page) is marked as not verified, so tests skip instead of guessing.

To support a different application, replace the contents of `app_hints.md` with that application's facts. The only reliable way to get them is to open the page and read it.

### Step D6. Run order and output files
`Process.sequential`; tasks 2, 3 and 4 write their `output_file` into `outputs/<KEY>/`.

---

## Part E. The Playwright (pytest) framework

`automation_runner.py` builds this layout per ticket from `playwright_tests.md`:

```
automation/<KEY>/
  pytest.ini               markers p0/p1/p2/smoke, --alluredir=allure-results, --clean-alluredir
  conftest.py              fixtures + failure screenshot hook
  pages/base_page.py       base Page Object
  tests/test_<key>.py      generated tests
  allure-results/          created by a run
  allure-report/           created by "Generate Allure report"
```

### Step E1. What `conftest.py` provides
- `test_username` and `test_password` fixtures, read from the environment (`.env` is loaded). A missing value skips the test.
- A 1366 x 768 browser viewport.
- A hook that attaches a full-page screenshot and the page URL to the Allure report when a test fails.

### Step E2. Building the framework
`build_framework(key, markdown)`:
1. Extracts every fenced code block from `playwright_tests.md`.
2. Fails clearly if it finds no `def test_` function. Regenerate with the Python language.
3. Writes the scaffold and the test file.

---

## Part F. Run the tests and open the Allure report

### Step F1. From the UI (recommended)
Open the **Automation & Allure** tab, then click in order:
1. **Build framework**
2. **Run test suite** (optional: show the browser, filter by priority)
3. **Generate Allure report**
4. **Open report**

### Step F2. From the command line
Run in the ticket's folder so pytest picks up `pytest.ini`:

```
cd automation\KAN-14
..\..\.venv\Scripts\python -m pytest --browser chromium --base-url https://app.wingify.com
allure generate allure-results -o allure-report --clean
allure open allure-report
```

Add `--headed` to watch the browser, or `-m p0` to run only P0 tests.

Important: run `allure open` **inside** `automation\KAN-14`. If you run it from another folder it still starts a server, but it serves nothing and every page returns 404.

`allure open` keeps running until you press Ctrl+C. It prints the address, for example `http://127.0.0.1:54453`.

### Step F3. Windows encoding
The runner reads pytest output as UTF-8 and sets `PYTHONUTF8=1`. Without it, pytest output containing non-ASCII characters crashed the run with `UnicodeDecodeError: 'charmap' codec`.

### Step F4. Last verified result (KAN-14)
8 test cases generated, 8 tests built, **7 passed, 1 skipped** in about 38 seconds. The skipped test is the successful-login case, because the post-login page is not known.

---

## Part G. The Streamlit UI

### Step G1. Run it
From the chapter folder:

```
uv run streamlit run app.py
```

If port 8501 is busy (other Streamlit apps on this machine use 8501, 8502, 8503 and 8512), choose a free one:

```
uv run streamlit run app.py --server.port 8765
```

Then open http://localhost:8765. Do not share the "External URL" Streamlit prints; it is your public IP.

### Step G2. Layout
- **Header:** "AI-Powered QA Test Engineering Hub", the subtitle, and status badges (Jira Connected, Groq Connected, CrewAI Powered, Playwright + Allure). The badges turn red if a service is not configured. Values are never shown.
- **Sidebar:** automation language (Python), maximum tickets, model name, Allure CLI status.
- **Tab 1, Generate Artifacts:** input mode (Single, Multiple, JQL), **Preview tickets**, then **Generate test artifacts** with a live status panel.
- **Tab 2, Review Results:** metrics, a tab each for plan, cases and Playwright code, per-file download, ZIP of everything. A failed ticket shows its error and does not stop the others.
- **Tab 3, Automation & Allure:** base URL (default `https://app.wingify.com`), priority filter (all, p0, p1, p2), headed mode, the four buttons from Step F1, pass/fail/skipped counts, the run log, and ZIP downloads of the framework and the report.

### Step G3. Input rules
Keys are split on commas and new lines, uppercased, validated with `^[A-Z][A-Z0-9]+-\d+$`, de-duplicated in order, and capped at the "max tickets" setting. JQL goes through `/rest/api/3/search/jql`.

### Step G4. State
Streamlit reruns the script on every click, so results are kept in `st.session_state`.

---

## Part H. Project layout

| File | Contents |
|------|----------|
| `crew_pipeline.py` | config, MCP and REST access, four agents and tasks, `run_crew_for_ticket(key)`, command-line entry point |
| `automation_runner.py` | `build_framework`, `run_suite`, `generate_report`, `open_report` |
| `app.py` | Streamlit UI |
| `app_hints.md` | verified facts about the application under test |
| `outputs/<KEY>/` | generated documents |
| `automation/<KEY>/` | generated framework, results and report |
| `.env` | secrets (never commit) |

`crew_pipeline.py` was previously `test.py`. It was renamed because Python already has a built-in package called `test`, which would shadow it on import.

Add `outputs/`, `automation/` and `.env` to `.gitignore`.

---

## Part I. How to run end to end

1. Complete Part A (once).
2. Make sure the ticket has real acceptance criteria and test data. A vague ticket produces vague tests.
3. Check `app_hints.md` matches the application you are testing.
4. Generate. Either use the UI (Tab 1), or the command line:
   ```
   uv run python crew_pipeline.py --issue KAN-14
   ```
   The log should show `MCP tools: ['jira_get_issue', 'jira_search']` and `MCP pipeline completed`. If it says `switching to Jira REST API`, MCP failed and the fallback was used.
5. Build the framework, run the suite, generate and open the Allure report (Part F).
6. Read the report, then fix the ticket or `app_hints.md` and regenerate if needed.

---

## Part J. Verification checklist

1. `.env` has all the keys in Step A3, with no spaces or quotes.
2. `allure --version` and `java -version` work.
3. The log shows the MCP tool names and no fallback message.
4. `test_plan.md` has all 12 headings; `test_cases.md` is one table.
5. The number of tests in `automation/<KEY>/tests/` equals the number of rows in `test_cases.md`.
6. Every test has `@allure.title` and `@allure.severity`, and none is only `pass`.
7. The test code has no password or `.env` value in it.
8. The run finishes with a pytest summary line, and `allure-report/index.html` exists.
9. The Allure report totals match the pytest summary.
10. A failed test has a screenshot attached in the report.

---

## Part K. Common problems and what they mean

| Symptom | Likely cause | Fix |
|---------|--------------|-----|
| `Missing .env configuration: ...` | a required key is empty | Step A3 |
| `401 Unauthorized` from Jira | wrong email or token | Steps A2 and A3 |
| `sse_client() got an unexpected keyword argument 'command'` | server params passed as a dict | use `StdioServerParameters` (B3) |
| `Couldn't connect to the MCP server after 30 seconds` | `uvx` downloading on each start | `uv tool install mcp-atlassian` and `connect_timeout=120` (B2, B4) |
| `invalid JSON schema for tool jira_update_proforma_form_answers` | all 65 tools sent to Groq | pass only the tool names you need (B4) |
| `missing properties: 'fields', 'expand', ...` or `max_epic_children: minimum 1` | `jira_get_issue` called without all arguments | list every argument in the prompt (B5) |
| `Model ... not found` (404) | model not available to your Groq key | Step A4 |
| `429 Request too large` / `429 rate limit` | free-tier tokens per minute | use `openai/gpt-oss-120b`, run tickets one at a time |
| `UnicodeDecodeError: 'charmap'` when running tests | Windows default text encoding | read output as UTF-8 (F3) |
| `strict mode violation: get_by_label(...) resolved to 4 elements` | page has hidden duplicate forms | locate by unique ids, use `app_hints.md` (D5) |
| `expect(...).to_be_visible()` fails on the Remember me checkbox | the real input is hidden | assert the visible label instead (D5) |
| `get_by_text() got an unexpected keyword argument 'ignore_case'` | model invented an argument | state the exact assertion in the hints (D5) |
| tests skip with "... not defined" | the ticket or hints lack that information | add expected results to the ticket or `app_hints.md` |
| a login test skips or fails with "IP address or location did not match" | the app may reject a valid user from an unrecognised network | run from an allowed network or use an allowed test account |
| Allure report page shows 404 | `allure open` run from the wrong folder | run it inside `automation\<KEY>` (F2) |
| `Port 8501 is not available` | another Streamlit app is using it | pick another port (G1) |
| UI results vanish on click | state not saved | results are kept in `st.session_state` (G4) |

---

## Part L. Known limits

- **Output varies between runs.** The Test Case Writer can return a different number and mix of cases each time, so the number of tests changes. Review `test_cases.md` before relying on a run.
- **A green report is not full coverage.** A skipped test means the information needed to assert was missing. Skips are reported honestly, not hidden as passes.
- **Selectors are only as good as the facts you give.** Without `app_hints.md`, the agent guesses locators and tests fail.
- **Some assertions are assumptions.** In the last run, the empty-username and empty-password tests expected the same "did not match" message as a wrong password. The ticket did not say that. It passed, but confirm it is the intended behaviour.
- **Successful login is untested** until the post-login page (URL or heading) is described in the ticket or `app_hints.md`.
- **The framework runner supports Python only.**
- **Real credentials are used against a live site.** Use a dedicated test account.
