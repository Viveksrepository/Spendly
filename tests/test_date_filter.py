from datetime import date
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest

from app import (
    build_category_breakdown,
    build_date_presets,
    build_summary,
    build_transaction_history,
    parse_date_range,
)
from database import db
from tests.test_login_logout import DEMO_EMAIL, get_user_id, login
from tests.test_profile import (
    EMPTY_MESSAGE,
    SCRIPT,
    add_expense,
    get_cells,
    get_section,
    get_transaction_rows,
    new_user_id,  # noqa: F401
)
from tests.test_registration import VALID_FORM, fetch_all

INVALID_MESSAGE = "Please enter valid dates."
ORDER_MESSAGE = "The start date must be on or before the end date."
PERIOD_MESSAGE = "No expenses in this period."
LABELS = ["All time", "This month", "Last month", "Last 3 months"]


class FilterParser(HTMLParser):
    """Collect the links, inputs, labels, buttons and forms on a page."""

    VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input",
                 "link", "meta", "source", "track", "wbr"}

    def __init__(self, page):
        super().__init__()
        self.stack = []
        self.links, self.buttons, self.labels, self.forms = [], [], [], []
        self.inputs = {}
        self.feed(page)

    def handle_starttag(self, tag, attrs):
        element = {"tag": tag, "attrs": dict(attrs), "text": "", "inputs": []}
        if tag == "a":
            self.links.append(element)
        elif tag == "button":
            self.buttons.append(element)
        elif tag == "label":
            self.labels.append(element)
        elif tag == "form":
            self.forms.append(element)
        elif tag == "input":
            element["ancestors"] = list(self.stack)
            self.inputs[element["attrs"].get("name")] = element
            for parent in self.stack:
                parent["inputs"].append(element["attrs"].get("name"))
        if tag not in self.VOID_TAGS:
            self.stack.append(element)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index]["tag"] == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        for element in self.stack:
            element["text"] += data


def text_of(element):
    return " ".join(element["text"].split())


def get_quick_options(page):
    """Return each quick option link by its label."""
    links = [link for link in FilterParser(page).links if text_of(link) in LABELS]
    assert sorted(map(text_of, links)) == sorted(LABELS)
    return {text_of(link): link["attrs"] for link in links}


def get_active(page):
    options = get_quick_options(page)
    return [label for label in LABELS if options[label].get("aria-current") == "true"]


def get_input_values(page):
    inputs = FilterParser(page).inputs
    return tuple(
        inputs[name]["attrs"].get("value") or "" for name in ("start_date", "end_date")
    )


def get_figures(page):
    """Return the total, expense count and top category."""
    return get_cells(get_section(page, "Summary"), "dd")


def get_descriptions(page):
    return [row[1] for row in get_transaction_rows(page)]


def get_breakdown(page):
    section = get_section(page, "Spending by category")
    return list(
        zip(
            get_cells(section, "span", "category-name"),
            get_cells(section, "span", "category-amount"),
            get_cells(section, "span", "category-share"),
            strict=True,
        )
    )


def get_filtered(client, start=None, end=None, status=200):
    query = {"start_date": start, "end_date": end}
    query = {name: value for name, value in query.items() if value is not None}
    response = client.get("/profile", query_string=query)
    assert response.status_code == status
    return response.text


def freeze_today(monkeypatch, day):
    class FrozenDate(date):
        @classmethod
        def today(cls):
            return cls.fromisoformat(day)

    monkeypatch.setattr("app.date", FrozenDate)


def snapshot_db():
    return [
        fetch_all("SELECT * FROM users ORDER BY id"),
        fetch_all("SELECT * FROM expenses ORDER BY id"),
    ]


@pytest.fixture
def june(new_user_id):
    """Give the new user expenses on, inside and just outside 10 to 20 June 2026."""
    add_expense(new_user_id, 1000, "Shopping", "2026-06-09", "Day before")
    add_expense(new_user_id, 300, "Food", "2026-06-10", "First day")
    add_expense(new_user_id, 200, "Bills", "2026-06-15", "Middle")
    add_expense(new_user_id, 100, "Food", "2026-06-20", "Last day")
    add_expense(new_user_id, 2000, "Transport", "2026-06-21", "Day after")
    return new_user_id


