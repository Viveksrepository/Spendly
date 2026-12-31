import re

import pytest

from database import db
from tests.test_date_filter import (
    FilterParser,
    freeze_today,
    get_breakdown,
    get_figures,
    get_filtered,
    snapshot_db,
    text_of,
)
from tests.test_login_logout import DEMO_EMAIL, get_user_id, login
from tests.test_profile import (
    EMPTY_MESSAGE,
    ESCAPED_SCRIPT,
    PROJECT_ROOT,
    SCRIPT,
    get_profile,
    get_section,
    get_transaction_rows,
    new_user_id,  # noqa: F401
)
from tests.test_registration import fetch_all

ADD_URL = "/expenses/add"
ADDED_URL = "/profile?added=1"
ADDED_MESSAGE = "Expense added."
AMOUNT_MESSAGE = (
    "Please enter an amount from ₹0.01 to ₹9,999,999.99, "
    "with at most two decimal places."
)
CATEGORY_MESSAGE = "Please choose a category."
DATE_MESSAGE = "Please enter a valid date."
DESCRIPTION_MESSAGE = "Description must be at most 100 characters."
CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
VALID_EXPENSE = {
    "amount": "250.50",
    "category": "Food",
    "date": "2026-06-15",
    "description": "Lunch",
}


class PageParser(FilterParser):
    """Also keep every element with content, including selects and options."""

    def __init__(self, page):
        # The base class parses the page as it is created.
        self.elements = []
        super().__init__(page)

    def handle_starttag(self, tag, attrs):
        super().handle_starttag(tag, attrs)
        if tag not in self.VOID_TAGS:
            self.elements.append(self.stack[-1])


def find_tags(page, tag):
    return [element for element in PageParser(page).elements if element["tag"] == tag]


def get_messages(page, css_class):
    """Return the role and text of each element with the given class."""
    return [
        (element["attrs"].get("role"), text_of(element))
        for element in PageParser(page).elements
        if css_class in (element["attrs"].get("class") or "").split()
    ]


def get_form_values(page):
    """Return what the form would show in each field."""
    inputs = PageParser(page).inputs
    values = {
        name: inputs[name]["attrs"].get("value") or ""
        for name in ("amount", "date", "description")
    }
    selected = [
        option["attrs"]["value"]
        for option in find_tags(page, "option")
        if "selected" in option["attrs"]
    ]
    assert len(selected) <= 1, "Only one category may be selected"
    # With nothing marked, the browser selects the first option, which is empty.
    values["category"] = selected[0] if selected else ""
    return values


def submit_expense(client, **changes):
    return client.post(ADD_URL, data=VALID_EXPENSE | changes)


def get_expenses(user_id):
    return fetch_all(
        "SELECT amount, category, date, description FROM expenses "
        "WHERE user_id = ? ORDER BY id",
        (user_id,),
    )


def assert_added(response):
    assert response.status_code == 302, "Expected a redirect after saving"
    assert response.location == ADDED_URL


def assert_rejected(client, form, message):
    """Post the form, check that only this error is shown and nothing changed."""
    before = snapshot_db()
    response = client.post(ADD_URL, data=form)

    assert response.status_code == 400
    assert get_messages(response.text, "auth-error") == [("alert", message)]
    assert snapshot_db() == before, "A rejected request must not change the database"
    return response.text


# Access


def test_signed_out_get_redirects_to_login(client):
    response = client.get(ADD_URL)
    assert response.status_code == 302
    assert response.location == "/login"


@pytest.mark.parametrize("form", [VALID_EXPENSE, {}])
def test_signed_out_post_redirects_to_login_and_saves_nothing(client, form):
    before = snapshot_db()
    response = client.post(ADD_URL, data=form)

    assert response.status_code == 302
    assert response.location == "/login"
    assert snapshot_db() == before


@pytest.mark.parametrize(
    ("method", "request_args"),
    [
        ("HEAD", {"data": VALID_EXPENSE}),
        ("GET", {"data": VALID_EXPENSE}),
        ("GET", {"query_string": VALID_EXPENSE}),
    ],
)
def test_only_post_saves(client, new_user_id, method, request_args):
    before = snapshot_db()
    response = client.open(ADD_URL, method=method, **request_args)

    assert response.status_code == 200
    assert snapshot_db() == before


# The link and the empty form


