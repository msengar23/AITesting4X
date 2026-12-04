"""
test.py — Generate a Jira test plan, test cases, and Playwright scripts with CrewAI.

Scope:
- One Jira issue key per run (for example: VWO-48).
- Jira MCP is the primary source for the Analyst agent.
- Jira REST API is the fallback if MCP cannot connect or the MCP crew run fails.
- Four CrewAI agents run sequentially:
  1. Jira Analyst
  2. Test Plan Writer
  3. Test Case Writer
  4. Playwright Coder

Required .env variables:
    JIRA_URL=https://your-site.atlassian.net
    JIRA_USERNAME=your-atlassian-email
    JIRA_API_TOKEN=your-atlassian-api-token
    GROQ_API_KEY=your-groq-api-key
    GROQ_MODEL=llama-3.3-70b-versatile

Optional:
    GROQ_BASE_URL=https://api.groq.com/openai/v1
    AUTOMATION_LANGUAGE=Python

Install the packages listed in the accompanying setup instructions before running.
Do not commit .env or generated outputs to source control.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

from crewai import Agent, Crew, LLM, Process, Task

try:
    from crewai_tools import MCPServerAdapter
    from mcp import StdioServerParameters
except ImportError:
    MCPServerAdapter = None
    StdioServerParameters = None


# ---------------------------------------------------------------------------
# 1. Configuration and validation
# ---------------------------------------------------------------------------

load_dotenv()

JIRA_URL = os.getenv("JIRA_URL", "").rstrip("/")
JIRA_USERNAME = os.getenv("JIRA_USERNAME", "")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN", "")

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GROQ_BASE_URL = os.getenv(
    "GROQ_BASE_URL", "https://api.groq.com/openai/v1"
)

AUTOMATION_LANGUAGE = os.getenv("AUTOMATION_LANGUAGE", "Python")
OUTPUT_ROOT = Path("outputs")


def validate_config() -> None:
    """Fail early when required credentials are missing; never print secrets."""
    required = {
        "JIRA_URL": JIRA_URL,
        "JIRA_USERNAME": JIRA_USERNAME,
        "JIRA_API_TOKEN": JIRA_API_TOKEN,
        "GROQ_API_KEY": GROQ_API_KEY,
    }
    missing = [name for name, value in required.items() if not value]
    if missing:
        raise EnvironmentError(
            "Missing .env configuration: " + ", ".join(missing)
        )

    if not JIRA_URL.startswith(("https://", "http://")):
        raise ValueError("JIRA_URL must begin with https:// or http://")


def make_llm() -> LLM:
    """Create the Groq-backed CrewAI LLM using the OpenAI-compatible API."""
    return LLM(
        model=f"openai/{GROQ_MODEL}",
        api_key=GROQ_API_KEY,
        base_url=GROQ_BASE_URL,
        temperature=0.1,
    )


# ---------------------------------------------------------------------------
# 2. Jira REST API fallback and Atlassian Document Format conversion
# ---------------------------------------------------------------------------

def adf_to_text(value: Any) -> str:
    """
    Convert Jira Cloud's Atlassian Document Format into readable text.
    Walks nested dictionaries/lists and collects every text node.
    """
    collected: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("text"), str):
                collected.append(node["text"])
            for key, child in node.items():
                if key != "text":
                    walk(child)
        elif isinstance(node, list):
            for child in node:
                walk(child)

    walk(value)
    return "\n".join(part for part in collected if part.strip()).strip()


def fetch_issue_via_api(issue_key: str) -> str:
    """Fetch one Jira issue and return the fields required by the Analyst."""
    url = f"{JIRA_URL}/rest/api/3/issue/{issue_key}"
    response = requests.get(
        url,
        auth=(JIRA_USERNAME, JIRA_API_TOKEN),
        headers={"Accept": "application/json"},
        params={
            "fields": (
                "summary,description,issuetype,priority,status,labels,"
                "components,assignee,reporter"
            )
        },
        timeout=30,
    )

    if response.status_code != 200:
        # Do not include request headers or credentials in the error.
        raise RuntimeError(
            f"Jira REST API failed for {issue_key}: "
            f"HTTP {response.status_code} - {response.text[:500]}"
        )

    payload = response.json()
    fields = payload.get("fields", {})

    description = adf_to_text(fields.get("description")) or (
        "No description provided in the Jira issue."
    )

    # The attached guide does not identify the Jira project's custom-field
    # ID for acceptance criteria. Do not guess a customfield_NNNNN ID.
    # The Analyst should inspect the description and report if criteria
    # are absent; configure a verified project-specific field ID if needed.
    acceptance_criteria = (
        "No separately identified acceptance-criteria field was requested. "
        "Inspect the issue description. If criteria are not present there, "
        "report: No acceptance criteria provided."
    )

    labels = fields.get("labels") or []
    components = [
        item.get("name", "") for item in (fields.get("components") or [])
    ]

    return "\n".join(
        [
            f"ISSUE KEY: {payload.get('key', issue_key)}",
            f"SUMMARY: {fields.get('summary', 'Not provided')}",
            f"ISSUE TYPE: {(fields.get('issuetype') or {}).get('name', 'Not provided')}",
            f"PRIORITY: {(fields.get('priority') or {}).get('name', 'Not provided')}",
            f"STATUS: {(fields.get('status') or {}).get('name', 'Not provided')}",
            f"LABELS: {', '.join(labels) if labels else 'Not provided'}",
            f"COMPONENTS: {', '.join(components) if components else 'Not provided'}",
            f"DESCRIPTION:\n{description}",
            f"ACCEPTANCE CRITERIA:\n{acceptance_criteria}",
        ]
    )


# ---------------------------------------------------------------------------
# 3. Input validation
# ---------------------------------------------------------------------------

ISSUE_KEY_PATTERN = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def validate_issue_key(issue_key: str) -> str:
    key = issue_key.strip().upper()
    if not ISSUE_KEY_PATTERN.fullmatch(key):
        raise ValueError(
            f"Invalid Jira issue key '{issue_key}'. "
            "Expected a key such as VWO-48."
        )
    return key


# ---------------------------------------------------------------------------
# 4. CrewAI agents and tasks
# ---------------------------------------------------------------------------

def build_agents(llm: LLM, mcp_tools: list[Any] | None = None):
    """Create the four agents. Only the Analyst receives Jira MCP tools."""

    analyst = Agent(
        role="Jira Requirements Analyst",
        goal=(
            "Extract accurate, traceable requirements from the supplied "
            "Jira issue without inventing missing information."
        ),
        backstory=(
            "You are a senior business analyst experienced in Jira, "
            "requirements analysis, acceptance criteria, and ambiguity "
            "identification."
        ),
        tools=mcp_tools or [],
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    plan_writer = Agent(
        role="Test Plan Writer",
        goal="Create a complete, requirements-based QA test plan.",
        backstory=(
            "You are a senior QA lead who creates practical test plans "
            "with explicit scope, strategy, criteria, risks, and deliverables."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    case_writer = Agent(
        role="Test Case Writer",
        goal=(
            "Create traceable functional, negative, boundary, UI, and "
            "security test cases from verified ticket requirements."
        ),
        backstory=(
            "You are a senior QA engineer who writes clear, executable "
            "test cases and maps them to acceptance criteria."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    playwright_coder = Agent(
        role="Test Automation Engineer",
        goal=(
            "Convert every test case (P0, P1 and P2) into maintainable Playwright "
            f"{AUTOMATION_LANGUAGE} tests."
        ),
        backstory=(
            "You are an experienced Playwright automation engineer. "
            "You never guess selectors, URLs, or application behavior."
        ),
        llm=llm,
        verbose=False,
        allow_delegation=False,
    )

    return analyst, plan_writer, case_writer, playwright_coder


def build_tasks(
    issue_key: str,
    agents: tuple[Agent, Agent, Agent, Agent],
    output_dir: Path,
    rest_ticket_text: str | None = None,
):
    analyst, plan_writer, case_writer, playwright_coder = agents

    # Optional verified facts about the app (real selectors, URLs) so the
    # Playwright Coder does not have to guess them.
    hints_path = Path(__file__).parent / "app_hints.md"
    hints_text = (
        hints_path.read_text(encoding="utf-8").strip()
        if hints_path.exists()
        else ""
    )
    hints_block = (
        f"\nVERIFIED APPLICATION FACTS (authoritative, use exactly):\n{hints_text}\n"
        if hints_text
        else ""
    )

    if rest_ticket_text:
        analyst_instruction = f"""
