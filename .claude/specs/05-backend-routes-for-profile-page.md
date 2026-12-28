# Spec: Backend Routes for Profile Page

## Overview
Connect the profile page to the database. Step 4 built the full page layout, but `/profile` shows the same made-up person and expenses (`SAMPLE_PROFILE` in `app.py`) to everyone. This step replaces that data with the signed-in user's own details, totals, recent expenses and category breakdown, read from the `users` and `expenses` tables. It also handles something the sample data never had to: a new user with no expenses. It comes before adding, editing and deleting expenses (Steps 7–9) so that those changes have a real page to show up on.

## Depends on
- Step 1 — Database setup (`users` and `expenses` tables, seeded demo user with 8 expenses)
- Step 2 — Registration (new users, who start with no expenses)
- Step 3 — Login and logout (`session["user_id"]`, `g.user`)
- Step 4 — Profile page design (`profile.html`, `profile.css`)

## Routes
No new routes. The existing route changes:

- `GET /profile` — show the signed-in user's own details and expenses — logged-in; still redirects to `url_for('login')` when signed out

## Database changes
No changes to tables, columns or constraints. The existing `users` and `expenses` tables have everything needed.

Changes to the helpers in `database/db.py`:

- `get_user_by_id(user_id)` — also return `created_at`. Still never select `password_hash`
- `get_expense_summary(user_id)` — new; returns `total` and `expense_count`, both 0 if the user has no expenses
- `get_category_totals(user_id)` — new; returns `name` and `amount` for each category the user has spent in, largest amount first, ties in alphabetical order
- `get_recent_expenses(user_id, limit=10)` — new; returns `date`, `description`, `category` and `amount`, newest date first, ties by highest `id` first

`app.py` turns those rows into what the template needs, with one function per section:

- `build_user_card(user)` — `name`, `email`, `initials` and `member_since`
- `build_transaction_history(user_id)` — recent expenses with `date` converted from text to a `date` object, because the template formats it with `strftime`
- `build_summary(user_id)` — `total` and `expense_count`
- `build_category_breakdown(user_id)` — `name`, `amount` and `percent`

## Templates
- **Create:** none
- **Modify:**
  - `templates/profile.html`
    - Remove the "Sample data" notice
    - Use the real data in place of `sample`
    - No expenses: total `₹0.00`, count `0`, top category "—", and "No expenses yet." in place of both the recent expenses table and the category list
    - Expense with a missing or blank description: show "—"

## Files to change
- `app.py` — load the real data in `profile()`; delete `SAMPLE_PROFILE` and any import it leaves unused
- `database/db.py` — changes listed above
- `templates/profile.html` — changes listed above
- `static/css/profile.css` — delete `.profile-notice`; add a style for the "No expenses yet." message; widen the category amount column if large amounts don't fit
- `tests/test_profile.py` — replace the sample-data tests with tests for the cases in the definition of done; keep the access, style and navbar tests
- `CLAUDE.md` — update the `/profile` row in the routes table, and add the new helpers to the `db.py` line in the architecture section

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no changes to authentication in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles or `<style>` tags
- All SQL stays in `database/db.py`; the route must not import `sqlite3` or open a connection
- Every expense query must filter by `user_id`, and the id must come from the session, never from the URL or form data
- Do totals, grouping, sorting and limiting in SQL, not in Python. One exception: `build_category_breakdown()` adds up the category amounts itself, so that it doesn't depend on the summary
- Close every connection with `with closing(get_db()) as conn:`, as in the existing helpers
- Figures cover all of the user's expenses, whatever their date
- Top category is the first row of `get_category_totals()`; do not add a query for it
- Percentages: whole numbers that always total 100. Round each one, then add or subtract any difference on the largest category. If the total is 0, every percentage is 0
- Initials: first letters of the first and last words of the name, uppercase; one letter if the name is a single word
- Member since: month and year of `created_at`, e.g. "December 2026"
- Keep the Step 4 layout, section order and `₹` formatting with two decimals
- Rely on Jinja's autoescaping for names, descriptions and categories; never use `|safe`
- Tests must never touch `expense_tracker.db`; use the existing fixtures in `tests/conftest.py`
- Out of scope: date filters, monthly summaries, pagination or a "view all" page, editing the profile, links to the add, edit and delete stubs, and Indian digit grouping (`₹1,00,000.00`)

## Definition of done
- [ ] Visiting `/profile` while signed out redirects to `/login`
- [ ] Signed in as `demo@spendly.com`, the user card shows "Demo User", the demo email, the initials "DU" and the month the account was created
- [ ] With only its 8 seeded expenses, the demo user sees a total of ₹6,128.00, 8 expenses and Shopping as the top category
- [ ] The demo user's recent expenses list all 8, newest first, from "Dinner with friends" to "Groceries"
- [ ] The demo user's category breakdown lists all 7 categories, largest first, with Food combined as ₹1,230.00 and percentages that add up to 100%
- [ ] The "Sample data" notice, "Nitish Sharma" and `nitish@example.com` no longer appear, and `SAMPLE_PROFILE` is gone from `app.py`
- [ ] A newly registered user sees their own name and email, ₹0.00, 0 expenses, "—" as the top category and "No expenses yet." in both sections, with no error
- [ ] Two users with different expenses each see only their own details, totals and expenses
- [ ] An expense added directly to the database appears in the figures after refreshing the page
- [ ] A user with more than 10 expenses sees only the newest 10, but the totals count all of them
- [ ] Two expenses on the same date are listed with the most recently added first
- [ ] An expense without a description shows "—", not "None"
- [ ] A user whose expenses total ₹0 sees the page without an error
- [ ] A user with a single-word name sees one initial
- [ ] A name or description such as `<script>alert(1)</script>` is displayed as text, not executed
- [ ] The page never contains the password hash
- [ ] With a category total of ₹1,00,000 or more, amounts do not overlap or overflow at 375px and desktop widths
- [ ] `pytest` passes and leaves `expense_tracker.db` unmodified
