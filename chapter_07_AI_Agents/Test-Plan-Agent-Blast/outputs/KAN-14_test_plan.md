# Test Plan — KAN-14: Login test cases for VWO application

> ⚠️ **AI-generated draft — requires human review.**
> This test plan was produced automatically from a Jira issue. It is a starting point, not a substitute for QA judgement. Review every case and add any missing domain or business-critical scenarios.

## At a Glance

| | |
|---|---|
| **Test cases** | 3 (1 positive · 2 negative/edge) |
| **Focus areas** | Not specified in the Jira issue. |
| **Techniques** | Boundary Value Analysis · Equivalence Partitioning |
| **Grounding** | ⚠️ Low — no description or acceptance criteria on this issue |
| **Review status** | ⚠️ Draft — human review required |

## Details

| Field | Value |
|---|---|
| Jira Issue | [KAN-14](https://vandysengar.atlassian.net/browse/KAN-14) |
| Summary | Login test cases for VWO application |
| Type | Epic |
| Priority | Medium |
| Status | In Progress |
| Components | None |
| Model | `openai/gpt-oss-120b` |
| Generated | 2026-11-28 21:17 |

## 1. Objective

This test plan verifies the basic login functionality of the VWO application, ensuring that users can authenticate with valid credentials and that appropriate handling occurs for invalid or missing inputs.

## 2. Preconditions

- Access to the VWO application login page
- Test environment is up and reachable

## 3. Test Data

- Valid username and password
- Invalid username and/or password
- Empty username and/or password fields

## 4. Test Cases

### Summary

| ID | Test case | Priority | Type | Technique |
|---|---|---|---|---|
| TC-001 | Login with valid credentials | High | Positive | Equivalence Partitioning |
| TC-002 | Login with invalid credentials | Medium | Negative | Equivalence Partitioning |
| TC-003 | Login with empty username and password fields | Low | Edge | Boundary Value Analysis |

### TC-001 — Login with valid credentials

- **Priority:** High
- **Type:** Positive
- **Technique:** Equivalence Partitioning
- **Traceability:** Not specified in the Jira issue.

**Steps:**

1. Navigate to the VWO login page
2. Enter a valid username
3. Enter a valid password
4. Click the Login button

**Expected Result:** Not specified in the Jira issue.

### TC-002 — Login with invalid credentials

- **Priority:** Medium
- **Type:** Negative
- **Technique:** Equivalence Partitioning
- **Traceability:** Not specified in the Jira issue.

**Steps:**

1. Navigate to the VWO login page
2. Enter an invalid username or password
3. Click the Login button

**Expected Result:** Not specified in the Jira issue.

### TC-003 — Login with empty username and password fields

- **Priority:** Low
- **Type:** Edge
- **Technique:** Boundary Value Analysis
- **Traceability:** Not specified in the Jira issue.

**Steps:**

1. Navigate to the VWO login page
2. Leave the username field empty
3. Leave the password field empty
4. Click the Login button

**Expected Result:** Not specified in the Jira issue.

## 5. Coverage Summary

<!-- Computed by code from the validated test cases — not model-authored. -->

| Dimension | Breakdown |
|---|---|
| Total cases | 3 |
| By priority | High: 1 · Medium: 1 · Low: 1 |
| By type | Positive: 1 · Negative: 1 · Edge: 1 |
| By technique | Boundary Value Analysis: 1 · Equivalence Partitioning: 2 |

## 6. Risks

- Minimal grounding; no description or acceptance criteria provided; test plan is speculative and may miss required behaviours

## 7. Out of Scope

- Password recovery flow
- Multi-factor authentication
- Account lockout after repeated failures
- User registration process