Analyze this Jira issue using ONLY the Jira data supplied below.
Do not call external tools. Do not add requirements that are not present.

JIRA DATA:
{rest_ticket_text}
"""
    else:
        analyst_instruction = f"""
Retrieve Jira issue {issue_key} using the available MCP Jira "get issue"
tool. Use the actual tool exposed in this run whose name/description
corresponds to getting one issue. Do not use a search tool for this
single issue unless required by the server.
This tool's schema requires every argument, so call it with EXACTLY these
values and no others:
  issue_key: "{issue_key}"
  fields: "summary,description,issuetype,priority,status,labels,components"
  expand: null
  comment_limit: 10
  properties: null
  update_history: false
  include: null
  epic_summary_children: false
  max_epic_children: 1
  use_display_names: true
"""

    task_1 = Task(
        description=f"""
{analyst_instruction}

For Jira issue {issue_key}, extract these sections:
1. Issue key and summary
2. Description
3. Acceptance criteria
4. User roles
5. Business rules
6. Validations
7. Edge cases explicitly stated or directly implied by the ticket
8. Open questions / missing information
9. Assumptions

Strict source rules:
- Use only the Jira issue content returned by the tool or supplied above.
- If acceptance criteria are absent, state: "No acceptance criteria provided."
- Do not invent UI elements, APIs, error messages, validations, or behavior.
- Mark any necessary interpretation as "Inference (low confidence)".
- Distinguish verified facts from missing information.
""",
        expected_output=(
            "A structured requirements analysis with all nine sections. "
            "Unknown information must be explicitly identified."
        ),
        agent=analyst,
    )

    task_2 = Task(
        description=f"""