ALL_JUNE = ["Day after", "Last day", "Middle", "First day", "Day before"]


# Access


@pytest.mark.parametrize(
    "query",
    [
        "start_date=2026-01-01",
        "start_date=2026-01-01&end_date=2026-01-31",
        "start_date=abc",
        "start_date=2026-02-01&end_date=2026-01-01",
    ],
)
def test_signed_out_visitor_with_dates_is_redirected_to_login(client, query):
    response = client.get(f"/profile?{query}")
    assert response.status_code == 302
    assert response.location == "/login"


# Parsing the dates


@pytest.mark.parametrize(
    ("start", "end", "expected"),
    [
        ("", "", (None, None, None)),
        ("2026-06-10", "2026-06-20", ("2026-06-10", "2026-06-20", None)),
        ("2026-06-10", "", ("2026-06-10", None, None)),
        ("", "2026-06-20", (None, "2026-06-20", None)),
        ("2026-06-15", "2026-06-15", ("2026-06-15", "2026-06-15", None)),
        ("2028-02-29", "", ("2028-02-29", None, None)),
        ("2026-12-31", "2027-01-01", ("2026-12-31", "2027-01-01", None)),
    ],
)
def test_parse_accepts_valid_and_blank_dates(start, end, expected):
    assert parse_date_range(start, end) == expected


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("abc", ""),
        ("", "2026-02-30"),
        ("2027-02-29", ""),
        ("2026-13-01", ""),
        ("", "2026-00-10"),
        ("15/06/2026", ""),
        ("2026-06-10", "abc"),
        ("abc", "2026-06-20"),
        ("abc", "xyz"),
        # Also out of order as text, but the invalid date is reported first.
        ("2026-12-31", "2026-02-30"),
    ],
)
def test_parse_rejects_invalid_dates(start, end):
    assert parse_date_range(start, end) == (None, None, INVALID_MESSAGE)


@pytest.mark.parametrize(
    ("start", "end"),
    [("2026-06-16", "2026-06-15"), ("2027-01-01", "2026-12-31")],
)
def test_parse_rejects_a_start_after_the_end(start, end):
    assert parse_date_range(start, end) == (None, None, ORDER_MESSAGE)


def test_parse_never_returns_compact_dates_unchanged():
    # Whether date.fromisoformat() accepts this depends on the Python version.
    assert parse_date_range("20261201", "") in [
        ("2026-12-01", None, None),
        (None, None, INVALID_MESSAGE),
    ]


# Quick option ranges


@pytest.mark.parametrize(
    ("today", "this_month", "last_month", "three_months_start"),
    [
        ("2027-01-15", ("2027-01-01", "2027-01-31"),
         ("2026-12-01", "2026-12-31"), "2026-11-01"),
        ("2027-02-01", ("2027-02-01", "2027-02-28"),
         ("2027-01-01", "2027-01-31"), "2026-12-01"),
        ("2028-03-31", ("2028-03-01", "2028-03-31"),
         ("2028-02-01", "2028-02-29"), "2028-01-01"),
        ("2027-03-31", ("2027-03-01", "2027-03-31"),
         ("2027-02-01", "2027-02-28"), "2027-01-01"),
        ("2028-02-29", ("2028-02-01", "2028-02-29"),
         ("2028-01-01", "2028-01-31"), "2027-12-01"),
        ("2026-12-31", ("2026-12-01", "2026-12-31"),
         ("2026-11-01", "2026-11-30"), "2026-10-01"),
        ("2026-05-31", ("2026-05-01", "2026-05-31"),
         ("2026-04-01", "2026-04-30"), "2026-03-01"),
    ],
)
def test_preset_ranges(today, this_month, last_month, three_months_start):
    presets = build_date_presets(date.fromisoformat(today), None, None)

    assert [preset["label"] for preset in presets] == LABELS
    assert {p["label"]: (p["start_date"], p["end_date"]) for p in presets} == {
        "All time": (None, None),
        "This month": this_month,
        "Last month": last_month,
        "Last 3 months": (three_months_start, this_month[1]),
    }


