"""
app.py - AI-Powered QA Test Engineering Hub (Streamlit UI).

Jira ticket -> requirements analysis -> test plan -> test cases ->
Playwright (pytest) automation -> Allure report.

Run from this folder:
    uv run streamlit run app.py
"""

from __future__ import annotations

import html
import io
import json
import re
import zipfile

import requests
import streamlit as st

import automation_runner as ar
import crew_pipeline as cp

MAX_TICKETS_DEFAULT = 10
OUTPUT_FILES = {
    "Test Plan": "test_plan.md",
    "Test Cases": "test_cases.md",
    "Playwright": "playwright_tests.md",
}

# ---------------------------------------------------------------------------
# Styling
# ---------------------------------------------------------------------------

CSS = """
<style>
.block-container { padding-top: 2rem; max-width: 1200px; }
.hub-header {
    background: #ffffff; border: 1px solid #e6e9ef; border-radius: 14px;
    padding: 1.4rem 1.6rem 1.1rem 1.6rem; margin-bottom: 1.2rem;
    box-shadow: 0 1px 3px rgba(16,24,40,.06);
}
.hub-title { display:flex; align-items:center; gap:.9rem; margin:0; }
.hub-title h1 { margin:0; padding:0; font-size:2rem; line-height:1.2; color:#0b1220; }
.hub-sub { color:#4b5565; margin:.6rem 0 0 0; font-size:1.02rem; }
.hub-divider { border:none; border-top:1px solid #eef0f4; margin:1rem 0 .8rem 0; }
.badges { display:flex; gap:.6rem; flex-wrap:wrap; }
.badge { padding:.25rem .8rem; border-radius:999px; font-size:.85rem; font-weight:600; }
.badge-ok   { background:#d9f5e1; color:#14733a; }
.badge-info { background:#dbeafe; color:#1d5fc4; }
.badge-bad  { background:#fde2e2; color:#b42318; }
.section-label {
    font-weight:700; color:#0b1220; font-size:1.05rem; margin:.2rem 0 .4rem 0;
}
div[data-testid="stMetric"] {
    background:#ffffff; border:1px solid #e6e9ef; border-radius:12px;
    padding:.8rem 1rem;
}
.stTabs [data-baseweb="tab"] { font-weight:600; }
</style>
"""

SHIELD_SVG = (
    '<svg width="34" height="34" viewBox="0 0 24 24" fill="none" '
    'stroke="#1d5fc4" stroke-width="2" stroke-linecap="round" '
    'stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>'
    '<polyline points="9 12 11 14 15 10"/></svg>'
)


def badge(text: str, kind: str) -> str:
    return f'<span class="badge badge-{kind}">{html.escape(text)}</span>'


