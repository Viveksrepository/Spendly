import re
from contextlib import closing
from pathlib import Path

import pytest

from app import SAMPLE_PROFILE
from database import db
from tests.test_login_logout import DEMO_EMAIL, get_session, get_user_id, login
from tests.test_registration import VALID_FORM, fetch_all, register

PROJECT_ROOT = Path(__file__).resolve().parent.parent
PROFILE_CSS = "/static/css/profile.css"
NOTICE = "Sample data: your own expenses will appear here soon."


def execute(sql, params=()):
    with closing(db.get_db()) as conn, conn:
        conn.execute(sql, params)


def get_profile(client):
    response = client.get("/profile")
    assert response.status_code == 200
    return response.text


def get_section(page, heading):
    """Return the page from the given section heading to the end of that section."""
    return page.split(f">{heading}</h2>")[1].split("</section>")[0]


def get_cells(html, tag, css_class=""):
    attribute = f' class="{css_class}"' if css_class else ""
    return re.findall(f"<{tag}{attribute}>(.*?)</{tag}>", html)


@pytest.fixture
def demo_page(client):
    login(client)
    return get_profile(client)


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


# Account header


def test_demo_user_details_are_shown(demo_page):
    assert '<h1 class="profile-name">Demo User</h1>' in demo_page
    assert DEMO_EMAIL in demo_page
    assert '<div class="profile-avatar" aria-hidden="true">D</div>' in demo_page


def test_new_user_sees_their_own_details(client):
    register(client, name="asha rao")
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    page = get_profile(client)

    assert '<h1 class="profile-name">asha rao</h1>' in page
    assert VALID_FORM["email"] in page
    assert '<div class="profile-avatar" aria-hidden="true">A</div>' in page
    assert "Demo User" not in page
    assert DEMO_EMAIL not in page


@pytest.mark.parametrize(
    "created_at", ["2026-03-31 23:59:59", "2026-03-31T23:59:59.123456"]
)
def test_member_since_shows_the_month_the_account_was_created(client, created_at):
    execute("UPDATE users SET created_at = ?", (created_at,))
    login(client)
    assert "Member since March 2026" in get_profile(client)


def test_member_since_is_hidden_when_the_date_is_missing(client):
    execute("UPDATE users SET created_at = NULL")
    login(client)
    assert "Member since" not in get_profile(client)


def test_name_and_email_are_escaped(client):
    email = "<b>asha</b>@example.com"
    register(client, name="<script>alert(1)</script>", email=email)
    login(client, email, VALID_FORM["password"])
    page = get_profile(client)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
    assert email not in page
    assert "&lt;b&gt;asha&lt;/b&gt;@example.com" in page


def test_password_hash_is_not_exposed(client):
    user = db.get_user_by_id(get_user_id(DEMO_EMAIL))
    assert user.keys() == ["id", "name", "email", "created_at"]

    login(client)
    password_hash = fetch_all("SELECT password_hash FROM users")[0]["password_hash"]
    page = get_profile(client)
    assert password_hash not in page
    assert password_hash.split("$")[0] not in page


# Sample figures


def test_notice_comes_before_the_figures(demo_page):
    assert demo_page.index(NOTICE) < demo_page.index("₹")


def test_summary(demo_page):
    summary = get_section(demo_page, "Summary")
    assert get_cells(summary, "dt") == ["Total spent", "Expenses", "Top category"]
    assert get_cells(summary, "dd") == ["₹6,128.00", "8", "Shopping"]


def test_categories_are_listed_largest_first(demo_page):
    section = get_section(demo_page, "Spending by category")
    assert section.count('<div class="category-track" aria-hidden="true">') == 7
    rows = zip(
        get_cells(section, "span", "category-name"),
        get_cells(section, "span", "category-amount"),
        get_cells(section, "span", "category-share"),
        re.findall(r'style="width: (\d+%)"', section),
        strict=True,
    )
    assert list(rows) == [
        ("Shopping", "₹1,899.00", "31%", "31%"),
        ("Bills", "₹1,450.00", "24%", "24%"),
        ("Food", "₹1,230.00", "20%", "20%"),
        ("Health", "₹620.00", "10%", "10%"),
        ("Entertainment", "₹499.00", "8%", "8%"),
        ("Other", "₹250.00", "4%", "4%"),
        ("Transport", "₹180.00", "3%", "3%"),
    ]


def test_recent_expenses_are_listed_newest_first(demo_page):
    section = get_section(demo_page, "Recent expenses")
    assert re.findall(r'<th scope="col".*?>(.*?)</th>', section) == [
        "Date",
        "Description",
        "Category",
        "Amount",
    ]
    cells = re.findall(r"<td.*?>(.*?)</td>", section)
    assert [cells[i : i + 4] for i in range(0, len(cells), 4)] == [
        ["27 Dec 2026", "Dinner with friends", "Food", "₹780.00"],
        ["23 Dec 2026", "Gift wrapping", "Other", "₹250.00"],
        ["19 Dec 2026", "Running shoes", "Shopping", "₹1,899.00"],
        ["15 Dec 2026", "Movie tickets", "Entertainment", "₹499.00"],
        ["11 Dec 2026", "Pharmacy", "Health", "₹620.00"],
    ]


def test_no_dollar_signs(demo_page):
    assert "$" not in demo_page


def test_sample_figures_are_consistent():
    amounts = [category["amount"] for category in SAMPLE_PROFILE["categories"]]
    dates = [expense["date"] for expense in SAMPLE_PROFILE["recent"]]
    assert sum(amounts) == SAMPLE_PROFILE["total"]
    assert amounts == sorted(amounts, reverse=True)
    assert dates == sorted(dates, reverse=True)


# Styles


def test_profile_css_is_loaded_on_the_profile_page_only(client):
    for path in ("/login", "/register"):
        assert PROFILE_CSS not in client.get(path).text

    login(client)
    assert PROFILE_CSS in get_profile(client)
    for path in ("/", "/terms", "/privacy"):
        assert PROFILE_CSS not in client.get(path).text


def test_only_bar_widths_are_styled_inline(demo_page):
    assert "<style" not in demo_page
    styles = re.findall(r'style="(.*?)"', demo_page)
    assert all(re.fullmatch(r"width: \d+%", style) for style in styles)


def test_profile_css_has_no_hex_colours():
    css = (PROJECT_ROOT / "static/css/profile.css").read_text()
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", css)


# Navbar


def test_navbar_name_links_to_the_profile_page(client):
    assert 'href="/profile"' not in client.get("/").text

    login(client)
    link = (
        '<a href="/profile" class="nav-profile">'
        '<span class="nav-user">Demo User</span></a>'
    )
    assert link in client.get("/").text