Using the Jira Analyst output for {issue_key}, write a complete test plan
in Markdown. Preserve the ticket's actual scope. Do not invent application
architecture, environments, tools, schedules, or requirements. Where the
ticket does not provide details, write "Insufficient information to determine".

Include these 12 numbered headings in exactly this order:
1. Introduction / purpose
2. Scope (in scope)
3. Out of scope
4. Test strategy and test types
5. Test environment and tools
6. Entry criteria
7. Exit criteria
8. Test data requirements
9. Roles and responsibilities
10. Risks and mitigations
11. Schedule / estimates
12. Deliverables
""",
        expected_output=(
            "A Markdown test plan containing all 12 numbered headings "
            "in the specified order."
        ),
        agent=plan_writer,
        context=[task_1],
        output_file=str(output_dir / "test_plan.md"),
    )

    task_3 = Task(
        description=f"""
Using the Jira Analyst output and Test Plan for {issue_key}, create
test cases in ONE Markdown table and nothing else.

Required columns:
ID | Title | Priority (P0/P1/P2) | Type
(functional, negative, boundary, UI, security) |
Preconditions | Steps | Test Data | Expected Result

Rules:
- Use sequential IDs: TC-001, TC-002, and so on.
- Cover every acceptance criterion at least once.
- Include relevant negative and boundary cases.
- Include UI/security cases only where supported by the ticket.
- Do not invent expected behavior or test data.
- If a value is unknown, write "Insufficient information to determine".
- Make each step clear and executable.
""",
        expected_output="One Markdown table with the required columns and cases.",
        agent=case_writer,
        context=[task_1, task_2],
        output_file=str(output_dir / "test_cases.md"),
    )

    task_4 = Task(
        description=f"""
Convert EVERY test case for {issue_key} (all priorities: P0, P1 and P2) into Playwright
{AUTOMATION_LANGUAGE} automation scripts.
{hints_block}
Rules:
- Create exactly one automated test per test case row, covering every ID in
  the table (TC-001, TC-002, ...). Do not skip any case, whatever its priority.
- Include the test case ID in each test name.
- Use accessible locators such as getByRole and getByLabel where possible.
- Use Playwright expect assertions.
- Do not use fixed sleeps.
- Put the base URL in a clearly named constant or environment variable.
- Do not guess selectors, page structure, URLs, credentials, or workflows.
- Use TODO comments where the ticket does not provide enough information.
- Keep the code grouped by feature.
- Output code blocks only, with no explanatory prose.

Framework rules (Python only; pytest + pytest-playwright + allure-pytest):
- Use the `page` fixture provided by pytest-playwright. Do not create
  browsers or contexts yourself. Do not define your own `page` fixture.
- Read the base URL from the `base_url` fixture (a plain string), not a
  hard-coded host.
- Put each test case ID in the function name, e.g. test_tc_001_login_valid.
- Decorate every test with allure: @allure.feature("..."),
  @allure.story("..."), @allure.title("TC-001 - <title>"),
  @allure.severity(allure.severity_level.CRITICAL for P0, NORMAL for P1,
  MINOR for P2), and mark it with @pytest.mark.p0, @pytest.mark.p1 or
  @pytest.mark.p2 to match the test case priority.
- Wrap logical steps in `with allure.step("..."):`.
- For any valid-login test, request the fixtures `test_username` and
  `test_password` as test arguments. They are provided by conftest.py from
  the environment. Never hard-code credentials, never print them, and never
  put them in an allure step name or attachment. For invalid-credential
  tests, use obviously fake values defined inside the test.
- Use small Page Object classes (a class per page, locators as properties,
  actions as methods) defined in the same file, above the tests.
