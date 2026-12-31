# Spec: Date Filter for Profile Page

## Overview
Let users choose which dates the profile page covers. After Step 5, `/profile` always shows figures for all of the user's expenses, so there is no way to answer "what did I spend this month?". This step adds a filter with quick options (all time, this month, last month, last 3 months) and a custom date range. The chosen range applies to the summary, recent expenses and category breakdown together, so the figures always agree with each other. It comes before adding, editing and deleting expenses (Steps 7–9) because the page gets harder to read as real expenses build up.

## Depends on
- Step 1 — Database setup (`expenses.date`, stored as `YYYY-MM-DD` text)
- Step 3 — Login and logout (`g.user`)
- Step 4 — Profile page design (`profile.html`, `profile.css`)
- Step 5 — Backend routes for profile page (the query helpers and `build_*` functions this step extends)

## Routes
No new routes. The existing route changes:

- `GET /profile` — accepts two optional query parameters, `start_date` and `end_date` — logged-in; still redirects to `url_for('login')` when signed out

| Request while signed in | Response |
|---|---|
| No dates, or both blank | 200, all expenses |
| Both dates | 200, expenses from `start_date` to `end_date`, including both days |
| Only `start_date` | 200, expenses on or after that date |
| Only `end_date` | 200, expenses on or before that date |
| A date that isn't valid, e.g. `2026-02-30` or `abc` | 400, "Please enter valid dates.", all expenses |
| `start_date` after `end_date` | 400, "The start date must be on or before the end date.", all expenses |

The quick options are links to the same route with their dates filled in. There is no separate parameter for them.

| Quick option | Range |
|---|---|
| All time | No dates |
| This month | First to last day of the current month |
| Last month | First to last day of the previous month |
| Last 3 months | First day of the month two months ago to the last day of the current month |

## Database changes
No changes to tables, columns or constraints.

These helpers in `database/db.py` each get two optional arguments, `start_date=None` and `end_date=None`, given as `YYYY-MM-DD` text. `None` means no limit on that side:

- `get_recent_expenses(user_id, limit=10, start_date=None, end_date=None)`
- `get_expense_summary(user_id, start_date=None, end_date=None)`
- `get_category_totals(user_id, start_date=None, end_date=None)`

All three use the same fixed condition, so no SQL is built from strings:

```sql
AND date BETWEEN COALESCE(?, date) AND COALESCE(?, date)
```

In `app.py`:

- `parse_date_range(start_text, end_text)` — new; returns the start date, the end date and an error message, each `None` if absent. Both dates are `None` when there is an error
- `build_date_presets(today, start_date, end_date)` — new; returns `label`, `start_date`, `end_date` and `active` for each quick option. Takes `today` as an argument so it can be tested with fixed dates
- `build_transaction_history()`, `build_summary()` and `build_category_breakdown()` — also take optional `start_date` and `end_date`, and pass them to the helpers

## Templates
- **Create:** none
- **Modify:**
  - `templates/profile.html`
    - Add the filter between the user card and the summary: the four quick options, then a form with "From" and "To" date inputs and an "Apply" button
    - Mark the active quick option visually and with `aria-current="true"`. A custom range that matches no quick option marks none of them
    - Keep the submitted dates in the inputs, including after an error. Choosing a quick option fills them with its dates
    - Show the error above the form with the existing `.auth-error` class and `role="alert"`
    - When a filter is applied and nothing matches, show "No expenses in this period." in place of the recent expenses table and the category list. Without a filter, keep "No expenses yet."

## Files to change
- `app.py` — read the dates in `profile()`, add the two new functions, pass the range to the `build_*` functions
- `database/db.py` — changes listed above
- `templates/profile.html` — changes listed above
- `static/css/profile.css` — styles for the filter, including the phone layout
- `CLAUDE.md` — mention the date filter in the `/profile` row of the routes table

## Files to create
- `tests/test_date_filter.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies. Use `datetime` and `calendar` from the standard library.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no changes to authentication in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles or `<style>` tags
- No JavaScript: the filter is links and a `GET` form, so a filtered page can be refreshed, bookmarked and used with the back button
- Use `url_for()` for the form action and every quick option link
- All SQL stays in `database/db.py`, and every query still filters by the signed-in user's id
- Filter in SQL, not in Python, and before `LIMIT`, so that recent expenses shows the newest 10 within the range
- Filter on `expenses.date`, never on `created_at`
- Parse with `date.fromisoformat()` and pass `.isoformat()` to the database, never the raw text: some Python versions also accept forms such as `20261201`, which would compare wrongly as text
- Trim whitespace around the dates; treat a blank date as not given
- Validate on the server even though the browser has date inputs
- Show one error at a time. With an error, show all expenses and mark no quick option as active
- Months are calendar months in the server's local time. Quick options must work across a year boundary and in February
- Do not add an `<h1>` or `<h2>` for the filter; label it with `aria-label`. An existing test checks the page's headings
- Give each date input a visible `<label>`, and keep a visible focus style on links, inputs and the button
- Rely on Jinja's autoescaping; never use `|safe`
- Existing calls without dates must behave as before, and the existing tests must pass unchanged
- Tests must never touch `expense_tracker.db`; use the existing fixtures in `tests/conftest.py`
- Out of scope: remembering the filter between visits, filtering by category or amount, sorting, pagination, charts, and comparing periods

## Definition of done
- [ ] Visiting `/profile` with no dates shows the same figures as before, with "All time" marked as active
- [ ] Visiting `/profile?start_date=2026-01-01` while signed out redirects to `/login`
- [ ] Each quick option shows the right range in the date inputs, and only that option is marked as active
- [ ] With today as 15 January 2027, "Last month" is 1–31 December 2026 and "Last 3 months" is 1 November 2026 to 31 January 2027
- [ ] With today as 31 March 2028, "Last month" is 1–29 February 2028
- [ ] A custom range updates the total, expense count, top category, recent expenses and category breakdown together
- [ ] Expenses dated exactly on the start date or end date are included, and those a day outside are not
- [ ] A range with the same start and end date shows that single day's expenses
- [ ] Filling in only "From" or only "To" works
- [ ] Category percentages add up to 100% within the chosen range
- [ ] With more than 10 expenses in the range, the table shows the newest 10 in the range and the totals count all of them
- [ ] A range with no expenses shows ₹0.00, 0 expenses, "—" as the top category and "No expenses in this period." in both sections
- [ ] A new user with no filter still sees "No expenses yet."
- [ ] `?start_date=abc` and `?end_date=2026-02-30` show "Please enter valid dates." with status 400, and no server error
- [ ] A start date after the end date shows "The start date must be on or before the end date." with status 400, and keeps both dates in the inputs
- [ ] A date such as `"><script>alert(1)</script>` is not executed
- [ ] Two users using the same range each see only their own expenses
- [ ] The filtered page shows the same results after a refresh, or when its URL is opened in a new tab
- [ ] At 375px and desktop widths, the filter fits without overflowing, and everything in it can be reached and used with the keyboard
- [ ] `pytest` passes, including the existing tests, and leaves `expense_tracker.db` unmodified