@pytest.mark.parametrize(
    ("start", "end", "active"),
    [
        (None, None, ["All time"]),
        ("2027-01-01", "2027-01-31", ["This month"]),
        ("2026-12-01", "2026-12-31", ["Last month"]),
        ("2026-11-01", "2027-01-31", ["Last 3 months"]),
        ("2027-01-01", "2027-01-15", []),
        ("2027-01-01", None, []),
        (None, "2027-01-31", []),
    ],
)
def test_preset_is_active_only_when_both_dates_match(start, end, active):
    presets = build_date_presets(date(2027, 1, 15), start, end)
    assert [preset["label"] for preset in presets if preset["active"]] == active


def test_no_preset_is_active_after_an_error():
    presets = build_date_presets(date(2027, 1, 15), None, None, has_error=True)
    assert not any(preset["active"] for preset in presets)


# Query helpers and build functions


@pytest.mark.parametrize(
    ("start", "end", "days", "total"),
    [
        (None, None, [21, 20, 15, 10, 9], 3600),
        ("2026-06-10", "2026-06-20", [20, 15, 10], 600),
        ("2026-06-10", None, [21, 20, 15, 10], 2600),
        (None, "2026-06-20", [20, 15, 10, 9], 1600),
        ("2026-06-15", "2026-06-15", [15], 200),
        ("2025-01-01", "2025-12-31", [], 0),
    ],
)
def test_helpers_apply_an_inclusive_range(june, start, end, days, total):
    dates = {"start_date": start, "end_date": end}
    expected = [f"2026-06-{day:02}" for day in days]

    assert [row["date"] for row in db.get_recent_expenses(june, **dates)] == expected
    summary = db.get_expense_summary(june, **dates)
    assert (summary["total"], summary["expense_count"]) == (total, len(days))
    assert sum(row["amount"] for row in db.get_category_totals(june, **dates)) == total


def test_recent_expenses_are_filtered_before_the_limit(june):
    rows = db.get_recent_expenses(
        june, limit=2, start_date="2026-06-09", end_date="2026-06-15"
    )
    assert [row["date"] for row in rows] == ["2026-06-15", "2026-06-10"]


def test_build_functions_pass_the_range_on(june):
    dates = ("2026-06-10", "2026-06-20")

    history = build_transaction_history(june, *dates)
    assert [row["description"] for row in history] == ["Last day", "Middle", "First day"]
    assert build_summary(june, *dates) == {"total": 600, "expense_count": 3}
    assert build_category_breakdown(june, *dates) == [
        {"name": "Food", "amount": 400, "percent": 67},
        {"name": "Bills", "amount": 200, "percent": 33},
    ]


# No filter


@pytest.mark.parametrize(
    "query",
    ["", "?start_date=&end_date=", "?start_date=%20%20&end_date=%09", "?start_date="],
)
def test_no_dates_shows_all_expenses_with_all_time_active(client, query):
    login(client)
    response = client.get(f"/profile{query}")

    assert response.status_code == 200
    assert get_figures(response.text) == ["₹6,128.00", "8", "Shopping"]
    assert len(get_transaction_rows(response.text)) == 8
    assert len(get_breakdown(response.text)) == 7
    assert get_active(response.text) == ["All time"]
    assert get_input_values(response.text) == ("", "")
    assert 'role="alert"' not in response.text


def test_new_user_without_a_filter_sees_no_expenses_yet(client, new_user_id):
    page = get_filtered(client)
    assert EMPTY_MESSAGE in get_section(page, "Recent expenses")
    assert EMPTY_MESSAGE in get_section(page, "Spending by category")
    assert PERIOD_MESSAGE not in page


# Filtered page


