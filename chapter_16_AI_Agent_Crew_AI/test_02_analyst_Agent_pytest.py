# Test Analyst Agent
#
# A senior QA with 15 years (JIRA MD)
# of experience. Based on the feature,
# it will just analyze the requirement
# and suggest 5-10 test cases (P0 test cases).

import os
import re
from pathlib import Path
from unittest.mock import patch

import pytest
from crewai import LLM, Agent, Crew, Task
from dotenv import load_dotenv  # Step 5 fix - standard library instead of hand-rolled parser

# Step 5 fix - explicit path, .env values override stale shell variables
ENV_PATH = Path(__file__).parent / ".env"
load_dotenv(ENV_PATH, override=True)

REQUIRED_ENV = ["GROQ_MODEL", "GROQ_API_KEY", "GROQ_BASE_URL"]

SAMPLE_OUTPUT = "\n".join(f"{i}. Test case {i}" for i in range(1, 7))


# Step 4 fix - build the LLM/Agent/Task/Crew in a fixture, not at import time,
# so a config problem skips the tests instead of breaking collection.
@pytest.fixture
def crew():
    # Step 3 - fail clearly (skip) instead of building "openai/None" with empty keys
    missing = [name for name in REQUIRED_ENV if not os.getenv(name)]
    if missing:
        pytest.skip(f"Missing required env vars in {ENV_PATH}: {', '.join(missing)}")

    # Step 9 - Groq is used through its OpenAI-compatible endpoint, so the
    # "openai/" prefix is correct as long as GROQ_BASE_URL is that endpoint
    # (https://api.groq.com/openai/v1).
    groq_llm = LLM(
        model=f"openai/{os.environ['GROQ_MODEL']}",
        api_key=os.environ["GROQ_API_KEY"],
        base_url=os.environ["GROQ_BASE_URL"],
    )

    # Step 7 fix - typo "Enginner" corrected (it was sent to the LLM in the prompt)
    qa_agent = Agent(
        role="QA Engineer",
        goal="Analyse the feature or the requirements, and create 5-10 P0 test cases out of it.",
        backstory=(
            "You are a senior QA engineer with 15 years of experience "
            "in test planning and test case creation."
        ),
        llm=groq_llm,
        verbose=False,  # Step 8 fix - keep test logs quiet
    )

    # Step 6 fix - the feature and priority are in `description`; the output
    # format is in `expected_output`.
    test_case_create = Task(
        description=(
            "Analyse the login page of app.vwo.com, which has a username field, "
            "a password field, a submit button and a 'Remember Me' option. "
            "Create 5-10 P0 (highest priority) test cases for it."
        ),
        expected_output=(
            "A plain numbered list (1., 2., 3., ...) of 5-10 P0 test cases, "
            "one item per test case, each with a brief description and expected "
            "result. Do not use tables."
        ),
        agent=qa_agent,
    )

    return Crew(agents=[qa_agent], tasks=[test_case_create], verbose=False)


def _check_output(result) -> None:
    text = result.raw if hasattr(result, "raw") else str(result)  # Step 8 fix
    print(text)

    # Output must not be empty
    assert text.strip(), "Agent returned empty output"

    # Output must be a numbered list with 5-10 test cases
    numbered_items = re.findall(r"^\s*\d+[.)]", text, re.MULTILINE)
    assert 5 <= len(numbered_items) <= 10, (
        f"Expected 5-10 numbered test cases, got {len(numbered_items)}"
    )


# Step 2 - the default test is offline: kickoff is mocked, no network/cost
def test_crewrunAgent_mocked(crew):
    with patch.object(Crew, "kickoff", return_value=SAMPLE_OUTPUT):
        _check_output(crew.kickoff())


# Step 2 - the live Groq call is opt-in: set RUN_LIVE_LLM=1 to run it
@pytest.mark.skipif(
    os.getenv("RUN_LIVE_LLM") != "1",
    reason="Live LLM test skipped; set RUN_LIVE_LLM=1 to run it",
)
def test_crewrunAgent_live(crew):
    _check_output(crew.kickoff())


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v", "-s"]))
