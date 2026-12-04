Verified facts about the application under test (read from the live page on 2026-11-28).
These are real. Use them exactly; do not guess other selectors.

Application: Wingify / VWO login
- Base URL (the `base_url` fixture): https://app.wingify.com
- Login page path: /#/login   (hash route)
- Page title: "Login - Wingify"

IMPORTANT: the login page also contains hidden forgot-password and SSO forms that
reuse the same labels, names and button text. Locators such as
get_by_label("Email address"), get_by_label("Password"), get_by_role("button",
name="Sign in") and name="username" match several elements and FAIL in Playwright
strict mode. Locate by the unique CSS ids below.

COPY THIS PAGE OBJECT VERBATIM into the test file (do not write your own login
locators, and do not use get_by_label / get_by_role for these controls):

```python
class LoginPage:
    PATH = "/#/login"

    def __init__(self, page, base_url):
        self.page = page
        self.base_url = base_url.rstrip("/")

    @property
    def email_input(self):
        return self.page.locator("#login-username")

    @property
    def password_input(self):
        return self.page.locator("#login-password")

    @property
    def toggle_password_btn(self):
        return self.page.locator("#login-password ~ button[aria-label='Toggle password visibility'], button[aria-label='Toggle password visibility']").first

    @property
    def remember_me_checkbox(self):
        # The real <input> is hidden by the page's custom styling. Use it only
        # for state (is_checked) and check(force=True); never assert it is visible.
        return self.page.locator("#checkbox-remember")

    @property
    def remember_me_label(self):
        # The VISIBLE "Remember me" element. Use this for visibility assertions.
        return self.page.get_by_text("Remember me", exact=True).first

    @property
    def sign_in_btn(self):
        return self.page.locator("#js-login-btn")

    @property
    def forgot_password_btn(self):
        return self.page.get_by_role("button", name="Forgot Password?")

    @property
    def google_btn(self):
        return self.page.locator("#js-google-signin-btn")

    @property
    def sso_btn(self):
        return self.page.get_by_role("button", name="Sign in using SSO")

    @property
    def passkey_btn(self):
        return self.page.get_by_role("button", name="Sign in with Passkey")

    def open(self):
        self.page.goto(f"{self.base_url}{self.PATH}")
        self.email_input.wait_for(state="visible")

    def login(self, email, password):
        self.email_input.fill(email)
        self.password_input.fill(password)
        self.sign_in_btn.click()
```

Remember me and Sign in: visible text "Remember me" and "Sign in".
Links on the page: "Start a free trial", "Privacy policy", "Terms".

Reported by the user (observed in the app): when login fails the page shows
this message: "Your email, password, IP address or location did not match".
Assert it with a partial text match exactly like this:
expect(page.get_by_text("did not match")).to_be_visible()
(Playwright's get_by_text already matches substrings and ignores case; do NOT
pass any ignore_case argument, it does not exist.) The exact element is not
known, so do not use a CSS class for it. This message appears for a wrong
password, and the app may also show it for a valid user whose IP address or
location is not allowed.

NOT verified (do not invent): the URL or content after a successful login. For
assertions that depend on it, call pytest.skip with a reason instead of guessing.
