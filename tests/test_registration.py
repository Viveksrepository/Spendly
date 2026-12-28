from contextlib import closing

import pytest
from werkzeug.security import check_password_hash

from database import db
from tests.conftest import REAL_DB_PATH

VALID_FORM = {
    "name": "Asha Rao",
    "email": "asha@example.com",
    "password": "rupee-secret",
}
SUCCESS_MESSAGE = "Account created. Please sign in."


def fetch_all(sql, params=()):
    with closing(db.get_db()) as conn:
        return [dict(row) for row in conn.execute(sql, params)]


def get_user(email):
    users = fetch_all("SELECT * FROM users WHERE email = ?", (email,))
    return users[0] if users else None


def register(client, **changes):
    return client.post("/register", data=VALID_FORM | changes)


def assert_rejected(response, status, message):
    """Check the error response, and that only the seeded demo user exists."""
    assert response.status_code == status
    assert message in response.text
    assert [user["email"] for user in fetch_all("SELECT email FROM users")] == [
        "demo@spendly.com"
    ]


# Pages


def test_get_register_shows_form_without_error(client):
    response = client.get("/register")
    assert response.status_code == 200
    assert 'action="/register"' in response.text
    assert 'minlength="8"' in response.text
    assert "auth-error" not in response.text


def test_login_page_has_no_success_message_by_default(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert SUCCESS_MESSAGE not in response.text


# Success


def test_valid_registration_redirects_to_login_with_message(client):
    response = register(client)
    assert response.status_code == 302
    assert response.location == "/login?registered=1"
    assert SUCCESS_MESSAGE in client.get(response.location).text


def test_password_is_stored_hashed(client):
    register(client)
    password_hash = get_user(VALID_FORM["email"])["password_hash"]
    assert VALID_FORM["password"] not in password_hash
    assert check_password_hash(password_hash, VALID_FORM["password"])


def test_name_is_trimmed_and_email_is_trimmed_and_lowercased(client):
    response = register(client, name="  Asha Rao ", email="  Asha@Example.COM ")
    assert response.status_code == 302
    assert get_user("asha@example.com")["name"] == "Asha Rao"


# Validation


@pytest.mark.parametrize("name", ["", "   "])
def test_blank_name_is_rejected(client, name):
    assert_rejected(register(client, name=name), 400, "Please enter your name.")


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("name", "Please enter your name."),
        ("email", "Please enter a valid email address."),
        ("password", "Password must be at least 8 characters."),
    ],
)
def test_missing_field_is_rejected(client, field, message):
    form = {key: value for key, value in VALID_FORM.items() if key != field}
    assert_rejected(client.post("/register", data=form), 400, message)


@pytest.mark.parametrize(
    "email",
    [
        "",
        "   ",
        "plain",
        "a@b",
        "@x.com",
        "a@",
        "a@@x.com",
        "a b@x.com",
        "a@x..com",
        "a@x.com junk",
    ],
)
def test_malformed_email_is_rejected(client, email):
    assert_rejected(
        register(client, email=email), 400, "Please enter a valid email address."
    )


def test_plus_and_multi_part_domain_email_is_accepted(client):
    assert register(client, email="a+b@x.co.in").status_code == 302
    assert get_user("a+b@x.co.in")


def test_seven_character_password_is_rejected(client):
    assert_rejected(
        register(client, password="1234567"),
        400,
        "Password must be at least 8 characters.",
    )


def test_eight_character_password_is_accepted(client):
    assert register(client, password="12345678").status_code == 302


def test_password_spaces_are_preserved(client):
    register(client, password="  spaced  ")
    password_hash = get_user(VALID_FORM["email"])["password_hash"]
    assert check_password_hash(password_hash, "  spaced  ")
    assert not check_password_hash(password_hash, "spaced")


@pytest.mark.parametrize("email", ["demo@spendly.com", "DEMO@Spendly.com"])
def test_duplicate_email_is_rejected(client, email):
    assert_rejected(register(client, email=email), 409, "already registered")


def test_registering_twice_keeps_the_original_account(client):
    register(client)
    original = get_user(VALID_FORM["email"])

    response = register(client, name="Someone Else", password="another-secret")

    assert response.status_code == 409
    assert get_user(VALID_FORM["email"]) == original


# Refilling the form after an error


@pytest.mark.parametrize(
    ("changes", "status"),
    [({"password": "short77"}, 400), ({"email": "demo@spendly.com"}, 409)],
)
def test_error_keeps_name_and_email_but_not_password(client, changes, status):
    form = VALID_FORM | changes
    response = client.post("/register", data=form)
    assert response.status_code == status
    assert f'value="{form["name"]}"' in response.text
    assert f'value="{form["email"]}"' in response.text
    assert form["password"] not in response.text


def test_refilled_name_is_escaped(client):
    response = register(client, name='"><script>alert(1)</script>', password="short77")
    assert response.status_code == 400
    assert "<script>alert(1)</script>" not in response.text
    assert "&#34;&gt;&lt;script&gt;alert(1)&lt;/script&gt;" in response.text


# Existing data


def test_demo_user_and_expenses_are_unchanged(client):
    expenses_sql = "SELECT * FROM expenses WHERE user_id = ? ORDER BY id"
    demo_before = get_user("demo@spendly.com")
    expenses_before = fetch_all(expenses_sql, (demo_before["id"],))
    assert len(expenses_before) == 8

    register(client)
    register(client, email="demo@spendly.com")

    assert get_user("demo@spendly.com") == demo_before
    assert fetch_all(expenses_sql, (demo_before["id"],)) == expenses_before


def test_tests_use_a_temporary_database(client, tmp_path):
    assert db.DB_PATH != REAL_DB_PATH
    assert db.DB_PATH.parent == tmp_path
