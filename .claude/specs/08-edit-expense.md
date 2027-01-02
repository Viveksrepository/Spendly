# Spec: Edit Expense

## Overview
Let signed-in users correct an expense they have already saved. `/expenses/<id>/edit` is a stub that returns a plain string, so a mistyped amount or wrong category is permanent, and it skews the total and category breakdown. This step replaces the stub with a form filled in with the expense's current values, checks the input with the same rules as adding, updates the row and returns to the profile page. It also adds an "Edit" link to each row of the recent expenses table. It follows Step 7 because it reuses that step's form and validation. It is the first route that takes an expense id from the URL, so it also sets the ownership check that deleting (Step 9) will need.

## Depends on
- Step 1 — Database setup (`expenses` table)
- Step 3 — Login and logout (`g.user`)
- Step 5 — Backend routes for profile page (the recent expenses table, where the links go)
- Step 6 — Date filter for profile page (the way to reach expenses older than the newest 10)
- Step 7 — Add expense (`parse_expense_form()`, `EXPENSE_CATEGORIES`, the form layout and `data-submit-once`)

## Routes
- `GET /expenses/<int:id>/edit` — show the form with the expense's current values (replaces the stub) — logged-in, own expenses only
- `POST /expenses/<int:id>/edit` — check the input, update the expense, redirect to the profile page — logged-in, own expenses only

Both methods are handled by the existing `edit_expense()` view. Checks run in the order of this table:

| Request | Response |
|---|---|
| `GET` or `POST`, signed out | 302 redirect to `url_for('login')`, whether or not the expense exists; nothing is saved |
| `GET` or `POST`, no such expense, or it belongs to another user | 404; nothing is saved |
| `GET`, own expense | 200, form with the current values |
| `POST`, invalid input | 400, the form again with an error and the submitted values; nothing is saved |
| `POST`, valid input | 302 redirect to `url_for('profile', updated=1)` |

The fields, rules, error messages and categories are exactly those of Step 7.

## Database changes
No changes to tables, columns or constraints.

Changes to the helpers in `database/db.py`:

- `get_expense(expense_id, user_id)` — new; returns `id`, `amount`, `category`, `date` and `description`, or `None` if that user has no such expense
- `update_expense(expense_id, user_id, amount, category, expense_date, description=None)` — new; updates the four editable columns and returns `True`, or `False` if that user has no such expense. Inputs must already be validated
- `get_recent_expenses()` — also return `id`, for the links

In `app.py`:

- `read_expense_form(submitted)` — new; returns the four trimmed fields from `request.form`. Moved out of `add_expense()` so both routes share it
- `build_expense_form(expense)` — new; turns a saved expense into the text shown in the form: the amount with two decimals and no commas (`250.50`), and a missing description as an empty string
- `build_transaction_history()` — also include each expense's `id`
- `parse_expense_form()` — no change in behaviour; its docstring should also mention `update_expense()`

## Templates
- **Create:**
  - `templates/edit_expense.html`
    - Same layout, fields, labels, limits and classes as `add_expense.html`, including the error block and `data-submit-once`
    - Heading and page title "Edit expense", a "Save changes" button, and the "Back to profile" link
    - The form posts to `url_for('edit_expense', id=...)`
- **Modify:**
  - `templates/profile.html`
    - Add a fifth column to the recent expenses table with an "Edit" link in each row. Its header cell is empty, with `aria-label="Actions"`
    - Give each link an accessible name that includes the expense's description, by pointing `aria-labelledby` at the link and the description cell. Do not repeat the description in an `aria-label`
    - Show "Expense updated." with `.auth-success` and `role="status"` when `request.args.get('updated')` is set, the same way as `added`

## Files to change
- `app.py` — replace the stub, add the functions listed above, and move the route out of the "Placeholder routes" section
- `database/db.py` — changes listed above
- `templates/profile.html` — changes listed above
- `static/css/profile.css` — style the "Edit" link and its focus outline, including the phone layout
- `tests/test_profile.py` — allow for the fifth column: `get_transaction_rows()` reads five cells per row and returns the first four, and the expected headers gain an empty one
- `tests/test_add_expense.py` — remove the edit route from `test_later_steps_are_still_placeholders`; keep the delete route
- `CLAUDE.md` — mark the `/expenses/<id>/edit` row in the routes table as implemented with `GET/POST`, and add `get_expense()` and `update_expense()` to the `db.py` line in the architecture section

