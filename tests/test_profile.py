import re
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import pytest

from app import (
    build_category_breakdown,
    build_summary,
    build_transaction_history,
    build_user_card,
)
from database import db
from tests.test_login_logout import DEMO_EMAIL, get_session, get_user_id, login
from tests.test_registration import VALID_FORM, fetch_all, register

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILE_CSS = "/static/css/profile.css"
EMPTY_MESSAGE = '<p class="profile-card profile-empty">No expenses yet.</p>'
SCRIPT = "<script>alert(1)</script>"
ESCAPED_SCRIPT = "&lt;script&gt;alert(1)&lt;/script&gt;"


def execute(sql, params=()):
    with closing(db.get_db()) as conn, conn:
        conn.execute(sql, params)


def add_expense(
    user_id, amount=100, category="Food", day="2026-06-15", description="Lunch"
):
    execute(
        "INSERT INTO expenses (user_id, amount, category, date, description) "
        "VALUES (?, ?, ?, ?, ?)",
        (user_id, amount, category, day, description),
    )


def get_profile(client):
    response = client.get("/profile")
    assert response.status_code == 200
    return response.text


def get_section(page, heading):
    """Return the page from the given section heading to the end of that section."""
    return re.split(rf">\s*{heading}\s*</h2>", page)[1].split("</section>")[0]


def get_cells(html, tag, css_class=""):
    attribute = f' class="{css_class}"' if css_class else ""
    return re.findall(f"<{tag}{attribute}>(.*?)</{tag}>", html)


def get_transaction_rows(page):
    """Return each row of the recent expenses table as text, without the Edit link."""
    section = get_section(page, "Recent expenses")
    cells = [
        re.sub(r"<.*?>", "", cell).replace("\u00a0", " ")
        for cell in re.findall(r"<td.*?>(.*?)</td>", section)
    ]
    return [cells[i : i + 4] for i in range(0, len(cells), 5)]


@pytest.fixture
def demo_page(client):
    login(client)
    return get_profile(client)


@pytest.fixture
def new_user_id(client):
    """Register and sign in a user with no expenses, and return their id."""
    register(client)
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    return get_user_id(VALID_FORM["email"])


# Access


def test_signed_out_visitor_is_redirected_to_login(client):
    response = client.get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"


def test_deleted_user_is_redirected_to_login(client):
    register(client)
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    execute("DELETE FROM users WHERE email = ?", (VALID_FORM["email"],))

    response = client.get("/profile")
    assert response.status_code == 302
    assert response.location == "/login"
    assert get_session(client) == {}


# User card


def test_user_card_shows_the_signed_in_user(demo_page):
    created_at = fetch_all("SELECT created_at FROM users")[0]["created_at"]
    month = datetime.fromisoformat(created_at).strftime("%B %Y")

    assert '<h1 class="profile-name">Demo User</h1>' in demo_page
    assert f'<p class="profile-email">{DEMO_EMAIL}</p>' in demo_page
    assert '<div class="profile-avatar" aria-hidden="true">DU</div>' in demo_page
    assert f'<p class="profile-since">Member since {month}</p>' in demo_page


@pytest.mark.parametrize(
    ("name", "initials"),
    [
        ("Asha", "A"),
        ("asha rao", "AR"),
        ("Asha Devi Rao", "AR"),
        ("  Asha   Rao ", "AR"),
    ],
)
def test_initials(name, initials):
    user = {"name": name, "email": "a@example.com", "created_at": "2026-01-31 23:59:59"}
    card = build_user_card(user)
    assert card["initials"] == initials
    assert card["member_since"] == "January 2026"


def test_sample_person_is_gone(demo_page):
    for text in ("Sample data", "Nitish", "nitish@example.com"):
        assert text not in demo_page


def test_password_hash_is_not_exposed(client):
    user = db.get_user_by_id(get_user_id(DEMO_EMAIL))
    assert user.keys() == ["id", "name", "email", "created_at"]

    login(client)
    password_hash = fetch_all("SELECT password_hash FROM users")[0]["password_hash"]
    page = get_profile(client)
    assert password_hash not in page
    assert password_hash.split("$")[0] not in page


# Transaction history