def test_custom_range_updates_every_section_together(client, june):
    page = get_filtered(client, "2026-06-10", "2026-06-20")

    assert get_figures(page) == ["₹600.00", "3", "Food"]
    assert get_descriptions(page) == ["Last day", "Middle", "First day"]
    assert get_breakdown(page) == [
        ("Food", "₹400.00", "67%"),
        ("Bills", "₹200.00", "33%"),
    ]
    assert get_input_values(page) == ("2026-06-10", "2026-06-20")
    assert get_active(page) == []
    assert 'role="alert"' not in page


@pytest.mark.parametrize(
    ("start", "end", "figures", "descriptions"),
    [
        ("2026-06-15", "2026-06-15", ["₹200.00", "1", "Bills"], ["Middle"]),
        ("2026-06-10", None, ["₹2,600.00", "4", "Transport"], ALL_JUNE[:4]),
        ("2026-06-10", "", ["₹2,600.00", "4", "Transport"], ALL_JUNE[:4]),
        (None, "2026-06-20", ["₹1,600.00", "4", "Shopping"], ALL_JUNE[1:]),
        ("", "2026-06-20", ["₹1,600.00", "4", "Shopping"], ALL_JUNE[1:]),
    ],
)
def test_single_day_and_one_sided_ranges(client, june, start, end, figures, descriptions):
    page = get_filtered(client, start, end)

    assert get_figures(page) == figures
    assert get_descriptions(page) == descriptions
    assert get_input_values(page) == (start or "", end or "")
    assert get_active(page) == []


def test_whitespace_around_dates_is_trimmed(client, june):
    page = get_filtered(client, "  2026-06-10 ", "\t2026-06-20\n")

    assert get_figures(page) == ["₹600.00", "3", "Food"]
    assert get_input_values(page) == ("2026-06-10", "2026-06-20")


def test_percentages_total_100_within_the_range(client, new_user_id):
    for category in ("Bills", "Food", "Health"):
        add_expense(new_user_id, category=category, day="2026-06-15")
    add_expense(new_user_id, 5000, "Shopping", "2026-07-15")

    page = get_filtered(client, "2026-06-01", "2026-06-30")
    breakdown = get_breakdown(page)

    assert sorted(name for name, _, _ in breakdown) == ["Bills", "Food", "Health"]
    assert sum(int(share.rstrip("%")) for _, _, share in breakdown) == 100


def test_table_shows_the_newest_ten_in_range_and_totals_count_all(client, new_user_id):
    for day in range(1, 13):
        add_expense(new_user_id, day=f"2026-06-{day:02}")
        # Newer than the range, so a limit applied first would leave nothing.
        add_expense(new_user_id, day=f"2026-07-{day:02}")

    page = get_filtered(client, "2026-06-01", "2026-06-30")

    assert get_figures(page) == ["₹1,200.00", "12", "Food"]
    assert [row[0] for row in get_transaction_rows(page)] == [
        f"{day:02} Jun 2026" for day in range(12, 2, -1)
    ]
    assert get_breakdown(page) == [("Food", "₹1,200.00", "100%")]


def test_filter_uses_the_expense_date_not_created_at(client, new_user_id):
    add_expense(new_user_id, day="2020-06-15")
    created = fetch_all("SELECT date(created_at) AS day FROM expenses "
                        "WHERE user_id = ?", (new_user_id,))[0]["day"]

    assert get_figures(get_filtered(client, "2020-06-15", "2020-06-15"))[1] == "1"
    assert get_figures(get_filtered(client, created, created))[1] == "0"


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("2025-01-01", "2025-01-31"),
        ("2027-01-01", None),
        (None, "2025-01-01"),
    ],
)
def test_range_without_expenses(client, june, start, end):
    page = get_filtered(client, start, end)

    assert get_figures(page) == ["₹0.00", "0", "—"]
    for heading in ("Recent expenses", "Spending by category"):
        assert PERIOD_MESSAGE in get_section(page, heading)
    assert get_transaction_rows(page) == []
    assert get_breakdown(page) == []
    assert "No expenses yet." not in page


def test_new_user_with_a_filter_sees_the_period_message(client, new_user_id):
    page = get_filtered(client, "2026-06-01", "2026-06-30")

    for heading in ("Recent expenses", "Spending by category"):
        assert PERIOD_MESSAGE in get_section(page, heading)
    assert "No expenses yet." not in page