def render_header(jira_ok: bool, groq_ok: bool) -> None:
    badges = "".join(
        [
            badge("Jira Connected" if jira_ok else "Jira Not Configured",
                  "ok" if jira_ok else "bad"),
            badge("Groq Connected" if groq_ok else "Groq Not Configured",
                  "ok" if groq_ok else "bad"),
            badge("CrewAI Powered", "info"),
            badge("Playwright + Allure", "info"),
        ]
    )
    st.markdown(
        '<div class="hub-header">'
        f'<div class="hub-title">{SHIELD_SVG}<h1>AI-Powered QA Test Engineering Hub</h1></div>'
        '<p class="hub-sub">Intelligent Jira Requirements Analysis &bull; Test Planning '
        "&bull; Test Case Generation &bull; Playwright Automation</p>"
        '<hr class="hub-divider">'
        f'<div class="badges">{badges}</div>'
        "</div>",
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Input handling
# ---------------------------------------------------------------------------

def search_issues_via_api(jql: str, limit: int) -> list[str]:
    """Run a JQL query through the Jira REST API and return issue keys."""
    response = requests.get(
        f"{cp.JIRA_URL}/rest/api/3/search/jql",
        auth=(cp.JIRA_USERNAME, cp.JIRA_API_TOKEN),
        headers={"Accept": "application/json"},
        params={"jql": jql, "maxResults": limit, "fields": "key"},
        timeout=30,
    )
    if response.status_code != 200:
        raise RuntimeError(
            f"JQL search failed: HTTP {response.status_code} - {response.text[:300]}"
        )
    return [item["key"] for item in response.json().get("issues", [])]


def resolve_issue_keys(mode: str, text: str, limit: int) -> tuple[list[str], list[str]]:
    """Return (valid_keys, problems). Keys are uppercased, unique, capped."""
    problems: list[str] = []

    if mode == "JQL":
        if not text.strip():
            return [], ["Enter a JQL query."]
        raw = search_issues_via_api(text.strip(), limit)
    else:
        raw = [p for p in re.split(r"[,\n]+", text) if p.strip()]

    keys: list[str] = []
    for item in raw:
        try:
            key = cp.validate_issue_key(item)
        except ValueError:
            problems.append(f"Invalid key skipped: {item.strip()!r}")
            continue
        if key in keys:
            problems.append(f"Duplicate removed: {key}")
            continue
        keys.append(key)

    if len(keys) > limit:
        problems.append(f"Only the first {limit} tickets are used.")
        keys = keys[:limit]
    return keys, problems


# ---------------------------------------------------------------------------
# File helpers
# ---------------------------------------------------------------------------

def read_output(key: str, filename: str) -> str | None:
    path = cp.OUTPUT_ROOT / key / filename
    return path.read_text(encoding="utf-8") if path.exists() else None


def zip_folders(folders: list) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for folder in folders:
            for path in folder.rglob("*"):
                if path.is_file():
                    archive.write(path, str(path.relative_to(folder.parent)))
    return buffer.getvalue()


def strip_code_fence(text: str) -> str:
    lines = text.strip().splitlines()
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip().startswith("```"):
        lines = lines[:-1]
    return "\n".join(lines)


def tickets_with_output() -> list[str]:
    if not cp.OUTPUT_ROOT.exists():
        return []
    return sorted(
        p.name for p in cp.OUTPUT_ROOT.iterdir()
        if p.is_dir() and (p / "playwright_tests.md").exists()
    )


def allure_status_counts(key: str) -> dict[str, int]:
    counts = {"passed": 0, "failed": 0, "broken": 0, "skipped": 0}
    results = ar.framework_dir(key) / "allure-results"
    for path in results.glob("*-result.json"):
        try:
            status = json.loads(path.read_text(encoding="utf-8")).get("status")
        except (OSError, ValueError):
            continue
        if status in counts:
            counts[status] += 1
    return counts


# ---------------------------------------------------------------------------
# Page setup
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="AI-Powered QA Test Engineering Hub",
    page_icon=":shield:",
    layout="wide",
)
st.markdown(CSS, unsafe_allow_html=True)

st.session_state.setdefault("keys", [])
st.session_state.setdefault("results", {})
st.session_state.setdefault("runs", {})

jira_ok = bool(cp.JIRA_URL and cp.JIRA_USERNAME and cp.JIRA_API_TOKEN)
groq_ok = bool(cp.GROQ_API_KEY)
try:
    cp.validate_config()
    config_ok = True
    config_error = ""
except Exception as exc:  # noqa: BLE001
    config_ok = False
    config_error = str(exc)

render_header(jira_ok, groq_ok)

# ---------------------------------------------------------------------------
# Sidebar: settings
# ---------------------------------------------------------------------------

with st.sidebar:
    st.header("Settings")
    st.markdown('<div class="section-label">Generation</div>', unsafe_allow_html=True)
    language = st.selectbox(
        "Automation language",
        ["Python"],
        help="The Playwright + Allure framework runner supports Python (pytest).",
    )
    max_tickets = st.number_input(
        "Max tickets per run", min_value=1, max_value=25, value=MAX_TICKETS_DEFAULT
    )

    st.markdown('<div class="section-label">Environment</div>', unsafe_allow_html=True)
    st.write("LLM model:", f"`{cp.GROQ_MODEL}`")
    st.write("Allure CLI:", "available" if ar.allure_available() else "**not found**")

    if config_error:
        st.error(config_error)
    st.caption("Credentials are read from `.env` and are never displayed.")

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------

tab_generate, tab_results, tab_auto = st.tabs(
    ["1. Generate Artifacts", "2. Review Results", "3. Automation & Allure"]
)