## Files to create
- `templates/edit_expense.html`
- `tests/test_edit_expense.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (no changes to authentication in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No inline styles or `<style>` tags
- No new JavaScript: `data-submit-once` in `static/js/main.js` already handles double-clicks
- Use `url_for()` for every link, form action and redirect
- All SQL stays in `database/db.py`; the route must not import `sqlite3` or open a connection
- Ownership:
  - Both the `SELECT` and the `UPDATE` must have `WHERE id = ? AND user_id = ?`. Do not fetch by id alone and compare afterwards
  - Take the user id from `g.user`, and the expense id from the URL. Ignore any `id` or `user_id` in the form
  - Return 404, not 403, for another user's expense, so the response does not reveal that it exists
- Use `abort(404)` for a missing expense, and check for it before validating the form. Also return 404 if `update_expense()` returns `False`, which means the expense disappeared in between
- An id too large for SQLite, such as `99999999999999999999`, must give a 404. `sqlite3` raises `OverflowError` for it, which would otherwise be a server error
- Only `POST` may save anything. Flask also sends `HEAD` requests to the view
- Always redirect after saving
- Reuse `parse_expense_form()` for validation; do not copy or change its rules
- Update only `amount`, `category`, `date` and `description`. Never change `id`, `user_id` or `created_at`
- Saving without changing anything is a normal success
- Clearing the description saves `NULL`, not an empty string
- After an error, show the submitted values, not the saved ones. An unknown category goes back to "Choose a category"
- Give every field a visible `<label>`, and keep a visible focus style on every control
- Rely on Jinja's autoescaping; never use `|safe`
- Leave the delete stub unchanged, and do not link to it
- The existing tests must pass, with only the changes listed under "Files to change"
- Tests must never touch `expense_tracker.db`; use the existing fixtures in `tests/conftest.py`
- Out of scope: deleting, a custom 404 page, edit history or an "updated at" column, a warning when the same expense is edited in two tabs (the last save wins), returning to a previously filtered profile page, a page listing all expenses, and CSRF tokens (`SESSION_COOKIE_SAMESITE = "Lax"` already keeps the session cookie off cross-site `POST` requests)

## Definition of done
- [ ] Visiting `/expenses/1/edit` while signed out redirects to `/login`, and a signed-out `POST` changes nothing
- [ ] Every row of the recent expenses table has an "Edit" link that opens that row's expense, including when a date filter is applied
- [ ] The form opens with the saved amount, category, date and description; ₹1,899.00 appears as `1899.00`
- [ ] An expense without a description opens with an empty description field, not "None" or "—"
- [ ] Changing all four fields and saving redirects to the profile page, which shows "Expense updated." and the new values
- [ ] The total, top category and category breakdown reflect the change, and the expense count stays the same
- [ ] Changing the date moves the expense to its new place in the table, and it appears under the matching date filter
- [ ] Saving without changing anything succeeds and leaves the expense as it was
- [ ] Editing one expense changes no other expense, and its `id`, `user_id` and `created_at` stay the same
- [ ] Opening or submitting another user's expense returns 404 and changes nothing, even if the form includes that user's `user_id`
- [ ] `/expenses/999999/edit` and `/expenses/99999999999999999999/edit` return 404 for both `GET` and `POST`, not a server error
- [ ] Submitting invalid input for another user's expense returns 404, not 400
- [ ] Each invalid amount, category, date and description from Step 7 shows the same error with status 400, and changes nothing
- [ ] After an error, all submitted values are still in the form, and submitting it again with valid values updates the same expense
- [ ] A `POST` with no fields at all shows the amount error, not a server error
- [ ] Clearing the description, or entering only spaces, saves `NULL` and shows "—" on the profile page
- [ ] `GET` and `HEAD` requests change nothing, even with form values attached
- [ ] Refreshing the profile page after saving does not submit the form again
- [ ] A description such as `<script>alert(1)</script>` is displayed as text in the form
- [ ] The add and edit forms have the same fields, labels, limits and category list
- [ ] Adding an expense still works as before
- [ ] At 375px and desktop widths, the form and the recent expenses table with its "Edit" links fit without overflowing, and can be used with only the keyboard
- [ ] `/expenses/1/delete` still returns its placeholder text
- [ ] `pytest` passes and leaves `expense_tracker.db` unmodified