def test_profile_user_card_links_to_the_form(client):
    login(client)
    page = get_profile(client)
    links = [
        link for link in PageParser(page).links if text_of(link) == "Add expense"
    ]

    assert len(links) == 1
    assert links[0]["attrs"]["href"] == ADD_URL
    assert "btn-" in links[0]["attrs"].get("class", ""), "Expected a button style"
    position = page.index(f'href="{ADD_URL}"')
    assert page.index(DEMO_EMAIL) < position < page.index("All time")
    assert client.get(links[0]["attrs"]["href"]).status_code == 200


def test_form_opens_empty_with_todays_date(client, new_user_id, monkeypatch):
    freeze_today(monkeypatch, "2027-01-15")
    response = client.get(ADD_URL)

    assert response.status_code == 200
    assert [text_of(h1) for h1 in find_tags(response.text, "h1")] == ["Add expense"]
    assert get_form_values(response.text) == {
        "amount": "",
        "category": "",
        "date": "2027-01-15",
        "description": "",
    }
    assert get_messages(response.text, "auth-error") == []


def test_category_list_is_in_spec_order(client, new_user_id):
    options = find_tags(client.get(ADD_URL).text, "option")

    assert [text_of(option) for option in options] == ["Choose a category", *CATEGORIES]
    assert [option["attrs"].get("value") for option in options] == ["", *CATEGORIES]


def test_form_posts_to_itself_and_links_back_to_the_profile(client, new_user_id):
    parser = PageParser(client.get(ADD_URL).text)
    forms = [form for form in parser.forms if "amount" in form["inputs"]]

    assert len(forms) == 1
    assert forms[0]["attrs"]["method"].lower() == "post"
    assert forms[0]["attrs"]["action"] == ADD_URL
    # main.js looks for this to stop a double-click from saving twice.
    assert "data-submit-once" in forms[0]["attrs"]
    assert [text_of(button) for button in parser.buttons] == ["Add expense"]
    assert any(
        link["attrs"].get("href") == "/profile"
        and link["attrs"].get("class") != "nav-profile"
        for link in parser.links
    ), "Expected a link back to the profile page, apart from the navbar"


def test_form_fields_are_labelled_and_checked_by_the_browser(client, new_user_id):
    parser = PageParser(client.get(ADD_URL).text)
    selects = [element for element in parser.elements if element["tag"] == "select"]
    assert len(selects) == 1
    controls = {name: parser.inputs[name]["attrs"] for name in
                ("amount", "date", "description")}
    controls["category"] = selects[0]["attrs"]
    labels = {label["attrs"].get("for"): text_of(label) for label in parser.labels}

    for name, attrs in controls.items():
        assert attrs.get("name") == name
        assert labels.get(attrs.get("id")), f"Expected a visible label for {name}"
    assert labels[controls["amount"]["id"]] == "Amount (₹)"
    for name in ("amount", "category", "date"):
        assert "required" in controls[name], f"Expected {name} to be required"
    assert "required" not in controls["description"]
    assert controls["amount"]["min"] == "0.01"
    assert controls["amount"]["max"] == "9999999.99"
    assert controls["amount"]["step"] == "0.01"
    assert controls["date"]["type"] == "date"
    assert controls["description"]["maxlength"] == "100"


# Saving


def test_adding_an_expense_dated_today_shows_it_on_the_profile(
    client, new_user_id, monkeypatch
):
    freeze_today(monkeypatch, "2027-01-15")
    today = get_form_values(client.get(ADD_URL).text)["date"]

    response = submit_expense(client, date=today)

    assert_added(response)
    page = client.get(response.location).text
    assert get_messages(page, "auth-success") == [("status", ADDED_MESSAGE)]
    assert get_transaction_rows(page) == [
        ["15 Jan 2027", "Lunch", "Food", "₹250.50"]
    ]
    assert ADDED_MESSAGE not in get_profile(client)


def test_expense_is_stored_as_submitted(client, new_user_id):
    assert_added(submit_expense(client))

    assert get_expenses(new_user_id) == [
        {
            "amount": 250.5,
            "category": "Food",
            "date": "2026-06-15",
            "description": "Lunch",
        }
    ]


def test_totals_and_breakdown_include_the_new_expense(client):
    login(client)

    assert_added(submit_expense(client, amount="5000", category="Transport"))

    page = get_profile(client)
    assert get_figures(page) == ["₹11,128.00", "9", "Transport"]
    assert get_breakdown(page)[0][:2] == ("Transport", "₹5,180.00")


