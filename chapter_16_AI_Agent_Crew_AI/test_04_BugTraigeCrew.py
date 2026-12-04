# Define Your QA Team
# # Our task of BugTriageCrew is to 
# prioritize, analyze, find RCA (root cause analysis) 
# for these applications. 
# In short -> Why bug occurs? 

# Daily - MT - 30min for 30 people( target 10-20 Bugs)
# Man hours per month -> 30*30*20 -> 18000/60 ->
# Waste ->  30 hour man , 300$ -> ~ $10000, ~5-10Lac ->

# # Sample bug report
# bug_report = """
# Bug Title: Shopping cart total shows $0.00 after applying discount code
# Bug ID: BUG-4521
# Reporter: manual_tester_jane
# Environment: Production, Chrome 120, Windows 11
# Severity (Reporter): High

# Steps to Reproduce:
# 1. Add 3+ items to shopping cart (total > $50)
# 2. Apply discount code "SAVE20" (20% off)
# 3. Observe the cart total

# Actual Result: Cart total shows $0.00 instead of discounted price
# Expected Result: Cart total should show original price minus 20%

# Additional Info:
# - Happens only when cart has 3+ items
# - Works fine with 1-2 items
# - Started after last Friday's deployment (v2.4.1)
# - No errors in browser console
# - API response shows correct discounted amount
# """


""" QA Bug Triage Agents — Each agent is a specialist."""

from crewai import Agent,Task, Crew, Process
from crewai import LLM
from dotenv import load_dotenv
import os
load_dotenv()  
groq_llm = LLM(
    model=f"openai/{os.getenv('GROQ_MODEL')}",
    api_key=os.getenv("GROQ_API_KEY"),
    base_url=os.getenv("GROQ_BASE_URL"),
)

# Agent 1: Bug Triage Analyst
# Agent 2: Root Cause Investigator
# Agent 3: Test Recommendation Agent



# Task 1: Classify the bug
# Task 2: Investigate root cause (uses triage output as context)
# Task 3: Recommend tests (uses both previous outputs)

# How to fetch from the JIRA?
# JIRA API, JIRA MCP (yes)

def fetch_jira_ticket(bug_id):
    pass

bug_report = """
Bug Title: Shopping cart total shows $0.00 after applying discount code
Bug ID: BUG-4521
Reporter: manual_tester_jane
Environment: Production, Chrome 120, Windows 11
Severity (Reporter): High

Steps to Reproduce:
1. Add 3+ items to shopping cart (total > $50)
2. Apply discount code "SAVE20" (20% off)
3. Observe the cart total

Actual Result: Cart total shows $0.00 instead of discounted price
Expected Result: Cart total should show original price minus 20%

Additional Info:
- Happens only when cart has 3+ items
- Works fine with 1-2 items
- Started after last Friday's deployment (v2.4.1)
- No errors in browser console
- API response shows correct discounted amount
"""

# Agent 1: Bug Triage Analyst
bug_analyst = Agent(
    role="Senior Bug Triage Analyst",
    goal="Classify bugs by severity, priority, and affected component accurately",
    backstory="You are a QA lead with 10+ years of experience triaging production bugs.",
    llm=groq_llm,
    verbose=True,
)
# Agent 2: Root Cause Investigator
root_cause_agent = Agent(
    role="Root Cause Investigator",
    goal="Determine the most likely technical root cause of a bug and explain why it occurs",
    backstory="You are a senior engineer who debugs e-commerce systems and finds RCA from symptoms.",
    llm=groq_llm,
    verbose=True,
)
# Agent 3: Test Recommendation Agent
test_recommender = Agent(
    role="Test Strategy Specialist",
    goal="Recommend regression and edge-case tests that prevent this bug from recurring",
    backstory="You are an SDET who designs practical, automatable test cases.",
    llm=groq_llm,
    verbose=True,
)

# Task 1: Bug Triage
triage_task = Task(
    description=f"Triage this bug report. Give severity, priority, component, and a short justification.\n{bug_report}",
    expected_output="Severity, priority, affected component, and justification in a short structured report.",
    agent=bug_analyst,
)

# Task 2: Investigate root cause (uses triage output as context)
root_cause_task = Task(
    description="Using the bug report and triage result, identify the most likely root cause and supporting evidence.",
    expected_output="Top 2-3 root cause hypotheses ranked by likelihood, with reasoning.",
    agent=root_cause_agent,
    context=[triage_task],
)

# Task 3: Recommend Test
test_task = Task(
    description="Recommend test cases (functional, boundary, regression) based on the triage and root cause.",
    expected_output="A list of 5-8 concrete test cases with steps and expected results.",
    agent=test_recommender,
    context=[triage_task, root_cause_task],
)


crew = Crew(
    agents=[bug_analyst, root_cause_agent, test_recommender],
    tasks=[triage_task, root_cause_task, test_task],
    process=Process.sequential,
    verbose=True
)

print("🔍 QA Bug Triage Crew — Starting Analysis")
print("=" * 60)

result = crew.kickoff()
print("\n" + "=" * 60)
print("📋 FINAL TRIAGE REPORT")
print("=" * 60)
print(result)