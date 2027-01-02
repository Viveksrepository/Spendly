import re

import pytest

from database import db
from tests.test_add_expense import (
    AMOUNT_MESSAGE,
    CATEGORIES,
    CATEGORY_MESSAGE,
    DATE_MESSAGE,
    DESCRIPTION_MESSAGE,
    VALID_EXPENSE,
    PageParser,
    find_tags,
    get_form_values,
    get_messages,
)
from tests.test_date_filter import (
    get_breakdown,
    get_descriptions,
    get_figures,
    get_filtered,
    snapshot_db,
    text_of,
)
from tests.test_login_logout import DEMO_EMAIL, get_user_id, login
from tests.test_profile import (
    PROJECT_ROOT,
    SCRIPT,
    execute,
    get_profile,
    get_transaction_rows,
    new_user_id,  # noqa: F401
)
from tests.test_registration import fetch_all

UPDATED_URL = "/profile?updated=1"
UPDATED_MESSAGE = "Expense updated."
MISSING_IDS = [999999, 2**63, 99999999999999999999]
# VALID_EXPENSE as it is stored.
VALID_ROW = {
    "amount": 250.5,
    "category": "Food",
    "date": "2026-06-15",
    "description": "Lunch",
}


@pytest.fixture
def expense_id(new_user_id):
    """An expense of the signed-in user that differs from VALID_EXPENSE throughout."""
    return db.create_expense(new_user_id, 100, "Bills", "2026-06-10", "Water")


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


def submit_edit(client, expense_id, **changes):
    return client.post(edit_url(expense_id), data=VALID_EXPENSE | changes)


def get_row(expense_id):
    return fetch_all("SELECT * FROM expenses WHERE id = ?", (expense_id,))[0]


def get_demo_expense_id(description="Running shoes"):
    return fetch_all(
        "SELECT id FROM expenses WHERE user_id = ? AND description = ?",
        (get_user_id(DEMO_EMAIL), description),
    )[0]["id"]


def get_edit_links(page):
    return [link for link in PageParser(page).links if text_of(link) == "Edit"]


def assert_updated(response):
    assert response.status_code == 302, "Expected a redirect after saving"
    assert response.location == UPDATED_URL


def assert_rejected(client, expense_id, form, message):
    """Post the form, check that only this error is shown and nothing changed."""
    before = snapshot_db()
    response = client.post(edit_url(expense_id), data=form)

    assert response.status_code == 400
    assert get_messages(response.text, "auth-error") == [("alert", message)]
    assert snapshot_db() == before, "A rejected request must not change the database"
    return response.text


def assert_not_found(client, expense_id, method, form=None):
    before = snapshot_db()
    response = client.open(edit_url(expense_id), method=method, data=form)

    assert response.status_code == 404
    assert snapshot_db() == before, "A 404 request must not change the database"
    return response.text


# Access


@pytest.mark.parametrize("target", [None, 999999, 99999999999999999999])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_signed_out_request_redirects_to_login(client, method, target):
    # None stands for an expense that exists.
    if target is None:
        target = get_demo_expense_id()
    before = snapshot_db()
    form = VALID_EXPENSE if method == "POST" else None

    response = client.open(edit_url(target), method=method, data=form)

    assert response.status_code == 302
    assert response.location == "/login"
    assert snapshot_db() == before


@pytest.mark.parametrize(
    ("method", "form"),
    [
        ("GET", None),
        ("POST", VALID_EXPENSE),
        ("POST", VALID_EXPENSE | {"amount": "abc"}),
        ("POST", {}),
        ("POST", VALID_EXPENSE | {"user_id": "owner"}),
    ],
)
def test_another_users_expense_is_not_found(client, new_user_id, method, form):
    target = get_demo_expense_id()
    if form and "user_id" in form:
        form = form | {"user_id": get_user_id(DEMO_EMAIL)}

    page = assert_not_found(client, target, method, form)

    assert "Running shoes" not in page