def test_first_expense_replaces_the_empty_messages(client, new_user_id):
    assert EMPTY_MESSAGE in get_profile(client)

    assert_added(submit_expense(client))

    page = get_profile(client)
    assert EMPTY_MESSAGE not in get_section(page, "Recent expenses")
    assert EMPTY_MESSAGE not in get_section(page, "Spending by category")
    assert get_figures(page) == ["₹250.50", "1", "Food"]
    assert get_breakdown(page) == [("Food", "₹250.50", "100%")]


def test_refreshing_the_profile_does_not_add_the_expense_again(client, new_user_id):
    location = submit_expense(client).location
    client.get(location)
    before = snapshot_db()

    page = client.get(location).text

    assert snapshot_db() == before
    assert len(get_expenses(new_user_id)) == 1
    assert len(get_transaction_rows(page)) == 1


@pytest.mark.parametrize("description", [None, "", "   "])
def test_blank_description_is_saved_as_null(client, new_user_id, description):
    form = VALID_EXPENSE | {"description": description}
    if description is None:
        del form["description"]

    assert_added(client.post(ADD_URL, data=form))

    assert get_expenses(new_user_id)[0]["description"] is None
    assert get_transaction_rows(get_profile(client))[0][1] == "—"


@pytest.mark.parametrize(
    ("text", "saved"),
    [
        ("0.01", 0.01),
        ("9999999.99", 9999999.99),
        ("1.10", 1.1),
        ("1e3", 1000),
    ],
)
def test_allowed_amount_is_saved(client, new_user_id, text, saved):
    assert_added(submit_expense(client, amount=text))
    assert [row["amount"] for row in get_expenses(new_user_id)] == [saved]


@pytest.mark.parametrize("category", CATEGORIES)
def test_each_listed_category_is_accepted(client, new_user_id, category):
    assert_added(submit_expense(client, category=category))
    assert get_expenses(new_user_id)[0]["category"] == category


def test_compact_date_is_never_saved_unchanged(client, new_user_id):
    # Whether date.fromisoformat() accepts this depends on the Python version.
    response = submit_expense(client, date="20260615")
    saved = [row["date"] for row in get_expenses(new_user_id)]
    assert (response.status_code, saved) in [(302, ["2026-06-15"]), (400, [])]


@pytest.mark.parametrize("day", ["2001-03-04", "2099-12-31"])
def test_past_and_future_dates_appear_under_the_date_filter(client, new_user_id, day):
    assert_added(submit_expense(client, date=day))

    assert get_expenses(new_user_id)[0]["date"] == day
    assert get_figures(get_filtered(client, day, day)) == ["₹250.50", "1", "Food"]


def test_description_of_100_characters_is_accepted(client, new_user_id):
    assert_added(submit_expense(client, description="a" * 100))
    assert get_expenses(new_user_id)[0]["description"] == "a" * 100


def test_whitespace_around_every_field_is_trimmed(client, new_user_id):
    padded = {name: f" \t{value}\r\n " for name, value in VALID_EXPENSE.items()}
    # Only within the limit once trimmed.
    padded["description"] = f"  {'a' * 100}  "

    assert_added(client.post(ADD_URL, data=padded))

    assert get_expenses(new_user_id) == [
        {
            "amount": 250.5,
            "category": "Food",
            "date": "2026-06-15",
            "description": "a" * 100,
        }
    ]


def test_sql_in_a_description_is_saved_as_text(client, new_user_id):
    text = "'); DELETE FROM expenses; --"
    assert_added(submit_expense(client, description=text))

    assert get_expenses(new_user_id)[0]["description"] == text
    assert len(get_expenses(get_user_id(DEMO_EMAIL))) == 8


def test_expense_belongs_to_the_signed_in_user(client, new_user_id):
    demo_id = get_user_id(DEMO_EMAIL)
    demo_before = get_expenses(demo_id)

    response = client.post(
        f"{ADD_URL}?user_id={demo_id}",
        data=VALID_EXPENSE | {"user_id": demo_id, "description": "Auto ride"},
    )

    assert_added(response)
    assert [row["description"] for row in get_expenses(new_user_id)] == ["Auto ride"]
    assert get_expenses(demo_id) == demo_before
    client.get("/logout")
    login(client)
    assert "Auto ride" not in get_profile(client)


# Rejected input


