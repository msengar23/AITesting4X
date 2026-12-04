"""
automation_runner.py - Build a Playwright (pytest + Allure) framework from the
generated test code, run it, and produce an Allure HTML report.

Layout created per ticket:
    automation/<KEY>/
        pytest.ini          markers + Allure output settings
        conftest.py         screenshot-on-failure and Allure environment info
        pages/base_page.py  base Page Object
        tests/test_<key>.py the generated tests
        allure-results/     raw results (after a run)
        allure-report/      HTML report (after "generate report")
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

AUTOMATION_ROOT = Path("automation")

PYTEST_INI = """\
[pytest]
addopts = -ra --alluredir=allure-results --clean-alluredir
testpaths = tests
markers =
    p0: critical priority
    p1: high priority
    p2: medium priority
    smoke: quick sanity checks
"""

CONFTEST = '''\
"""Shared fixtures and hooks for the generated Playwright suite."""
import os

import allure
import pytest

try:  # pick up the chapter .env when pytest is run by hand
    from dotenv import find_dotenv, load_dotenv

    load_dotenv(find_dotenv(usecwd=True))
except ImportError:
    pass


def _required_env(name: str) -> str:
    value = os.getenv(name, "")
    if not value:
        pytest.skip(f"{name} is not set in .env")
    return value


@pytest.fixture(scope="session")
def test_username() -> str:
    """Valid login user from TEST_USERNAME (never hard-coded)."""
    return _required_env("TEST_USERNAME")


@pytest.fixture(scope="session")
def test_password() -> str:
    """Valid login password from TEST_PASSWORD (never hard-coded)."""
    return _required_env("TEST_PASSWORD")


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    return {**browser_context_args, "viewport": {"width": 1366, "height": 768}}


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """Attach a full-page screenshot and the page URL to failed tests."""
    outcome = yield
    report = outcome.get_result()
    if report.when == "call" and report.failed:
        page = item.funcargs.get("page")
        if page is not None:
            try:
                allure.attach(
                    page.screenshot(full_page=True),
                    name="failure-screenshot",
                    attachment_type=allure.attachment_type.PNG,
                )
                allure.attach(
                    page.url,
                    name="page-url",
                    attachment_type=allure.attachment_type.TEXT,
                )
            except Exception:  # the page may already be closed
                pass
'''

BASE_PAGE = '''\
"""Base Page Object. Extend this for each page under test."""
from playwright.sync_api import Page


class BasePage:
    def __init__(self, page: Page, base_url: str = ""):
        self.page = page
        self.base_url = base_url.rstrip("/")

    def open(self, path: str = "/") -> None:
        self.page.goto(f"{self.base_url}{path}")
'''


@dataclass
class RunResult:
    returncode: int
    output: str
    summary: str


def extract_python_code(markdown: str) -> str:
    """Join every fenced code block; fall back to the raw text."""
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", markdown, re.DOTALL)
    code = "\n\n".join(block.strip("\n") for block in blocks) if blocks else markdown
    return code.strip() + "\n"


def count_tests(code: str) -> int:
    return len(re.findall(r"^\s*def test_", code, re.MULTILINE))


def framework_dir(key: str) -> Path:
    return AUTOMATION_ROOT / key


def build_framework(key: str, playwright_markdown: str) -> tuple[Path, int]:
    """Write the framework scaffold plus the generated tests. Returns (dir, test_count)."""
    code = extract_python_code(playwright_markdown)
    total = count_tests(code)
    if total == 0:
        raise ValueError(
            "No test functions were found in the generated Playwright output. "
            "Regenerate with the Python automation language."
        )

    root = framework_dir(key)
    (root / "tests").mkdir(parents=True, exist_ok=True)
    (root / "pages").mkdir(parents=True, exist_ok=True)

    (root / "pytest.ini").write_text(PYTEST_INI, encoding="utf-8")
    (root / "conftest.py").write_text(CONFTEST, encoding="utf-8")
    (root / "pages" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pages" / "base_page.py").write_text(BASE_PAGE, encoding="utf-8")

    test_file = root / "tests" / f"test_{key.lower().replace('-', '_')}.py"
    test_file.write_text(code, encoding="utf-8")
    return root, total


def run_suite(
    key: str,
    base_url: str,
    headed: bool = False,
    marker: str = "",
    timeout: int = 900,
) -> RunResult:
    """Run pytest inside the ticket's framework folder."""
    root = framework_dir(key)
    if not (root / "pytest.ini").exists():
        raise FileNotFoundError("Build the framework first.")

    # Clear stale report output so the new report reflects only this run.
    shutil.rmtree(root / "allure-report", ignore_errors=True)

    cmd = [sys.executable, "-m", "pytest", "--browser", "chromium"]
    if base_url:
        cmd += ["--base-url", base_url]
    if headed:
        cmd.append("--headed")
    if marker:
        cmd += ["-m", marker]

    try:
        proc = subprocess.run(
            cmd,
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        return RunResult(-1, output, f"Timed out after {timeout}s")

    output = (proc.stdout or "") + (proc.stderr or "")
    lines = [ln for ln in output.splitlines() if ln.strip()]
    summary = lines[-1].strip("= ") if lines else "No output"
    return RunResult(proc.returncode, output, summary)


def allure_available() -> bool:
    return shutil.which("allure") is not None


def generate_report(key: str) -> Path:
    """Build the Allure HTML report from allure-results."""
    exe = shutil.which("allure")
    if exe is None:
        raise RuntimeError(
            "Allure CLI not found on PATH. Install it (needs Java) and retry."
        )
    root = framework_dir(key)
    results = root / "allure-results"
    if not results.exists() or not any(results.iterdir()):
        raise FileNotFoundError("No allure-results found. Run the suite first.")

    report = root / "allure-report"
    proc = subprocess.run(
        [exe, "generate", "allure-results", "-o", "allure-report", "--clean"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=180,
    )
    if proc.returncode != 0 or not (report / "index.html").exists():
        raise RuntimeError(
            "Allure report generation failed: "
            + ((proc.stderr or proc.stdout) or "")[-500:]
        )
    return report


def open_report(key: str) -> None:
    """Serve the report in the browser (detached; Allure picks a free port)."""
    exe = shutil.which("allure")
    if exe is None:
        raise RuntimeError("Allure CLI not found on PATH.")
    subprocess.Popen(
        [exe, "open", "allure-report"],
        cwd=framework_dir(key),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