@pytest.mark.parametrize("target", MISSING_IDS)
@pytest.mark.parametrize(
    ("method", "form"),
    [("GET", None), ("POST", VALID_EXPENSE), ("POST", {"amount": "abc"})],
)
def test_missing_expense_is_not_found(client, new_user_id, target, method, form):
    assert_not_found(client, target, method, form)


def test_expense_that_disappears_while_saving_is_not_found(
    client, expense_id, monkeypatch
):
    monkeypatch.setattr("app.update_expense", lambda *args, **kwargs: False)

    assert_not_found(client, expense_id, "POST", VALID_EXPENSE)


@pytest.mark.parametrize(
    ("method", "request_args"),
    [
        ("HEAD", {}),
        ("HEAD", {"data": VALID_EXPENSE}),
        ("HEAD", {"query_string": VALID_EXPENSE}),
        ("GET", {"data": VALID_EXPENSE}),
        ("GET", {"query_string": VALID_EXPENSE}),
    ],
)
def test_only_post_saves(client, expense_id, method, request_args):
    before = snapshot_db()
    response = client.open(edit_url(expense_id), method=method, **request_args)

    assert response.status_code == 200
    assert snapshot_db() == before


# The links on the profile page


@pytest.mark.parametrize(
    ("query", "descriptions"),
    [
        ({}, ["Newest", "Taxi", "—", "Taxi", "Oldest"]),
        (
            {"start_date": "2026-06-10", "end_date": "2026-06-20"},
            ["Taxi", "—", "Taxi"],
        ),
    ],
)
def test_each_row_links_to_its_own_expense(client, new_user_id, query, descriptions):
    # Added out of date order, so that ids do not follow the order of the rows.
    middle = db.create_expense(new_user_id, 20, "Food", "2026-06-15")
    newest = db.create_expense(new_user_id, 50, "Other", "2026-07-01", "Newest")
    first = db.create_expense(new_user_id, 10, "Bills", "2026-06-10", "Taxi")
    oldest = db.create_expense(new_user_id, 40, "Health", "2026-05-01", "Oldest")
    last = db.create_expense(new_user_id, 30, "Transport", "2026-06-20", "Taxi")
    expected = [last, middle, first] if query else [newest, last, middle, first, oldest]

    page = client.get("/profile", query_string=query).text
    links = get_edit_links(page)

    assert get_descriptions(page) == descriptions
    assert [link["attrs"]["href"] for link in links] == [
        edit_url(expense_id) for expense_id in expected
    ]
    for link, expense_id in zip(links, expected, strict=True):
        response = client.get(link["attrs"]["href"])
        row = get_row(expense_id)
        assert response.status_code == 200
        assert get_form_values(response.text) == {
            "amount": f"{row['amount']:.2f}",
            "category": row["category"],
            "date": row["date"],
            "description": row["description"] or "",
        }


def test_edit_links_are_named_after_their_descriptions(client):
    login(client)
    db.create_expense(get_user_id(DEMO_EMAIL), 10, "Food", "2099-01-01")

    page = get_profile(client)
    elements = PageParser(page).elements
    ids = [element["attrs"]["id"] for element in elements if "id" in element["attrs"]]
    links = get_edit_links(page)
    descriptions = get_descriptions(page)

    assert len(ids) == len(set(ids)), "Element ids must be unique"
    assert len(links) == len(descriptions) == 9
    for link, description in zip(links, descriptions, strict=True):
        expense_id = int(link["attrs"]["href"].split("/")[2])
        references = link["attrs"]["aria-labelledby"].split()
        assert references == [f"edit-{expense_id}", f"description-{expense_id}"]
        assert link["attrs"]["id"] == references[0]
        assert "aria-label" not in link["attrs"]
        names = [
            text_of(element)
            for reference in references
            for element in elements
            if element["attrs"].get("id") == reference
        ]
        assert names == ["Edit", description]


def test_actions_column_has_a_named_empty_header(client):
    login(client)
    header = find_tags(get_profile(client), "th")[-1]

    assert text_of(header) == ""
    assert header["attrs"].get("aria-label") == "Actions"


# The filled-in form