# Errors


@pytest.mark.parametrize(
    ("start", "end", "message"),
    [
        ("abc", None, INVALID_MESSAGE),
        (None, "2026-02-30", INVALID_MESSAGE),
        ("2026-06-10", "abc", INVALID_MESSAGE),
        ("abc", "2026-06-20", INVALID_MESSAGE),
        ("abc", "xyz", INVALID_MESSAGE),
        ("2026-06-01' OR '1'='1", None, INVALID_MESSAGE),
        ("a" * 2000, None, INVALID_MESSAGE),
        ("2026-06-20", "2026-06-10", ORDER_MESSAGE),
        ("2026-06-16", "2026-06-15", ORDER_MESSAGE),
    ],
)
def test_bad_dates_return_400_and_show_all_expenses(client, june, start, end, message):
    page = get_filtered(client, start, end, status=400)

    assert page.count(message) == 1
    other = ORDER_MESSAGE if message == INVALID_MESSAGE else INVALID_MESSAGE
    assert other not in page
    assert get_figures(page) == ["₹3,600.00", "5", "Transport"]
    assert get_descriptions(page) == ALL_JUNE
    assert len(get_breakdown(page)) == 4
    assert get_active(page) == []
    assert get_input_values(page) == (start or "", end or "")


def test_error_is_above_the_form_and_linked_to_both_inputs(client, new_user_id):
    page = get_filtered(client, "abc", status=400)
    error = f'<p class="auth-error" id="date-error" role="alert">{INVALID_MESSAGE}</p>'

    assert page.index(error) < page.index('<form class="date-form"')
    inputs = FilterParser(page).inputs
    for name in ("start_date", "end_date"):
        assert inputs[name]["attrs"]["aria-describedby"] == "date-error"
    assert "aria-describedby" not in get_filtered(client)


@pytest.mark.parametrize("field", ["start_date", "end_date"])
@pytest.mark.parametrize("value", [SCRIPT, f'">{SCRIPT}'])
def test_script_in_a_date_is_escaped(client, new_user_id, field, value):
    response = client.get("/profile", query_string={field: value})

    assert response.status_code == 400
    assert SCRIPT not in response.text
    assert FilterParser(response.text).inputs[field]["attrs"]["value"] == value


# Filter controls


def test_filter_form_is_a_labelled_get_form(client, new_user_id):
    parser = FilterParser(get_filtered(client))
    forms = [form for form in parser.forms if "start_date" in form["inputs"]]

    assert len(forms) == 1
    assert forms[0]["attrs"].get("method", "get").lower() == "get"
    assert forms[0]["attrs"]["action"] == "/profile"
    assert "end_date" in forms[0]["inputs"]
    assert "Apply" in [text_of(button) for button in parser.buttons] or (
        parser.inputs.get(None, {}).get("attrs", {}).get("value") == "Apply"
    )
    for name, text in (("start_date", "From"), ("end_date", "To")):
        field = parser.inputs[name]
        assert field["attrs"]["type"] == "date"
        assert any(
            text_of(label) == text
            and (
                name in label["inputs"]
                or label["attrs"].get("for") == field["attrs"].get("id", "")
            )
            for label in parser.labels
        )
    assert any(
        element["attrs"].get("aria-label")
        for element in parser.inputs["start_date"]["ancestors"]
    )


def test_filter_sits_between_the_user_card_and_the_summary(client, new_user_id):
    page = get_filtered(client)
    positions = [
        page.index(VALID_FORM["email"]),
        page.index("All time"),
        page.index('name="start_date"'),
        page.index(get_section(page, "Summary")),
    ]
    assert positions == sorted(positions)


