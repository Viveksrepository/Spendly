# Spec: Add Expense

## Overview
Let signed-in users record an expense. `/expenses/add` is a stub that returns a plain string, so the only expenses in the app are the demo user's seeded ones, and a newly registered user can never get past "No expenses yet.". This step replaces the stub with a form for the amount, category, date and an optional description, checks the input, saves it to the `expenses` table and returns to the profile page. It follows Steps 5 and 6 because the profile page already shows and filters real expenses, so a new one appears there straight away. It comes before editing and deleting (Steps 8–9), which need user-created expenses to work on.

## Depends on
- Step 1 — Database setup (`expenses` table)
- Step 3 — Login and logout (`g.user`)
- Step 5 — Backend routes for profile page (where the new expense appears)
- Step 6 — Date filter for profile page (relies on dates stored as `YYYY-MM-DD`)

## Routes
- `GET /expenses/add` — show the empty form, with the date set to today (replaces the stub) — logged-in
- `POST /expenses/add` — check the input, save the expense, redirect to the profile page — logged-in

Both methods are handled by the existing `add_expense()` view.

| Request | Response |
|---|---|
| `GET` or `POST`, signed out | 302 redirect to `url_for('login')`; nothing is saved |
| `GET`, signed in | 200, empty form |
| `POST`, valid input | 302 redirect to `url_for('profile', added=1)` |
| `POST`, invalid input | 400, the form again with an error and the submitted values; nothing is saved |

Fields are checked in this order, and only the first error is shown:

| Field | Rule | Error |
|---|---|---|
| `amount` | Required; a number from 0.01 to 9999999.99 with at most two decimal places | "Please enter an amount from ₹0.01 to ₹9,999,999.99, with at most two decimal places." |
| `category` | Required; exactly one of the categories below | "Please choose a category." |
| `date` | Required; a real date | "Please enter a valid date." |
| `description` | Optional; at most 100 characters | "Description must be at most 100 characters." |

Categories, in this order: Food, Transport, Bills, Health, Entertainment, Shopping, Other. These are the ones the seed data already uses.

## Database changes
No changes to tables, columns or constraints. The existing `expenses` table already has `user_id`, `amount`, `category`, `date`, `description` (nullable) and `created_at`.

One new helper is needed in `database/db.py`:

- `create_expense(user_id, amount, category, expense_date, description=None)` — inserts the expense and returns its `id`. Inputs must already be validated

In `app.py`:

- `EXPENSE_CATEGORIES` — new constant; used for both the form's options and the validation
- `parse_expense_form(form)` — new; returns the cleaned values and an error message, one of which is always `None`

## Templates
- **Create:**
  - `templates/add_expense.html`
    - Heading "Add expense", then a form with amount, category, date and description, an "Add expense" button and a link back to the profile page
    - Reuse the existing `.auth-section`, `.auth-container`, `.auth-header`, `.auth-title`, `.auth-card`, `.form-group`, `.form-input`, `.btn-submit` and `.auth-switch` classes
    - Label the amount "Amount (₹)"
    - The category is a `<select>` that starts on an empty "Choose a category" option
    - Show the error above the form with `.auth-error` and `role="alert"`
- **Modify:**
  - `templates/profile.html`
    - Add an "Add expense" link, styled as a button, to the user card
    - Show "Expense added." at the top of the page with `.auth-success` and `role="status"` when `request.args.get('added')` is set, the same way `login.html` handles `registered`

## Files to change
- `app.py` — replace the stub, add the constant and function listed above, and move the route out of the "Placeholder routes" section
- `database/db.py` — add `create_expense()`
- `templates/profile.html` — changes listed above
- `static/css/profile.css` — place the "Add expense" link in the user card, including the phone layout
- `static/js/main.js` — disable the submit button of forms marked `data-submit-once`
- `CLAUDE.md` — update the `/expenses/add` row in the routes table to `GET/POST`, and add `create_expense()` to the `db.py` line in the architecture section