def test_form_opens_with_the_saved_values(client):
    login(client)
    target = get_demo_expense_id()

    response = client.get(edit_url(target))

    assert response.status_code == 200
    assert get_form_values(response.text) == {
        "amount": "1899.00",
        "category": "Shopping",
        "date": get_row(target)["date"],
        "description": "Running shoes",
    }
    assert get_messages(response.text, "auth-error") == []


@pytest.mark.parametrize(
    ("amount", "shown"),
    [
        (250.5, "250.50"),
        (0.01, "0.01"),
        (1000, "1000.00"),
        (9999999.99, "9999999.99"),
    ],
)
def test_amount_is_shown_with_two_decimals(client, new_user_id, amount, shown):
    target = db.create_expense(new_user_id, amount, "Food", "2026-06-15")

    page = client.get(edit_url(target)).text

    assert get_form_values(page)["amount"] == shown


@pytest.mark.parametrize("description", [None, "", "   "])
def test_missing_description_opens_as_an_empty_field(client, new_user_id, description):
    target = db.create_expense(new_user_id, 10, "Food", "2026-06-15", description)

    page = client.get(edit_url(target)).text

    assert get_form_values(page)["description"] == ""


def test_form_has_the_heading_button_and_links(client, expense_id):
    page = client.get(edit_url(expense_id)).text
    parser = PageParser(page)
    forms = [form for form in parser.forms if "amount" in form["inputs"]]

    assert [text_of(h1) for h1 in find_tags(page, "h1")] == ["Edit expense"]
    assert "Edit expense" in text_of(find_tags(page, "title")[0])
    assert len(forms) == 1
    assert forms[0]["attrs"]["method"].lower() == "post"
    assert forms[0]["attrs"]["action"] == edit_url(expense_id)
    assert "data-submit-once" in forms[0]["attrs"]
    assert [text_of(button) for button in parser.buttons] == ["Save changes"]
    assert any(
        link["attrs"].get("href") == "/profile" and "Back to profile" in text_of(link)
        for link in parser.links
    ), "Expected a link back to the profile page"


def test_add_and_edit_forms_have_the_same_fields(client, expense_id):
    def describe(url):
        page = client.get(url).text
        parser = PageParser(page)
        controls = [
            parser.inputs[name]["attrs"] for name in ("amount", "date", "description")
        ]
        controls += [select["attrs"] for select in find_tags(page, "select")]
        return {
            "labels": [
                (label["attrs"].get("for"), text_of(label)) for label in parser.labels
            ],
            "options": [
                (option["attrs"].get("value"), text_of(option))
                for option in find_tags(page, "option")
            ],
            "controls": [
                {
                    name: value
                    for name, value in attrs.items()
                    if name not in ("value", "selected")
                }
                for attrs in controls
            ],
        }

    edit_form = describe(edit_url(expense_id))

    assert edit_form == describe("/expenses/add")
    assert [value for value, _ in edit_form["options"]] == ["", *CATEGORIES]


# Saving


def test_changing_every_field_updates_the_expense(client, expense_id):
    response = submit_edit(client, expense_id)

    assert_updated(response)
    assert get_row(expense_id).items() >= VALID_ROW.items()
    page = client.get(response.location).text
    assert get_messages(page, "auth-success") == [("status", UPDATED_MESSAGE)]
    assert get_transaction_rows(page) == [["15 Jun 2026", "Lunch", "Food", "₹250.50"]]
    assert UPDATED_MESSAGE not in get_profile(client)


def test_totals_and_breakdown_reflect_the_change(client, new_user_id, expense_id):
    db.create_expense(new_user_id, 300, "Food", "2026-06-15", "Dinner")
    assert get_figures(get_profile(client)) == ["₹400.00", "2", "Food"]

    assert_updated(submit_edit(client, expense_id, amount="5000", category="Transport"))

    page = get_profile(client)
    assert get_figures(page) == ["₹5,300.00", "2", "Transport"]
    assert get_breakdown(page) == [
        ("Transport", "₹5,000.00", "94%"),
        ("Food", "₹300.00", "6%"),
    ]