def test_transactions_list_every_demo_expense_newest_first(demo_page):
    section = get_section(demo_page, "Recent expenses")
    assert re.findall(r'<th scope="col".*?>(.*?)</th>', section) == [
        "Date",
        "Description",
        "Category",
        "Amount",
        "",
    ]
    # The seeded expenses are all in the month the database was created.
    first_day = fetch_all("SELECT MIN(date) AS date FROM expenses")[0]["date"]
    month = date.fromisoformat(first_day).strftime("%b %Y")
    assert get_transaction_rows(demo_page) == [
        [f"27 {month}", "Dinner with friends", "Food", "₹780.00"],
        [f"23 {month}", "Gift wrapping", "Other", "₹250.00"],
        [f"19 {month}", "Running shoes", "Shopping", "₹1,899.00"],
        [f"15 {month}", "Movie tickets", "Entertainment", "₹499.00"],
        [f"11 {month}", "Pharmacy", "Health", "₹620.00"],
        [f"08 {month}", "Electricity bill", "Bills", "₹1,450.00"],
        [f"05 {month}", "Metro card recharge", "Transport", "₹180.00"],
        [f"02 {month}", "Groceries", "Food", "₹450.00"],
    ]


def test_transactions_show_only_the_newest_ten(new_user_id):
    for day in range(1, 12):
        add_expense(new_user_id, day=f"2026-06-{day:02}")

    days = [expense["date"] for expense in build_transaction_history(new_user_id)]
    assert days == [date(2026, 6, day) for day in range(11, 1, -1)]
    assert len(db.get_recent_expenses(new_user_id, limit=3)) == 3


def test_transactions_on_the_same_date_show_the_last_added_first(new_user_id):
    for description in ("first", "second", "third"):
        add_expense(new_user_id, description=description)
    add_expense(new_user_id, day="2026-06-14", description="older")

    history = build_transaction_history(new_user_id)
    assert [expense["description"] for expense in history] == [
        "third",
        "second",
        "first",
        "older",
    ]


@pytest.mark.parametrize("description", [None, "", "   "])
def test_transactions_without_a_description_show_a_dash(
    client, new_user_id, description
):
    add_expense(new_user_id, description=description)
    assert get_transaction_rows(get_profile(client)) == [
        ["15 Jun 2026", "—", "Food", "₹100.00"]
    ]


def test_transactions_belong_to_the_given_user(new_user_id):
    assert build_transaction_history(new_user_id) == []
    add_expense(new_user_id, description="Mine")
    history = build_transaction_history(new_user_id)
    assert [expense["description"] for expense in history] == ["Mine"]


# Summary


def test_summary_of_the_demo_user(demo_page):
    summary = get_section(demo_page, "Summary")
    assert get_cells(summary, "dt") == ["Total spent", "Expenses", "Top category"]
    assert get_cells(summary, "dd")[:2] == ["₹6,128.00", "8"]


def test_summary_is_zero_without_expenses(new_user_id):
    assert build_summary(new_user_id) == {"total": 0, "expense_count": 0}


def test_summary_counts_every_expense_of_the_given_user(new_user_id):
    for _ in range(12):
        add_expense(new_user_id, amount=0.1)
    assert build_summary(new_user_id) == {"total": 1.2, "expense_count": 12}


# Category breakdown


def test_categories_of_the_demo_user_are_listed_largest_first(demo_page):
    section = get_section(demo_page, "Spending by category")
    rows = zip(
        get_cells(section, "span", "category-name"),
        get_cells(section, "span", "category-amount"),
        get_cells(section, "span", "category-share"),
        re.findall(r'<progress class="category-bar" max="100" value="(.*?)"', section),
        strict=True,
    )
    assert list(rows) == [
        ("Shopping", "₹1,899.00", "31%", "31"),
        ("Bills", "₹1,450.00", "24%", "24"),
        ("Food", "₹1,230.00", "20%", "20"),
        ("Health", "₹620.00", "10%", "10"),
        ("Entertainment", "₹499.00", "8%", "8"),
        ("Other", "₹250.00", "4%", "4"),
        ("Transport", "₹180.00", "3%", "3"),
    ]


def test_categories_with_equal_amounts_are_alphabetical(new_user_id):
    # In floating point, 0.1 + 0.2 is slightly more than 0.3.
    add_expense(new_user_id, amount=0.1, category="Food")
    add_expense(new_user_id, amount=0.2, category="Food")
    add_expense(new_user_id, amount=0.3, category="Bills")

    breakdown = build_category_breakdown(new_user_id)
    assert [category["name"] for category in breakdown] == ["Bills", "Food"]


@pytest.mark.parametrize(
    ("amounts", "percents"),
    [
        ([500], [100]),
        ([100, 100, 100], [34, 33, 33]),
        ([100] * 6, [15, 17, 17, 17, 17, 17]),
        ([9990, 4, 3, 3], [100, 0, 0, 0]),
    ],
)
def test_categories_have_percentages_that_total_100(new_user_id, amounts, percents):
    for category, amount in zip("ABCDEF", amounts):
        add_expense(new_user_id, amount=amount, category=category)

    breakdown = build_category_breakdown(new_user_id)
    assert [category["percent"] for category in breakdown] == percents
    assert sum(percents) == 100


