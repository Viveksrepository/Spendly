# Spec: Registration

## Overview
Make the existing registration page functional. `GET /register` already renders a form, but submitting it fails with a 405 because no `POST` handler exists. This step validates the submitted name, email and password, stores a new user with a hashed password in the `users` table, and redirects to the sign-in page with a confirmation message. It comes directly after the database setup because every later step (login, profile, expenses) needs real user accounts beyond the seeded demo user. On success, the user is redirected to the login page, which shows a success message. This is the entry point for all authenticated features that follow.

## Depends on
- Step 1 — Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — render the empty registration form (already implemented, behaviour unchanged) — public
- `POST /register` — validate input, create the user, redirect to `/login` — public

Both methods are handled by the existing `register()` view.

| Outcome of `POST /register` | Response |
|---|---|
| Valid input | 302 redirect to `url_for('login', registered=1)` |
| Missing or invalid field | Re-render `register.html` with `error`, status 400 |
| Email already registered | Re-render `register.html` with `error`, status 409 |

## Database changes
No database changes. The existing `users` table in `database/db.py` already has `name`, `email` (`UNIQUE NOT NULL`), `password_hash` and `created_at`.

One new helper is needed in `database/db.py`:

- `create_user(name, email, password)` — hashes the password, inserts the user and returns the new user's `id`. Returns `None` if the email is already taken, by catching `sqlite3.IntegrityError` from the `UNIQUE` constraint.

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html`
    - Replace the hardcoded `action="/register"` with `url_for('register')`
    - Refill `name` and `email` after an error; never refill the password
    - Add `minlength="8"` to the password input
  - `templates/login.html`
    - Show a success message above the form when `request.args.get('registered')` is set, e.g. "Account created. Please sign in."

## Files to change
- `app.py` — accept `GET` and `POST` on `/register`, validate input, call `create_user()`
- `database/db.py` — add `create_user()`
- `templates/register.html` — changes listed above
- `templates/login.html` — success message
- `static/css/style.css` — add `.auth-success` next to `.auth-error`
- `CLAUDE.md` — update the `/register` row in the routes table to `GET/POST /register`

## Files to create
- `tests/__init__.py` — empty; lets plain `pytest` import `app` from the project root
- `tests/conftest.py` — app and client fixtures using a temporary database
- `tests/test_registration.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies. `werkzeug`, `pytest` and `pytest-flask` are already in `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug (`generate_password_hash`); never store, log or re-render the plain password
- Use CSS variables — never hardcode hex values (`.auth-success` can use `--accent` and `--accent-light`)
- All templates extend `base.html`
- Use `url_for()` for every internal link and form action
- All SQL stays in `database/db.py`; the route must not import `sqlite3` or open a connection
- Close the connection in `create_user()` using the same `with closing(get_db()) as conn, conn:` pattern as `seed_db()`
- Validate on the server even though the form has HTML validation:
  - Name: required after trimming whitespace
  - Email: required, trimmed and lowercased before saving, and must look like an email address (`something@domain.tld`)
  - Password: at least 8 characters; do not trim or alter it
- Show one clear error message at a time using the existing `error` variable and `.auth-error` block
- Rely on the `UNIQUE` constraint to detect duplicate emails; do not use a separate "does this email exist" query, which leaves a race condition
- Tests must never touch `expense_tracker.db`. `app.py` runs `init_db()` and `seed_db()` on import, so point `database.db.DB_PATH` at a temporary file before importing `app`
- Out of scope: `POST /login`, sessions, `secret_key`, logging the user in after registration, email verification, CSRF protection and password reset. The sign-in form will still return 405 when submitted until Step 3

## Definition of done
- [ ] `GET /register` still displays the form with no error message
- [ ] Submitting a valid name, email and password redirects to `/login`, which shows the success message
- [ ] Visiting `/login` directly shows no success message
- [ ] The new user appears in the `users` table with a hashed `password_hash`, not the plain password
- [ ] Submitting a blank or whitespace-only name shows an error and creates no user
- [ ] Submitting a blank or malformed email shows an error and creates no user
- [ ] Submitting a password shorter than 8 characters shows an error and creates no user
- [ ] Registering with `demo@spendly.com` shows an "already registered" error and creates no user
- [ ] Registering with `DEMO@Spendly.com` is rejected as the same duplicate
- [ ] After any error, name and email stay filled in and the password field is empty
- [ ] A name such as `<script>alert(1)</script>` is displayed as text after an error, not executed
- [ ] The demo user and its 8 sample expenses are unchanged
- [ ] `pytest` passes and leaves `expense_tracker.db` unmodified