def test_changing_the_date_moves_the_expense(client, new_user_id):
    target = db.create_expense(new_user_id, 10, "Food", "2026-06-01", "Moved")
    db.create_expense(new_user_id, 20, "Food", "2026-06-10", "Middle")
    db.create_expense(new_user_id, 30, "Food", "2026-06-20", "Latest")
    assert get_descriptions(get_profile(client)) == ["Latest", "Middle", "Moved"]

    assert_updated(submit_edit(client, target, date="2026-07-05", description="Moved"))

    assert get_descriptions(get_profile(client)) == ["Moved", "Latest", "Middle"]
    new_range = get_filtered(client, "2026-07-05", "2026-07-05")
    assert get_descriptions(new_range) == ["Moved"]
    old_range = get_filtered(client, "2026-06-01", "2026-06-01")
    assert get_descriptions(old_range) == []


@pytest.mark.parametrize(
    ("amount", "description"),
    [(1899, "Running shoes"), (250.5, None), (1234567.89, "a" * 100)],
)
def test_saving_without_changes_leaves_the_expense_as_it_was(
    client, new_user_id, amount, description
):
    target = db.create_expense(
        new_user_id, amount, "Shopping", "2026-06-15", description
    )
    form = get_form_values(client.get(edit_url(target)).text)
    before = snapshot_db()

    response = client.post(edit_url(target), data=form)

    assert_updated(response)
    assert snapshot_db() == before


def test_only_the_four_fields_of_one_expense_change(client, new_user_id, expense_id):
    other_id = db.create_expense(new_user_id, 75, "Health", "2026-06-12", "Other one")
    demo_id = get_user_id(DEMO_EMAIL)
    execute(
        "UPDATE expenses SET created_at = ? WHERE id = ?",
        ("2000-01-01 00:00:00", expense_id),
    )
    users, expenses = snapshot_db()
    extra = {"id": other_id, "user_id": demo_id, "created_at": "1999-12-31 00:00:00"}

    response = client.post(
        f"{edit_url(expense_id)}?id={other_id}&user_id={demo_id}",
        data=VALID_EXPENSE | extra,
    )

    assert_updated(response)
    expected = [row | VALID_ROW if row["id"] == expense_id else row for row in expenses]
    assert snapshot_db() == [users, expected]


def test_refreshing_the_profile_does_not_save_again(client, expense_id):
    location = submit_edit(client, expense_id).location
    client.get(location)
    before = snapshot_db()

    page = client.get(location).text

    assert snapshot_db() == before
    assert len(get_transaction_rows(page)) == 1


@pytest.mark.parametrize("description", [None, "", "   "])
def test_clearing_the_description_saves_null(client, expense_id, description):
    form = VALID_EXPENSE | {"description": description}
    if description is None:
        del form["description"]

    assert_updated(client.post(edit_url(expense_id), data=form))

    assert get_row(expense_id)["description"] is None
    assert get_transaction_rows(get_profile(client))[0][1] == "—"


def test_whitespace_around_every_field_is_trimmed(client, expense_id):
    padded = {name: f" \t{value}\r\n " for name, value in VALID_EXPENSE.items()}

    assert_updated(client.post(edit_url(expense_id), data=padded))

    assert get_row(expense_id).items() >= VALID_ROW.items()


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
def test_bad_amount_is_rejected(client, expense_id, amount):
    form = VALID_EXPENSE | {"amount": amount}
    assert_rejected(client, expense_id, form, AMOUNT_MESSAGE)


@pytest.mark.parametrize("category", ["", "Rent", "food"])
def test_bad_category_is_rejected(client, expense_id, category):
    form = VALID_EXPENSE | {"category": category}

    page = assert_rejected(client, expense_id, form, CATEGORY_MESSAGE)

    # Neither the unknown category nor the saved one is selected.
    assert get_form_values(page) == VALID_EXPENSE | {"category": ""}


