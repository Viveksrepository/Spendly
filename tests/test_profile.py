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
NOTICE = "Sample data: your own details and expenses will appear here soon."
SAMPLE_NAME = '<h1 class="profile-name">Nitish Sharma</h1>'


def execute(sql, params=()):
    with closing(db.get_db()) as conn, conn:
        conn.execute(sql, params)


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


# User card


def test_user_card_shows_the_sample_person(demo_page):
    assert SAMPLE_NAME in demo_page
    assert '<p class="profile-email">nitish@example.com</p>' in demo_page
    assert '<div class="profile-avatar" aria-hidden="true">NS</div>' in demo_page
    assert "Member since January 2026" in demo_page


def test_navbar_shows_the_real_user_beside_the_sample_card(client):
    register(client)
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    page = get_profile(client)

    assert f'<span class="nav-user">{VALID_FORM["name"]}</span>' in page
    assert '<a href="/logout" class="nav-cta">Sign out</a>' in page
    assert SAMPLE_NAME in page
    assert VALID_FORM["email"] not in page


def test_navbar_name_is_escaped(client):
    register(client, name="<script>alert(1)</script>")
    login(client, VALID_FORM["email"], VALID_FORM["password"])
    page = get_profile(client)
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_password_hash_is_not_exposed(client):
    user = db.get_user_by_id(get_user_id(DEMO_EMAIL))
    assert user.keys() == ["id", "name", "email"]

    login(client)
    password_hash = fetch_all("SELECT password_hash FROM users")[0]["password_hash"]
    page = get_profile(client)
    assert password_hash not in page
    assert password_hash.split("$")[0] not in page


# Sample data


def test_notice_comes_before_the_sample_data(demo_page):
    assert demo_page.index(NOTICE) < demo_page.index(SAMPLE_NAME)


def test_sections_are_in_spec_order(demo_page):
    headings = re.findall(r"([\w ]+?)\s*</h[12]>", demo_page)
    assert [heading.strip() for heading in headings] == [
        "Nitish Sharma",
        "Summary",
        "Recent expenses",
        "Spending by category",
    ]


def test_summary(demo_page):
    summary = get_section(demo_page, "Summary")
    assert get_cells(summary, "dt") == ["Total spent", "Expenses", "Top category"]
    assert get_cells(summary, "dd") == ["₹6,128.00", "8", "Shopping"]


def test_categories_are_listed_largest_first(demo_page):
    section = get_section(demo_page, "Spending by category")
    rows = zip(
        get_cells(section, "span", "category-name"),
        get_cells(section, "span", "category-amount"),
        get_cells(section, "span", "category-share"),
        re.findall(r'<progress class="category-bar" max="6128.0" value="(.*?)"', section),
        strict=True,
    )
    assert list(rows) == [
        ("Shopping", "₹1,899.00", "31%", "1899.0"),
        ("Bills", "₹1,450.00", "24%", "1450.0"),
        ("Food", "₹1,230.00", "20%", "1230.0"),
        ("Health", "₹620.00", "10%", "620.0"),
        ("Entertainment", "₹499.00", "8%", "499.0"),
        ("Other", "₹250.00", "4%", "250.0"),
        ("Transport", "₹180.00", "3%", "180.0"),
    ]


def test_recent_expenses_are_listed_newest_first(demo_page):
    section = get_section(demo_page, "Recent expenses")
    assert re.findall(r'<th scope="col".*?>(.*?)</th>', section) == [
        "Date",
        "Description",
        "Category",
        "Amount",
    ]
    assert get_cells(section, "span", "category-badge") == [
        "Food",
        "Other",
        "Shopping",
        "Entertainment",
        "Health",
    ]
    cells = [
        re.sub(r"<.*?>", "", cell).replace("\u00a0", " ")
        for cell in re.findall(r"<td.*?>(.*?)</td>", section)
    ]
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