# --- Tab 1: generate -------------------------------------------------------
with tab_generate:
    st.markdown('<div class="section-label">Jira source</div>', unsafe_allow_html=True)
    mode = st.radio(
        "Input mode",
        ["Single Jira", "Multiple Jiras", "JQL"],
        horizontal=True,
        label_visibility="collapsed",
    )

    if mode == "Single Jira":
        text = st.text_input("Jira issue key", placeholder="KAN-5")
    elif mode == "Multiple Jiras":
        text = st.text_area(
            "Jira issue keys (one per line or comma-separated)",
            placeholder="KAN-5\nKAN-6",
        )
    else:
        text = st.text_area("JQL query", placeholder='project = KAN AND status = "To Do"')

    if st.button("Preview tickets"):
        try:
            keys, problems = resolve_issue_keys(mode, text, int(max_tickets))
            st.session_state["keys"] = keys
            for problem in problems:
                st.warning(problem)
            if not keys:
                st.error("No valid tickets found.")
        except Exception as exc:  # noqa: BLE001
            st.session_state["keys"] = []
            st.error(f"Could not resolve tickets: {exc}")

    if st.session_state["keys"]:
        st.success("Tickets to process: " + ", ".join(st.session_state["keys"]))

    st.divider()
    can_run = config_ok and bool(st.session_state["keys"])
    if st.button("Generate test artifacts", type="primary", disabled=not can_run):
        cp.AUTOMATION_LANGUAGE = language
        keys = st.session_state["keys"]
        results: dict[str, dict] = {}
        progress = st.progress(0.0)

        with st.status("Running the 4-agent crew...", expanded=True) as status:
            for index, key in enumerate(keys, start=1):
                st.write(
                    f"Ticket {index} of {len(keys)}: **{key}** "
                    "(Analyst, Plan Writer, Case Writer, Playwright Coder)"
                )
                try:
                    folder = cp.run_crew_for_ticket(key)
                    results[key] = {
                        "ok": True,
                        "rest_fallback": (folder / "run_info.txt").exists(),
                    }
                    st.write(f"{key}: done")
                except Exception as exc:  # noqa: BLE001 - one failure must not stop the rest
                    results[key] = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                    st.write(f"{key}: failed")
                progress.progress(index / len(keys))

            failed = sum(1 for r in results.values() if not r["ok"])
            status.update(
                label=f"Finished: {len(keys) - failed} succeeded, {failed} failed",
                state="complete" if not failed else "error",
                expanded=False,
            )
        st.session_state["results"] = results
        st.info("Open the **Review Results** tab to see the output.")

# --- Tab 2: results --------------------------------------------------------
with tab_results:
    results = st.session_state["results"]
    if not results:
        st.info("No results in this session yet. Generate artifacts first.")
    else:
        ok_keys = [k for k, r in results.items() if r["ok"]]
        c1, c2, c3 = st.columns(3)
        c1.metric("Tickets processed", len(results))
        c2.metric("Succeeded", len(ok_keys))
        c3.metric("Failed", len(results) - len(ok_keys))

        if ok_keys:
            st.download_button(
                "Download all as ZIP",
                data=zip_folders([cp.OUTPUT_ROOT / k for k in ok_keys]),
                file_name="jira_test_artifacts.zip",
                mime="application/zip",
            )

        for key, result in results.items():
            with st.expander(key, expanded=len(results) == 1):
                if not result["ok"]:
                    st.error(f"{key} failed: {result['error']}")
                    continue

                if result["rest_fallback"]:
                    st.warning("MCP failed for this ticket; the Jira REST API fallback was used.")
                else:
                    st.caption("Data source: Jira MCP")

                tabs = st.tabs(list(OUTPUT_FILES))
                for tab, (label, filename) in zip(tabs, OUTPUT_FILES.items()):
                    with tab:
                        content = read_output(key, filename)
                        if content is None:
                            st.info(f"{filename} was not created.")
                            continue
                        if label == "Playwright":
                            st.code(strip_code_fence(content), language="python")
                        else:
                            st.markdown(content)
                        st.download_button(
                            f"Download {filename}",
                            data=content,
                            file_name=f"{key}_{filename}",
                            key=f"dl_{key}_{filename}",
                        )