@pytest.mark.parametrize("day", ["", "abc", "2026-02-30"])
def test_bad_date_is_rejected(client, expense_id, day):
    assert_rejected(client, expense_id, VALID_EXPENSE | {"date": day}, DATE_MESSAGE)


def test_long_description_is_rejected(client, expense_id):
    form = VALID_EXPENSE | {"description": "a" * 101}
    assert_rejected(client, expense_id, form, DESCRIPTION_MESSAGE)


def test_post_without_fields_shows_the_amount_error(client, expense_id):
    page = assert_rejected(client, expense_id, {}, AMOUNT_MESSAGE)

    assert get_form_values(page) == dict.fromkeys(VALID_EXPENSE, "")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"amount": "1.234"}, AMOUNT_MESSAGE),
        ({"amount": "abc", "description": ""}, AMOUNT_MESSAGE),
        ({"date": "2026-02-30"}, DATE_MESSAGE),
        ({"description": "a" * 101}, DESCRIPTION_MESSAGE),
    ],
)
def test_error_keeps_values_and_can_be_corrected(client, expense_id, changes, message):
    form = VALID_EXPENSE | {"category": "Health"} | changes
    page = assert_rejected(client, expense_id, form, message)
    assert get_form_values(page) == form
    actions = [
        element["attrs"]["action"]
        for element in PageParser(page).forms
        if "amount" in element["inputs"]
    ]
    assert actions == [edit_url(expense_id)]
    count = len(fetch_all("SELECT id FROM expenses"))

    assert_updated(client.post(actions[0], data=VALID_EXPENSE))

    assert get_row(expense_id).items() >= VALID_ROW.items()
    assert len(fetch_all("SELECT id FROM expenses")) == count


# Escaping


@pytest.mark.parametrize("text", [SCRIPT, f'">{SCRIPT}'])
def test_script_in_a_saved_description_is_shown_as_text(client, expense_id, text):
    assert_updated(submit_edit(client, expense_id, description=text))

    page = client.get(edit_url(expense_id)).text

    assert SCRIPT not in page
    assert get_form_values(page)["description"] == text
    assert SCRIPT not in get_profile(client)


@pytest.mark.parametrize("text", [SCRIPT, f'">{SCRIPT}'])
def test_script_is_escaped_in_the_form_after_an_error(client, expense_id, text):
    form = VALID_EXPENSE | {"amount": "abc", "description": text}

    page = assert_rejected(client, expense_id, form, AMOUNT_MESSAGE)

    assert SCRIPT not in page
    assert get_form_values(page) == form


# Database helpers and the template


def test_get_expense_returns_only_the_owners_expense(app):
    owner = get_user_id(DEMO_EMAIL)
    target = db.create_expense(owner, 12.5, "Food", "2026-06-15", "Tea")

    assert dict(db.get_expense(target, owner)) == {
        "id": target,
        "amount": 12.5,
        "category": "Food",
        "date": "2026-06-15",
        "description": "Tea",
    }
    assert db.get_expense(target, owner + 1) is None
    assert db.get_expense(999999, owner) is None


def test_update_expense_changes_only_the_owners_expense(app):
    owner = get_user_id(DEMO_EMAIL)
    target = db.create_expense(owner, 12.5, "Food", "2026-06-15", "Tea")
    before = snapshot_db()

    assert db.update_expense(target, owner + 1, 20, "Bills", "2026-06-16") is False
    assert db.update_expense(999999, owner, 20, "Bills", "2026-06-16") is False
    assert snapshot_db() == before

    assert db.update_expense(target, owner, 20, "Bills", "2026-06-16") is True
    assert dict(db.get_expense(target, owner)) == {
        "id": target,
        "amount": 20,
        "category": "Bills",
        "date": "2026-06-16",
        "description": None,
    }


def test_template_follows_the_project_rules():
    path = PROJECT_ROOT / "templates/edit_expense.html"
    template = path.read_text(encoding="utf-8")

    assert '{% extends "base.html" %}' in template
    for text in ("<style", "style=", "<script", "|safe", "$"):
        assert text not in template, f"{text} is not allowed in the template"
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", template)
    assert "₹" in template
