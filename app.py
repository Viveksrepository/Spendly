import os
import re
import secrets
from datetime import date, datetime

from flask import Flask, g, redirect, render_template, request, session, url_for

from database.db import (
    authenticate_user,
    create_user,
    get_user_by_id,
    init_db,
    seed_db,
)

# something@domain.tld, with no whitespace and no empty domain parts
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
MIN_PASSWORD_LENGTH = 8

# TEMPORARY: sample figures (in ₹) for the profile page.
# Delete this once the page shows the user's real expenses.
SAMPLE_PROFILE = {
    "total": 6128.00,
    "expense_count": 8,
    # Largest first: the page shows the first one as the top category.
    "categories": [
        {"name": "Shopping", "amount": 1899.00},
        {"name": "Bills", "amount": 1450.00},
        {"name": "Food", "amount": 1230.00},
        {"name": "Health", "amount": 620.00},
        {"name": "Entertainment", "amount": 499.00},
        {"name": "Other", "amount": 250.00},
        {"name": "Transport", "amount": 180.00},
    ],
    # The newest five, newest first
    "recent": [
        {
            "date": date(2026, 12, 27),
            "description": "Dinner with friends",
            "category": "Food",
            "amount": 780.00,
        },
        {
            "date": date(2026, 12, 23),
            "description": "Gift wrapping",
            "category": "Other",
            "amount": 250.00,
        },
        {
            "date": date(2026, 12, 19),
            "description": "Running shoes",
            "category": "Shopping",
            "amount": 1899.00,
        },
        {
            "date": date(2026, 12, 15),
            "description": "Movie tickets",
            "category": "Entertainment",
            "amount": 499.00,
        },
        {
            "date": date(2026, 12, 11),
            "description": "Pharmacy",
            "category": "Health",
            "amount": 620.00,
        },
    ],
}

app = Flask(__name__)
# Without SECRET_KEY, sessions end whenever the server restarts.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

with app.app_context():
    init_db()
    seed_db()


def validate_registration(name, email, password):
    """Return the first error message, or None if the input is valid."""
    if not name:
        return "Please enter your name."
    if not EMAIL_PATTERN.fullmatch(email):
        return "Please enter a valid email address."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    return None


def format_member_since(created_at):
    """Return a month such as "December 2026", or None if created_at is missing."""
    if not created_at:
        return None
    return datetime.fromisoformat(created_at).strftime("%B %Y")


@app.before_request
def load_current_user():
    """Set g.user to the signed-in user, or None."""
    g.user = None
    if "user_id" not in session:
        return
    g.user = get_user_by_id(session["user_id"])
    if g.user is None:
        session.clear()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error:
        return render_template("register.html", error=error, name=name, email=email), 400

    if create_user(name, email, password) is None:
        error = "That email is already registered."
        return render_template("register.html", error=error, name=name, email=email), 409

    return redirect(url_for("login", registered=1))


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("landing"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    if not email or not password:
        error = "Please enter your email and password."
        return render_template("login.html", error=error, email=email), 400

    user_id = authenticate_user(email, password)
    if user_id is None:
        error = "Incorrect email or password."
        return render_template("login.html", error=error, email=email), 401

    session.clear()
    session["user_id"] = user_id
    return redirect(url_for("landing"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if not g.user:
        return redirect(url_for("login"))

    return render_template(
        "profile.html",
        member_since=format_member_since(g.user["created_at"]),
        sample=SAMPLE_PROFILE,
    )


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #

@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
