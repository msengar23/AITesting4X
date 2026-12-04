"""
Jira Ticket Viewer - a simple Streamlit UI that does what the n8n workflow
01_FetchJIRATicket_AIAgent.json does: fetch a Jira issue by its ID
(the "Get an issue in Jira Software" node) and show the output for that ID,
including the attachments (uploads) on the ticket.

Run:
    pip install -r requirements.txt
    copy .env.example .env        (then fill in your Jira values)
    streamlit run app.py
"""

import os

import requests
import streamlit as st
from dotenv import load_dotenv

load_dotenv()

JIRA_BASE_URL = os.getenv("JIRA_BASE_URL", "").rstrip("/")
JIRA_EMAIL = os.getenv("JIRA_EMAIL", "")
JIRA_API_TOKEN = os.getenv("JIRA_API_TOKEN", "")
TIMEOUT = 30

FIELDS = "summary,status,priority,issuetype,assignee,reporter,created,updated,description,attachment"
IMAGE_TYPES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/bmp")


def jira_auth():
    return (JIRA_EMAIL, JIRA_API_TOKEN)


def fetch_issue(issue_key: str) -> dict:
    """Same call the n8n node makes: GET /rest/api/3/issue/{key}."""
    url = f"{JIRA_BASE_URL}/rest/api/3/issue/{issue_key}"
    resp = requests.get(
        url,
        auth=jira_auth(),
        headers={"Accept": "application/json"},
        params={"fields": FIELDS},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()


def download_attachment(attachment: dict) -> bytes:
    resp = requests.get(attachment["content"], auth=jira_auth(), timeout=TIMEOUT)
    resp.raise_for_status()
    return resp.content


def adf_to_text(node) -> str:
    """Jira Cloud v3 returns descriptions as Atlassian Document Format (JSON). Flatten to text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    node_type = node.get("type")
    if node_type == "text":
        return node.get("text", "")
    if node_type == "hardBreak":
        return "\n"
    children = "".join(adf_to_text(child) for child in node.get("content", []))
    if node_type in ("paragraph", "heading", "listItem", "codeBlock", "blockquote"):
        return children + "\n"
    return children


def config_problems() -> list[str]:
    problems = []
    if not JIRA_BASE_URL:
        problems.append("JIRA_BASE_URL is not set")
    if not JIRA_EMAIL:
        problems.append("JIRA_EMAIL is not set")
    if not JIRA_API_TOKEN:
        problems.append("JIRA_API_TOKEN is not set")
    return problems


def load_ticket(issue_key: str) -> dict:
    issue = fetch_issue(issue_key)
    fields = issue.get("fields", {})
    attachments = []
    for att in fields.get("attachment") or []:
        attachments.append(
            {
                "filename": att.get("filename", "file"),
                "mime": att.get("mimeType", "application/octet-stream"),
                "size": att.get("size", 0),
                "data": download_attachment(att),
            }
        )
    return {
        "key": issue.get("key", issue_key),
        "url": f"{JIRA_BASE_URL}/browse/{issue.get('key', issue_key)}",
        "fields": fields,
        "description": adf_to_text(fields.get("description")).strip(),
        "attachments": attachments,
        "raw": issue,
    }


def name_of(field_value, default="-"):
    if isinstance(field_value, dict):
        return field_value.get("displayName") or field_value.get("name") or default
    return default


def show_ticket(ticket: dict):
    fields = ticket["fields"]
    st.subheader(f"[{ticket['key']}]({ticket['url']}) - {fields.get('summary', '')}")

    c1, c2, c3 = st.columns(3)
    c1.metric("Status", name_of(fields.get("status")))
    c2.metric("Priority", name_of(fields.get("priority")))
    c3.metric("Type", name_of(fields.get("issuetype")))

    c4, c5 = st.columns(2)
    c4.write(f"**Assignee:** {name_of(fields.get('assignee'), 'Unassigned')}")
    c4.write(f"**Reporter:** {name_of(fields.get('reporter'))}")
    c5.write(f"**Created:** {fields.get('created', '-')}")
    c5.write(f"**Updated:** {fields.get('updated', '-')}")

    st.markdown("### Description")
    st.text(ticket["description"] or "No description.")

    st.markdown(f"### Attachments ({len(ticket['attachments'])})")
    if not ticket["attachments"]:
        st.info("This ticket has no attachments.")
    for i, att in enumerate(ticket["attachments"]):
        with st.container(border=True):
            st.write(f"**{att['filename']}** - {att['mime']} - {att['size']} bytes")
            if att["mime"] in IMAGE_TYPES:
                st.image(att["data"], caption=att["filename"])
            st.download_button(
                label="Download",
                data=att["data"],
                file_name=att["filename"],
                mime=att["mime"],
                key=f"dl_{ticket['key']}_{i}",
            )

    with st.expander("Raw Jira response (JSON)"):
        st.json(ticket["raw"])


# ---------- UI ----------
st.set_page_config(page_title="Jira Ticket Viewer", page_icon="🎫", layout="wide")
st.title("🎫 Jira Ticket Viewer")
st.caption("Enter a Jira issue ID to fetch its details and attachments.")

problems = config_problems()
if problems:
    st.error("Missing configuration in .env: " + ", ".join(problems))

with st.form("lookup"):
    issue_key = st.text_input("Jira Issue ID", placeholder="e.g. VWO-123").strip()
    submitted = st.form_submit_button("Fetch ticket", type="primary")

if submitted:
    if problems:
        st.session_state.pop("ticket", None)
        st.warning("Fix the configuration first.")
    elif not issue_key:
        st.warning("Please enter a Jira issue ID.")
    else:
        try:
            with st.spinner(f"Fetching {issue_key} from Jira..."):
                st.session_state["ticket"] = load_ticket(issue_key)
        except requests.HTTPError as exc:
            st.session_state.pop("ticket", None)
            code = exc.response.status_code if exc.response is not None else "?"
            hints = {
                401: "Authentication failed - check JIRA_EMAIL and JIRA_API_TOKEN.",
                403: "Access denied - your account cannot see this issue.",
                404: "Issue not found - check the ID and JIRA_BASE_URL.",
            }
            st.error(f"Jira returned HTTP {code}. {hints.get(code, '')}")
        except requests.RequestException as exc:
            st.session_state.pop("ticket", None)
            st.error(f"Could not reach Jira: {exc}")

if "ticket" in st.session_state:
    show_ticket(st.session_state["ticket"])
