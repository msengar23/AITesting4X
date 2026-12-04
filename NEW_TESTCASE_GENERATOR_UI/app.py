import csv
import io

import streamlit as st

import core

st.set_page_config(page_title="NEW TESTCASE GENERATOR", page_icon="🧪", layout="wide")

st.markdown(
    """
    <style>
    .hero{padding:1.2rem 1.5rem;border-radius:14px;color:white;margin-bottom:1rem;
          background:linear-gradient(135deg,#4f46e5,#06b6d4);}
    .hero h1{margin:0;font-size:1.9rem}
    .hero p{margin:.2rem 0 0;opacity:.9}
    </style>
    <div class="hero"><h1>🧪 Test Case Generator Agent</h1>
    <p>JIRA ID or plain requirement &rarr; Groq / Ollama &rarr; ready-to-use test cases</p></div>
    """,
    unsafe_allow_html=True,
)

env = core.load_env()
tab_gen, tab_set = st.tabs(["🚀 Generate", "⚙️ Settings (.env)"])

# ------------------------------------------------------------------ Settings
with tab_set:
    st.subheader("Configure your .env — one value at a time")
    st.caption(f"Saved to: `{core.ENV_PATH}`")
    for key, (label, default, secret, help_) in core.ENV_FIELDS.items():
        c1, c2, c3 = st.columns([5, 1, 1], vertical_alignment="bottom")
        val = c1.text_input(
            label, value=env.get(key, ""), key=f"in_{key}", help=help_,
            type="password" if secret else "default", placeholder=default,
        )
        if c2.button("💾 Save", key=f"save_{key}", use_container_width=True):
            core.save_env_value(key, val.strip())
            st.toast(f"{key} saved", icon="✅")
            st.rerun()
        if c3.button("🗑️", key=f"del_{key}", help="Remove from .env", use_container_width=True):
            core.delete_env_value(key)
            st.session_state.pop(f"in_{key}", None)
            st.rerun()

    st.divider()
    st.markdown("**Add a custom variable**")
    a, b, c = st.columns([2, 4, 1], vertical_alignment="bottom")
    k = a.text_input("Name", key="new_k", placeholder="MY_VAR")
    v = b.text_input("Value", key="new_v")
    if c.button("➕ Add", use_container_width=True) and k.strip():
        core.save_env_value(k.strip().upper(), v)
        st.rerun()

    st.markdown("**Status**")
    s1, s2 = st.columns(2)
    jira_ok = all(env.get(x) for x in ("JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"))
    s1.metric("JIRA", "Configured ✅" if jira_ok else "Incomplete ⚠️")
    try:
        ollama_models = core.list_ollama_models(env)
        s2.metric("Ollama", f"Online ✅ ({len(ollama_models)} models)")
    except Exception:
        ollama_models = []
        s2.metric("Ollama", "Offline ❌")
    s3 = st.columns(2)[0]
    s3.metric("Groq", "Key set ✅" if env.get("GROQ_API_KEY") else "No key ⚠️")

# ------------------------------------------------------------------ Generate
with tab_gen:
    left, right = st.columns([1, 1.6], gap="large")
    with left:
        st.subheader("Input")
        mode = st.radio("Source", ["JIRA ID", "Requirement text"], horizontal=True)
        issue = None
        if mode == "JIRA ID":
            jira_id = st.text_input("JIRA ID", placeholder="KAN-7").strip()
            if st.button("🔎 Preview issue") and jira_id:
                try:
                    st.session_state["issue"] = core.fetch_jira_issue(jira_id, env)
                except Exception as e:
                    st.session_state.pop("issue", None)
                    st.error(str(e))
            issue = st.session_state.get("issue")
            if issue:
                st.info(f"**{issue['key']}** — {issue['summary']}")
                with st.expander("Description"):
                    st.text(issue["description"] or "(none)")
        else:
            req_text = st.text_area("Requirement", height=220,
                                    placeholder="As a user I want to reset my password via email...")

        st.subheader("Options")
        provider = st.radio("LLM provider", ["groq", "ollama"], horizontal=True,
                            index=0 if (env.get("LLM_PROVIDER") or "groq") == "groq" else 1)
        if provider == "groq":
            try:
                models = core.list_groq_models(env)
            except Exception:
                models = []
            default = env.get("GROQ_MODEL") or "openai/gpt-oss-120b"
        else:
            models = ollama_models
            default = env.get("OLLAMA_MODEL") or "llama3.2:3b"
        if default not in models:
            models = [default] + models
        model = st.selectbox("Model", models)
        count = st.slider("Approx. number of test cases", 3, 30, 10)
        temp = st.slider("Creativity (temperature)", 0.0, 1.0, 0.3, 0.1)
        extra = st.text_area("Extra instructions (optional)", height=70,
                             placeholder="Focus on security and boundary cases")
        go = st.button("✨ Generate test cases", type="primary", use_container_width=True)

    with right:
        st.subheader("Output")
        if go:
            try:
                if mode == "JIRA ID":
                    if not jira_id:
                        raise ValueError("Enter a JIRA ID.")
                    with st.spinner(f"Fetching {jira_id} from JIRA..."):
                        issue = core.fetch_jira_issue(jira_id, env)
                        st.session_state["issue"] = issue
                    requirement, name = core.issue_to_requirement(issue), issue["key"]
                else:
                    if not req_text.strip():
                        raise ValueError("Enter a requirement.")
                    requirement, name = req_text.strip(), "requirement"
                with st.spinner(f"Generating with {provider}: {model}..."):
                    out = core.generate_test_cases(requirement, env, model, extra, count, temp, provider)
                st.session_state["result"] = (name, out)
            except Exception as e:
                st.error(str(e))

        if "result" in st.session_state:
            name, out = st.session_state["result"]
            st.markdown(out, unsafe_allow_html=True)
            rows = core.markdown_table_to_rows(out)
            d1, d2, d3 = st.columns(3)
            d1.download_button("⬇️ Markdown", out, f"{name}_testcases.md", "text/markdown",
                               use_container_width=True)
            if rows:
                buf = io.StringIO()
                csv.writer(buf).writerows(rows)
                d2.download_button("⬇️ CSV", buf.getvalue(), f"{name}_testcases.csv", "text/csv",
                                   use_container_width=True)
            with st.expander("Raw output"):
                st.code(out, language="markdown")
        else:
            st.caption("Results will appear here.")