@pytest.mark.parametrize(
    ("today", "label", "expected"),
    [
        ("2027-01-15", "All time", {}),
        ("2027-01-15", "This month", ("2027-01-01", "2027-01-31")),
        ("2027-01-15", "Last month", ("2026-12-01", "2026-12-31")),
        ("2027-01-15", "Last 3 months", ("2026-11-01", "2027-01-31")),
        ("2028-03-31", "Last month", ("2028-02-01", "2028-02-29")),
    ],
)
def test_quick_option_links(client, new_user_id, monkeypatch, today, label, expected):
    freeze_today(monkeypatch, today)
    url = urlsplit(get_quick_options(get_filtered(client))[label]["href"])
    if expected:
        expected = {"start_date": [expected[0]], "end_date": [expected[1]]}

    assert url.path == "/profile"
    assert parse_qs(url.query) == expected


@pytest.mark.parametrize(
    ("label", "values", "descriptions"),
    [
        ("All time", ("", ""), [7, 6, 5, 4, 3, 2, 1]),
        ("This month", ("2027-01-01", "2027-01-31"), [6, 5]),
        ("Last month", ("2026-12-01", "2026-12-31"), [4, 3]),
        ("Last 3 months", ("2026-11-01", "2027-01-31"), [6, 5, 4, 3, 2]),
    ],
)
def test_choosing_a_quick_option(
    client, new_user_id, monkeypatch, label, values, descriptions
):
    days = ["2026-10-31", "2026-11-01", "2026-12-01", "2026-12-31",
            "2027-01-01", "2027-01-31", "2027-02-01"]
    for number, day in enumerate(days, start=1):
        add_expense(new_user_id, day=day, description=f"Expense {number}")
    freeze_today(monkeypatch, "2027-01-15")

    href = get_quick_options(get_filtered(client))[label]["href"]
    response = client.get(href)

    assert response.status_code == 200
    assert get_active(response.text) == [label]
    assert get_input_values(response.text) == values
    assert get_descriptions(response.text) == [f"Expense {n}" for n in descriptions]
    assert get_figures(response.text)[1] == str(len(descriptions))


def test_typed_range_matching_a_quick_option_marks_it(client, new_user_id, monkeypatch):
    freeze_today(monkeypatch, "2027-01-15")
    page = get_filtered(client, "2026-12-01", "2026-12-31")
    assert get_active(page) == ["Last month"]


# Users, repeat visits and side effects


def test_users_with_the_same_range_see_only_their_own_expenses(client, june):
    add_expense(get_user_id(DEMO_EMAIL), 75, "Health", "2026-06-15", "Demo only")
    query = ("2026-06-10", "2026-06-20")

    page = get_filtered(client, *query)
    assert get_figures(page) == ["₹600.00", "3", "Food"]
    assert "Demo only" not in page

    client.get("/logout")
    login(client)
    page = get_filtered(client, *query)
    assert get_figures(page) == ["₹75.00", "1", "Health"]
    assert get_descriptions(page) == ["Demo only"]


def test_filtered_url_gives_the_same_results_again(app, client, june):
    url = "/profile?" + urlencode(
        {"start_date": "2026-06-10", "end_date": "2026-06-20"}
    )
    first = client.get(url).text
    refreshed = client.get(url).text
    new_tab = app.test_client()
    login(new_tab, VALID_FORM["email"], VALID_FORM["password"])

    for page in (refreshed, new_tab.get(url).text):
        assert get_figures(page) == get_figures(first) == ["₹600.00", "3", "Food"]
        assert get_descriptions(page) == get_descriptions(first)
        assert get_breakdown(page) == get_breakdown(first)


def test_filter_is_not_remembered(client, june):
    get_filtered(client, "2026-06-15", "2026-06-15")
    page = get_filtered(client)

    assert get_figures(page) == ["₹3,600.00", "5", "Transport"]
    assert get_input_values(page) == ("", "")
    assert get_active(page) == ["All time"]


@pytest.mark.parametrize(
    ("start", "end", "status"),
    [
        (None, None, 200),
        ("2026-06-10", "2026-06-20", 200),
        ("2025-01-01", "2025-01-31", 200),
        ("abc", None, 400),
        ("2026-06-20", "2026-06-10", 400),
        ("'; DELETE FROM expenses; --", None, 400),
    ],
)
def test_filtering_changes_no_rows(client, june, start, end, status):
    before = snapshot_db()
    get_filtered(client, start, end, status=status)
    assert snapshot_db() == before