@pytest.mark.parametrize(
    "amount",
    [
        "",
        "   ",
        "0",
        "-5",
        "10000000",
        "1.234",
        # Neither may be rounded into the allowed range.
        "0.009",
        "9999999.999",
        "abc",
        "nan",
        "sNaN",
        "inf",
        "-inf",
        "1e999999",
        "1e-999999",
    ],
)
def test_bad_amount_is_rejected(client, new_user_id, amount):
    assert_rejected(client, VALID_EXPENSE | {"amount": amount}, AMOUNT_MESSAGE)


@pytest.mark.parametrize("category", ["", "Rent", "food"])
def test_bad_category_is_rejected(client, new_user_id, category):
    page = assert_rejected(
        client, VALID_EXPENSE | {"category": category}, CATEGORY_MESSAGE
    )
    assert get_form_values(page) == VALID_EXPENSE | {"category": ""}


@pytest.mark.parametrize("day", ["", "abc", "2026-02-30"])
def test_bad_date_is_rejected(client, new_user_id, day):
    assert_rejected(client, VALID_EXPENSE | {"date": day}, DATE_MESSAGE)


def test_post_without_fields_shows_the_amount_error(client, new_user_id):
    assert_rejected(client, {}, AMOUNT_MESSAGE)


@pytest.mark.parametrize(
    ("valid_fields", "message"),
    [
        ([], AMOUNT_MESSAGE),
        (["amount"], CATEGORY_MESSAGE),
        (["amount", "category"], DATE_MESSAGE),
    ],
)
def test_only_the_first_error_is_shown(client, new_user_id, valid_fields, message):
    form = {
        "amount": "abc",
        "category": "Rent",
        "date": "abc",
        "description": "a" * 101,
    }
    form |= {name: VALID_EXPENSE[name] for name in valid_fields}

    assert_rejected(client, form, message)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"amount": "1.234"}, AMOUNT_MESSAGE),
        ({"date": "2026-02-30"}, DATE_MESSAGE),
        ({"description": "a" * 101}, DESCRIPTION_MESSAGE),
    ],
)
def test_error_keeps_every_submitted_value(client, new_user_id, changes, message):
    form = VALID_EXPENSE | {"category": "Health"} | changes
    page = assert_rejected(client, form, message)
    assert get_form_values(page) == form


# Escaping


def test_script_in_a_description_is_shown_as_text_on_the_profile(client, new_user_id):
    assert_added(submit_expense(client, description=SCRIPT))

    page = get_profile(client)
    assert SCRIPT not in page
    assert get_transaction_rows(page)[0][1] == ESCAPED_SCRIPT


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"amount": "abc", "description": SCRIPT}, AMOUNT_MESSAGE),
        ({"amount": "abc", "description": f'">{SCRIPT}'}, AMOUNT_MESSAGE),
        ({"amount": f'">{SCRIPT}'}, AMOUNT_MESSAGE),
        ({"date": f'">{SCRIPT}'}, DATE_MESSAGE),
    ],
)
def test_script_is_escaped_in_the_form_after_an_error(
    client, new_user_id, changes, message
):
    form = VALID_EXPENSE | changes
    page = assert_rejected(client, form, message)

    assert SCRIPT not in page
    assert get_form_values(page) == form


# Database helper, other routes and the template


def test_create_expense_returns_the_new_id(app):
    user_id = get_user_id(DEMO_EMAIL)

    first = db.create_expense(user_id, 12.5, "Food", "2026-06-15")
    second = db.create_expense(user_id, 20, "Bills", "2026-06-16", "Water")

    sql = "SELECT user_id, amount, category, date, description FROM expenses WHERE id = ?"
    assert first != second
    assert fetch_all(sql, (first,)) == [
        {
            "user_id": user_id,
            "amount": 12.5,
            "category": "Food",
            "date": "2026-06-15",
            "description": None,
        }
    ]
    assert fetch_all(sql, (second,))[0]["description"] == "Water"


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("/expenses/1/edit", "Edit expense — coming in Step 8"),
        ("/expenses/1/delete", "Delete expense — coming in Step 9"),
    ],
)
def test_later_steps_are_still_placeholders(client, path, text):
    login(client)
    response = client.get(path)
    assert response.status_code == 200
    assert response.text == text


def test_template_follows_the_project_rules():
    template = (PROJECT_ROOT / "templates/add_expense.html").read_text(encoding="utf-8")

    assert '{% extends "base.html" %}' in template
    for text in ("<style", "style=", "<script", "|safe", "$"):
        assert text not in template, f"{text} is not allowed in the template"
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", template)
    assert "₹" in template
