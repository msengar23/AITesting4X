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
