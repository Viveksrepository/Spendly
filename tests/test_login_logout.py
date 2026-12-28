from contextlib import closing

import pytest

from database import db
from tests.test_registration import SUCCESS_MESSAGE, VALID_FORM, fetch_all, register

DEMO_EMAIL = "demo@spendly.com"
DEMO_PASSWORD = "demo123"
BLANK_MESSAGE = "Please enter your email and password."
INCORRECT_MESSAGE = "Incorrect email or password."


def login(client, email=DEMO_EMAIL, password=DEMO_PASSWORD):
    return client.post("/login", data={"email": email, "password": password})


def get_session(client):
    """Return the client's session. flask.session may belong to another context."""
    with client.session_transaction() as session:
        return dict(session)


def get_user_id(email):
    return fetch_all("SELECT id FROM users WHERE email = ?", (email,))[0]["id"]


def assert_signed_in(client, name):
    """Check the navbar on the landing page, which has no sign-in form."""
    page = client.get("/").text
    assert f'<span class="nav-user">{name}</span>' in page
    # Phones hide navbar links, except those with the nav-cta or nav-profile class.
    assert '<a href="/logout" class="nav-cta">Sign out</a>' in page
    assert "Get started" not in page


def assert_signed_out(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "nav-user" not in response.text
    assert 'href="/logout"' not in response.text
    assert "Get started" in response.text
    assert get_session(client) == {}


# Signing in


def test_demo_user_can_sign_in(client):
    response = login(client)
    assert response.status_code == 302
    assert response.location == "/profile"
    assert_signed_in(client, "Demo User")


def test_email_is_trimmed_and_lowercased(client):
    assert login(client, email="  DEMO@Spendly.com ").status_code == 302
    assert_signed_in(client, "Demo User")


def test_new_user_can_sign_in_with_unaltered_password(client):
    register(client, password="  spaced  ")
    assert login(client, VALID_FORM["email"], "spaced").status_code == 401
    assert login(client, VALID_FORM["email"], "  spaced  ").status_code == 302
    assert_signed_in(client, VALID_FORM["name"])


# Rejected sign-ins


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (DEMO_EMAIL, "wrong-password"),
        (DEMO_EMAIL, DEMO_PASSWORD + " "),
        ("nobody@example.com", DEMO_PASSWORD),
        ("not-an-email", DEMO_PASSWORD),
    ],
)
def test_wrong_credentials_are_rejected(client, email, password):
    response = login(client, email, password)
    assert response.status_code == 401
    assert INCORRECT_MESSAGE in response.text
    assert_signed_out(client)


def test_unknown_email_looks_the_same_as_wrong_password(client):
    unknown_email = login(client, email="nobody@example.com")
    wrong_password = login(client, password="wrong-password")
    assert unknown_email.status_code == wrong_password.status_code
    assert (
        unknown_email.text.replace("nobody@example.com", DEMO_EMAIL)
        == wrong_password.text
    )


@pytest.mark.parametrize(
    "form",
    [
        {},
        {"email": DEMO_EMAIL},
        {"password": DEMO_PASSWORD},
        {"email": DEMO_EMAIL, "password": ""},
        {"email": "   ", "password": DEMO_PASSWORD},
    ],
)
def test_blank_or_missing_fields_are_rejected(client, form):
    response = client.post("/login", data=form)
    assert response.status_code == 400
    assert BLANK_MESSAGE in response.text
    assert_signed_out(client)


def test_error_keeps_email_but_not_password(client):
    response = login(client, password="wrong-password")
    assert f'value="{DEMO_EMAIL}"' in response.text
    assert "wrong-password" not in response.text


def test_blank_password_error_keeps_email(client):
    assert f'value="{DEMO_EMAIL}"' in login(client, password="").text


def test_refilled_email_is_escaped(client):
    response = login(client, email='"><script>alert(1)</script>')
    assert response.status_code == 401
    assert "<script>alert(1)</script>" not in response.text
    assert "&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in response.text


def test_registered_message_disappears_after_failed_sign_in(client):
    assert SUCCESS_MESSAGE in client.get(register(client).location).text
    assert SUCCESS_MESSAGE not in login(client, password="wrong-password").text


# Session


def test_user_stays_signed_in_across_pages(client):
    login(client)
    for path in ("/", "/terms", "/privacy"):
        assert '<span class="nav-user">Demo User</span>' in client.get(path).text


def test_session_contains_only_user_id(client):
    with client.session_transaction() as session:
        session["leftover"] = "value"
    login(client)
    assert get_session(client) == {"user_id": get_user_id(DEMO_EMAIL)}


def test_session_cookie_flags(client):
    cookie = login(client).headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie


def test_deleted_user_is_signed_out(client):
    # The demo user cannot be deleted: their expenses reference them.
    register(client)
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    assert_signed_in(client, VALID_FORM["name"])

    with closing(db.get_db()) as conn, conn:
        conn.execute("DELETE FROM users WHERE email = ?", (VALID_FORM["email"],))

    assert_signed_out(client)


# Signing out


def test_logout_signs_the_user_out(client):
    login(client)
    with client.session_transaction() as session:
        session["leftover"] = "value"
    response = client.get("/logout")
    assert response.status_code == 302
    assert response.location == "/"
    assert_signed_out(client)


def test_logout_when_signed_out_redirects(client):
    response = client.get("/logout")
    assert response.status_code == 302
    assert response.location == "/"


# Pages while signed in


@pytest.mark.parametrize("method", ["GET", "POST"])
@pytest.mark.parametrize("path", ["/login", "/register"])
def test_signed_in_user_is_redirected_from_auth_pages(client, path, method):
    login(client)
    response = client.open(path, method=method, data=VALID_FORM)
    assert response.status_code == 302
    assert response.location == "/profile"
    assert_signed_in(client, "Demo User")
    assert len(fetch_all("SELECT id FROM users")) == 1


def test_landing_page_hides_auth_links_when_signed_in(client):
    auth_content = ['href="/login"', 'href="/register"', "Ready to take control?"]

    signed_out_page = client.get("/").text
    login(client)
    signed_in_page = client.get("/").text

    for content in auth_content:
        assert content in signed_out_page
        assert content not in signed_in_page
    assert 'id="how-open"' in signed_in_page