# --- Tab 3: automation + Allure -------------------------------------------
with tab_auto:
    available = tickets_with_output()
    if not available:
        st.info("Generate artifacts for a ticket first. Nothing to automate yet.")
    else:
        st.markdown('<div class="section-label">Run configuration</div>', unsafe_allow_html=True)
        a1, a2, a3 = st.columns([2, 3, 2])
        key = a1.selectbox("Ticket", available)
        base_url = a2.text_input(
            "Application base URL",
            value=st.session_state.get("base_url", "https://app.wingify.com"),
            help="Passed to pytest as --base-url. The generated tests read it from the base_url fixture.",
        )
        st.session_state["base_url"] = base_url
        marker = a3.selectbox("Priority filter", ["all", "p0", "p1", "p2"])
        headed = st.checkbox("Show the browser (headed mode)", value=False)

        root = ar.framework_dir(key)
        built = (root / "pytest.ini").exists()

        b1, b2, b3, b4 = st.columns(4)

        if b1.button("1. Build framework", use_container_width=True):
            try:
                md = read_output(key, "playwright_tests.md") or ""
                folder, total = ar.build_framework(key, md)
                st.success(f"Framework created at `{folder}` with {total} test(s).")
                built = True
            except Exception as exc:  # noqa: BLE001
                st.error(str(exc))

        if b2.button("2. Run test suite", use_container_width=True, disabled=not built):
            with st.spinner("Running Playwright tests (Chromium)..."):
                try:
                    run = ar.run_suite(
                        key, base_url, headed=headed,
                        marker="" if marker == "all" else marker,
                    )
                    st.session_state["runs"][key] = run
                except Exception as exc:  # noqa: BLE001
                    st.error(str(exc))

        has_results = (root / "allure-results").exists() and any(
            (root / "allure-results").iterdir()
        )
        if b3.button(
            "3. Generate Allure report",
            use_container_width=True,
            disabled=not (has_results and ar.allure_available()),
        ):
            with st.spinner("Building Allure report..."):
                try:
                    report = ar.generate_report(key)
                    st.success(f"Report created at `{report}`")
                except Exception as exc:  # noqa: BLE001
                    st.error(str(exc))

        report_ready = (root / "allure-report" / "index.html").exists()
        if b4.button("4. Open report", use_container_width=True, disabled=not report_ready):
            try:
                ar.open_report(key)
                st.info("Opening the Allure report in your browser...")
            except Exception as exc:  # noqa: BLE001
                st.error(str(exc))

        if not ar.allure_available():
            st.warning("Allure CLI was not found on PATH; report buttons are disabled.")

        # --- Latest results ---
        if has_results:
            st.divider()
            st.markdown('<div class="section-label">Latest test results</div>', unsafe_allow_html=True)
            counts = allure_status_counts(key)
            total = sum(counts.values())
            m = st.columns(5)
            m[0].metric("Total", total)
            m[1].metric("Passed", counts["passed"])
            m[2].metric("Failed", counts["failed"])
            m[3].metric("Broken", counts["broken"])
            m[4].metric("Skipped", counts["skipped"])
            if total:
                st.progress(counts["passed"] / total, text="Pass rate")

        run = st.session_state["runs"].get(key)
        if run is not None:
            (st.success if run.returncode == 0 else st.error)(f"pytest: {run.summary}")
            with st.expander("Test run log"):
                st.code(run.output[-8000:] or "(no output)", language="text")

        if built:
            with st.expander("Framework files"):
                for path in sorted(root.rglob("*")):
                    if path.is_file() and "allure-" not in str(path):
                        st.text(str(path.relative_to(root)))
            d1, d2 = st.columns(2)
            d1.download_button(
                "Download framework (ZIP)",
                data=zip_folders([root]),
                file_name=f"{key}_playwright_framework.zip",
                mime="application/zip",
            )
            if report_ready:
                d2.download_button(
                    "Download Allure report (ZIP)",
                    data=zip_folders([root / "allure-report"]),
                    file_name=f"{key}_allure_report.zip",
                    mime="application/zip",
                )