def test_categories_with_a_zero_total_are_zero_percent(client, new_user_id):
    add_expense(new_user_id, amount=0, category="Food")
    add_expense(new_user_id, amount=0, category="Bills")

    section = get_section(get_profile(client), "Spending by category")
    assert get_cells(section, "span", "category-name") == ["Bills", "Food"]
    assert get_cells(section, "span", "category-share") == ["0%", "0%"]


def test_categories_belong_to_the_given_user(new_user_id):
    assert build_category_breakdown(new_user_id) == []
    add_expense(new_user_id, amount=250, category="Health")
    assert build_category_breakdown(new_user_id) == [
        {"name": "Health", "amount": 250, "percent": 100}
    ]


# Whole page


def test_sections_are_in_spec_order(demo_page):
    headings = re.findall(r"([\w ]+?)\s*</h[12]>", demo_page)
    assert [heading.strip() for heading in headings] == [
        "Demo User",
        "Summary",
        "Recent expenses",
        "Spending by category",
    ]


def test_top_category_of_the_demo_user(demo_page):
    assert get_cells(get_section(demo_page, "Summary"), "dd")[2] == "Shopping"


def test_new_user_sees_an_empty_page(client, new_user_id):
    page = get_profile(client)
    assert get_cells(get_section(page, "Summary"), "dd") == ["₹0.00", "0", "—"]
    assert EMPTY_MESSAGE in get_section(page, "Recent expenses")
    assert EMPTY_MESSAGE in get_section(page, "Spending by category")


def test_users_see_only_their_own_data(client, new_user_id):
    add_expense(new_user_id, amount=75, category="Transport", description="Auto ride")

    demo_id = get_user_id(DEMO_EMAIL)
    page = client.get(f"/profile?user_id={demo_id}&id={demo_id}").text
    assert f'<span class="nav-user">{VALID_FORM["name"]}</span>' in page
    assert f'<h1 class="profile-name">{VALID_FORM["name"]}</h1>' in page
    assert VALID_FORM["email"] in page
    assert get_cells(get_section(page, "Summary"), "dd") == ["₹75.00", "1", "Transport"]
    assert get_transaction_rows(page) == [
        ["15 Jun 2026", "Auto ride", "Transport", "₹75.00"]
    ]
    assert "Demo User" not in page

    client.get("/logout")
    login(client)
    page = get_profile(client)
    assert get_cells(get_section(page, "Summary"), "dd") == [
        "₹6,128.00",
        "8",
        "Shopping",
    ]
    assert "Auto ride" not in page


def test_new_expense_appears_after_a_refresh(client, demo_page):
    add_expense(get_user_id(DEMO_EMAIL), 5000, "Bills", "2099-01-01", "Rent")

    page = get_profile(client)
    assert get_cells(get_section(page, "Summary"), "dd") == ["₹11,128.00", "9", "Bills"]
    assert get_transaction_rows(page)[0] == [
        "01 Jan 2099",
        "Rent",
        "Bills",
        "₹5,000.00",
    ]


def test_page_shows_ten_expenses_but_totals_count_all(client, new_user_id):
    for day in range(1, 13):
        add_expense(new_user_id, day=f"2026-06-{day:02}")

    page = get_profile(client)
    assert get_cells(get_section(page, "Summary"), "dd") == ["₹1,200.00", "12", "Food"]
    assert [row[0] for row in get_transaction_rows(page)] == [
        f"{day:02} Jun 2026" for day in range(12, 2, -1)
    ]


def test_user_text_is_escaped(client):
    register(client, name=SCRIPT)
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    add_expense(get_user_id(VALID_FORM["email"]), category=SCRIPT, description=SCRIPT)

    page = get_profile(client)
    assert SCRIPT not in page
    # Navbar, user card, top category, description, category badge, category list
    assert page.count(ESCAPED_SCRIPT) == 6


def test_no_dollar_signs(demo_page):
    assert "$" not in demo_page


# Styles


def test_profile_css_is_loaded_on_the_profile_page_only(client):
    for path in ("/login", "/register"):
        assert PROFILE_CSS not in client.get(path).text

    login(client)
    assert PROFILE_CSS in get_profile(client)
    for path in ("/", "/terms", "/privacy"):
        assert PROFILE_CSS not in client.get(path).text


def test_no_inline_styles(demo_page):
    assert "<style" not in demo_page
    assert "style=" not in demo_page


@pytest.mark.parametrize("path", ["static/css/profile.css", "templates/profile.html"])
def test_no_hex_colours(path):
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", (PROJECT_ROOT / path).read_text())


# Navbar


def test_navbar_name_links_to_the_profile_page(client):
    assert 'href="/profile"' not in client.get("/").text

    login(client)
    link = (
        '<a href="/profile" class="nav-profile">'
        '<span class="nav-user">Demo User</span></a>'
    )
    assert link in client.get("/").text
