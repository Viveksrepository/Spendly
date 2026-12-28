# Spec: Login and Logout

## Overview
Let registered users sign in and out. `GET /login` already renders a form, but submitting it fails with a 405 because no `POST` handler exists, and `/logout` is a stub that returns a plain string. This step checks the submitted email and password against the `users` table, remembers the signed-in user in Flask's signed session cookie, and clears that session on logout. The navbar changes to show who is signed in. It follows registration because it needs real accounts, and it comes before the profile and expense steps because they all need to know which user is making the request.

## Depends on
- Step 1 — Database setup (`users` table, `get_db()`, seeded demo user)
- Step 2 — Registration (`create_user()`, hashed passwords, lowercased emails, `/login?registered=1` message)

## Routes
- `GET /login` — render the sign-in form (already implemented) — public
- `POST /login` — check credentials, start the session, redirect to the landing page — public
- `GET /logout` — clear the session, redirect to the landing page (replaces the stub) — public; harmless when already signed out

| Request | Response |
|---|---|
| `POST /login`, correct credentials | 302 redirect to `url_for('landing')` |
| `POST /login`, blank email or password | Re-render `login.html` with "Please enter your email and password.", status 400 |
| `POST /login`, unknown email or wrong password | Re-render `login.html` with "Incorrect email or password.", status 401 |
| `GET /logout`, signed in or not | 302 redirect to `url_for('landing')` |
| `GET` or `POST` to `/login` or `/register` while signed in | 302 redirect to `url_for('landing')` |

Sign-in goes to the landing page because `/profile` is still a stub. Step 4 can change the destination to the profile page.

## Database changes
No database changes. The existing `users` table in `database/db.py` already has everything needed.

Two new helpers are needed in `database/db.py`:

- `authenticate_user(email, password)` — looks up the user by email and checks the password with `check_password_hash`. Returns the user's `id`, or `None` if the email is unknown or the password is wrong.
- `get_user_by_id(user_id)` — returns the user's `id`, `name` and `email`, or `None` if there is no such user. Does not select `password_hash`.

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html`
    - Refill `email` after an error; never refill the password
  - `templates/base.html`
    - Signed out: show "Sign in" and "Get started", as now
    - Signed in: show the user's name and a "Sign out" link to `url_for('logout')`
  - `templates/landing.html`
    - Signed in: hide the "Start tracking free" and "Sign in" hero buttons and the "Ready to take control?" section, since they lead to pages that would redirect straight back. Keep "See how it works"

## Files to change
- `app.py` — secret key and cookie settings, load the current user before each request, `POST /login`, real `/logout`, redirect signed-in users away from `/login` and `/register`
- `database/db.py` — add `authenticate_user()` and `get_user_by_id()`
- `templates/login.html` — changes listed above
- `templates/base.html` — changes listed above
- `templates/landing.html` — changes listed above
- `static/css/style.css` — add a `.nav-user` style for the name in the navbar
- `CLAUDE.md` — update the `/login` and `/logout` rows in the routes table, and add the new helpers to the `db.py` line in the architecture section

## Files to create
- `tests/test_login_logout.py` — tests for the cases in the definition of done

## New dependencies
No new dependencies. Use Flask's built-in `session` and `g`, and `werkzeug.security`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug; verify with `check_password_hash`, never by comparing strings
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- Use `url_for()` for every internal link, form action and redirect
- All SQL stays in `database/db.py`; routes must not import `sqlite3` or open a connection
- Secret key:
  - Read it from the `SECRET_KEY` environment variable
  - If unset, generate a random one at startup with `secrets.token_hex(32)`. Sessions then end whenever the server restarts, including debug reloads
  - Never commit a fixed fallback key: anyone who reads it could forge a session for any user
- Session:
  - Store only `user_id`; never the name, email or password hash, because the cookie is signed but not encrypted
  - Call `session.clear()` before setting `user_id` on sign-in, and again on logout
  - Set `SESSION_COOKIE_SAMESITE = "Lax"`; Flask already sets `HttpOnly`
- Current user:
  - Load it in one `before_request` function and store it in `g.user` for routes and templates
  - Always assign `g.user`, using `None` when signed out
  - Only query the database when the session contains a `user_id`
  - If that user no longer exists, clear the session and treat the visitor as signed out
- Input handling:
  - Trim and lowercase the email, matching how registration stores it
  - Do not trim or alter the password
  - Do not apply the 8-character minimum at sign-in: the demo password `demo123` has 7 characters
- Use the same error message and status for an unknown email and a wrong password
- On screens up to 600px wide, `style.css` hides every navbar link except `.nav-cta`. Give "Sign out" the `.nav-cta` class so it stays reachable on phones
- A long name must be truncated in the navbar rather than breaking the layout
- Move `/logout` out of the "Placeholder routes" section of `app.py`; leave the other stubs unchanged
- Tests must never touch `expense_tracker.db`; use the existing fixtures in `tests/conftest.py`
- Out of scope: a `login_required` decorator and `next` redirects (nothing needs protecting until Step 4), "remember me", password reset, rate limiting and CSRF tokens

## Definition of done
- [ ] Signing in as `demo@spendly.com` with `demo123` redirects to the landing page, and the navbar shows "Demo User" and "Sign out"
- [ ] Signing in as `  DEMO@Spendly.com ` (extra spaces, mixed case) also works
- [ ] A newly registered user can sign in with the password they chose
- [ ] A wrong password shows "Incorrect email or password." and does not sign the user in
- [ ] An unknown email shows exactly the same message and status as a wrong password
- [ ] A blank email or password, submitted without browser validation, shows "Please enter your email and password."
- [ ] After any error, the email stays filled in and the password field is empty
- [ ] An email such as `"><script>alert(1)</script>` is displayed as text after an error, not executed
- [ ] The user stays signed in when moving between the landing, terms and privacy pages
- [ ] Clicking "Sign out" redirects to the landing page, and the navbar shows "Sign in" and "Get started" again
- [ ] Visiting `/logout` while signed out redirects to the landing page without an error
- [ ] Visiting `/login` or `/register` while signed in redirects to the landing page
- [ ] While signed in, the landing page shows no sign-in or registration buttons
- [ ] If a signed-in user's row is deleted from `users`, the next page loads normally and shows them as signed out
- [ ] The session contains `user_id` and no other user details
- [ ] At a 375px-wide window, "Sign out" is visible and the navbar does not overflow, even with a long name
- [ ] The "Account created. Please sign in." message still appears after registration
- [ ] `pytest` passes, including the existing registration tests, and leaves `expense_tracker.db` unmodified