## Files to create
- `templates/add_expense.html`
- `tests/test_add_expense.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies. Use `decimal` and `datetime` from the standard library.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no changes to authentication in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles or `<style>` tags
- JavaScript only to disable the submit button once the form is submitted, so a double-click does not save the expense twice. Keep it in `static/js/main.js`; the form must still work without JavaScript, and the button must work again after going back to the page
- Use `url_for()` for every link, form action and redirect
- All SQL stays in `database/db.py`; the route must not import `sqlite3` or open a connection
- Take the user id from `g.user`, never from the form or URL. Ignore any `user_id` that is submitted
- Only `POST` may save anything. Always redirect after saving, so a refresh does not add the expense again
- Validate everything on the server, even though the browser checks it too (`required`, `min`, `max`, `step="0.01"`, `maxlength`)
- Amount:
  - Parse with `Decimal`, not `float`, so the two-decimal check is exact; convert to `float` only when saving
  - Reject `nan` and `inf` with the normal error. `Decimal` accepts both, and comparing `Decimal("nan")` raises an exception
  - Never round an amount to make it fit; show the error instead
- Date: parse with `date.fromisoformat()` and save `.isoformat()`, never the raw text, as in `parse_date_range()`
- Allow past and future dates. The seed data has dates later in the current month, and "This month" already runs to the end of the month
- Trim whitespace around every field. Save a blank description as `NULL`, not an empty string
- After an error, refill every field, including the selected category. An unknown category goes back to "Choose a category"
- Give every field a visible `<label>`, and keep a visible focus style on every control
- Rely on Jinja's autoescaping; never use `|safe`
- Leave the edit and delete stubs unchanged, and do not link to them
- The existing tests must pass unchanged
- Tests must never touch `expense_tracker.db`; use the existing fixtures in `tests/conftest.py`
- Out of scope: custom categories, receipts, recurring expenses, other currencies, adding several expenses at once, blocking repeat submissions on the server (for example, going back and resubmitting), returning to a previously filtered profile page, and CSRF tokens (`SESSION_COOKIE_SAMESITE = "Lax"` already keeps the session cookie off cross-site `POST` requests)

## Definition of done
- [ ] Visiting `/expenses/add` while signed out redirects to `/login`, and a signed-out `POST` saves nothing
- [ ] The profile page has an "Add expense" link that opens the form
- [ ] The form opens with today's date, an empty amount and description, and "Choose a category" selected
- [ ] The category list shows the 7 categories in the order above
- [ ] Adding ₹250.50, Food, today, "Lunch" redirects to the profile page, which shows "Expense added." and the new expense
- [ ] The total, expense count, top category and category breakdown all include the new expense
- [ ] A newly registered user's first expense replaces "No expenses yet." in both sections
- [ ] Refreshing the profile page after adding does not add the expense again
- [ ] Double-clicking "Add expense" saves one expense, and the button works again after going back to the form
- [ ] An expense without a description, or with only spaces, is saved as `NULL` and shows "—"
- [ ] Amounts of `0.01` and `9999999.99` are accepted
- [ ] Amounts that are blank, `0`, `-5`, `10000000`, `1.234`, `abc`, `nan` and `inf` each show the amount error with status 400, and save nothing
- [ ] A blank category, or one not in the list such as `Rent`, shows "Please choose a category." with status 400
- [ ] A blank date, `abc` and `2026-02-30` each show "Please enter a valid date." with status 400
- [ ] Past and future dates are accepted, and the expense appears under the matching date filter
- [ ] A 100-character description is accepted, and 101 characters shows the description error with status 400
- [ ] A `POST` with no fields at all shows the amount error, not a server error
- [ ] After an error, all submitted values are still in the form
- [ ] A description such as `<script>alert(1)</script>` is displayed as text, both on the profile page and in the form after an error
- [ ] An expense is saved for the signed-in user even if the form includes another `user_id`, and other users do not see it
- [ ] At 375px and desktop widths, the form and the "Add expense" link fit without overflowing, and can be used with only the keyboard
- [ ] `/expenses/1/edit` and `/expenses/1/delete` still return their placeholder text
- [ ] `pytest` passes, including the existing tests, and leaves `expense_tracker.db` unmodified