- Never write a test body that is only `pass`. If the ticket lacks the
  information to automate a step, call pytest.skip("reason") at that point
  instead, so the report shows it as skipped, not as passed.
""",
        expected_output=(
            f"Playwright {AUTOMATION_LANGUAGE} code blocks only, "
            "one test for every test case in the table."
        ),
        agent=playwright_coder,
        context=[task_3],
        output_file=str(output_dir / "playwright_tests.md"),
    )

    return [task_1, task_2, task_3, task_4]


# ---------------------------------------------------------------------------
# 5. Run MCP first, then REST fallback
# ---------------------------------------------------------------------------

def run_crew_for_ticket(issue_key: str) -> Path:
    output_dir = OUTPUT_ROOT / issue_key
    output_dir.mkdir(parents=True, exist_ok=True)
    # Clear the marker from any earlier fallback run so it reflects this run.
    (output_dir / "run_info.txt").unlink(missing_ok=True)

    llm = make_llm()
    mcp_error: str | None = None

    if MCPServerAdapter is not None:
        server_params = StdioServerParameters(
            command="mcp-atlassian",
            args=[],
            env={
                **os.environ,
                "JIRA_URL": JIRA_URL,
                "JIRA_USERNAME": JIRA_USERNAME,
                "JIRA_API_TOKEN": JIRA_API_TOKEN,
            },
        )

        try:
            print(f"[{issue_key}] Connecting to Jira MCP...")
            # Expose only the read-only tools the Analyst needs. This also
            # avoids sending Jira write/delete tools (and a schema Groq rejects).
            with MCPServerAdapter(
                server_params,
                "jira_get_issue",
                "jira_search",
                connect_timeout=120,
            ) as mcp_tools:
                tool_names = [
                    getattr(tool, "name", type(tool).__name__)
                    for tool in mcp_tools
                ]
                print(f"[{issue_key}] MCP tools: {tool_names}")

                if not mcp_tools:
                    raise RuntimeError("MCP connected but exposed no tools.")

                agents = build_agents(llm, list(mcp_tools))
                tasks = build_tasks(issue_key, agents, output_dir)
                crew = Crew(
                    agents=list(agents),
                    tasks=tasks,
                    process=Process.sequential,
                    verbose=False,
                )

                print(f"[{issue_key}] Running four-agent CrewAI pipeline via MCP...")
                result = crew.kickoff()
                if not str(result).strip():
                    raise RuntimeError("MCP crew returned empty output.")

                print(f"[{issue_key}] MCP pipeline completed.")
                return output_dir

        except Exception as exc:
            # Do not print environment variables or request credentials.
            mcp_error = f"{type(exc).__name__}: {exc}"
            print(f"[{issue_key}] MCP failed; switching to Jira REST API.")
            print(f"[{issue_key}] MCP error: {mcp_error}")
    else:
        mcp_error = "crewai-tools MCPServerAdapter could not be imported."
        print(f"[{issue_key}] {mcp_error} Using Jira REST API.")

    # REST fallback: fetch the ticket, then run the same four-agent sequence.
    ticket_text = fetch_issue_via_api(issue_key)
    agents = build_agents(llm, mcp_tools=None)
    tasks = build_tasks(
        issue_key=issue_key,
        agents=agents,
        output_dir=output_dir,
        rest_ticket_text=ticket_text,
    )
    crew = Crew(
        agents=list(agents),
        tasks=tasks,
        process=Process.sequential,
        verbose=False,
    )

    print(f"[{issue_key}] Running four-agent CrewAI pipeline via REST fallback...")
    crew.kickoff()

    # Record the fallback path for troubleshooting without exposing secrets.
    (output_dir / "run_info.txt").write_text(
        "Data source: Jira REST API fallback\n"
        f"MCP status: {mcp_error or 'not used'}\n",
        encoding="utf-8",
    )
    return output_dir


# ---------------------------------------------------------------------------
# 6. Command-line entry point
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate Jira test plan, test cases, and Playwright scripts."
    )
    parser.add_argument(
        "--issue",
        required=False,
        default="KAN-14",
        help="One Jira issue key, for example KAN-14",
    )
    args = parser.parse_args()

    try:
        validate_config()
        issue_key = validate_issue_key(args.issue)
        result_dir = run_crew_for_ticket(issue_key)

        print("\nGeneration finished.")
        print(f"Output folder: {result_dir.resolve()}")
        for filename in (
            "test_plan.md",
            "test_cases.md",
            "playwright_tests.md",
        ):
            path = result_dir / filename
            print(f"{filename}: {'created' if path.exists() else 'not found'}")
        return 0

    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
