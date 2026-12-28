import os
import re
import secrets
from datetime import date, datetime

from flask import Flask, g, redirect, render_template, request, session, url_for

from database.db import (
    authenticate_user,
    create_user,
    get_category_totals,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_id,
    init_db,
    seed_db,
)

# something@domain.tld, with no whitespace and no empty domain parts
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
MIN_PASSWORD_LENGTH = 8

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
# Profile: user card                                                  #
# ------------------------------------------------------------------ #

def build_user_card(user):
    """Return the name, email, initials and joining month for the user card."""
    words = user["name"].split()
    initials = words[0][0] + (words[-1][0] if len(words) > 1 else "")
    return {
        "name": user["name"],
        "email": user["email"],
        "initials": initials.upper(),
        "member_since": datetime.fromisoformat(user["created_at"]).strftime("%B %Y"),
    }


# ------------------------------------------------------------------ #
# Profile: transaction history                                        #
# ------------------------------------------------------------------ #

def build_transaction_history(user_id):
    """Return the user's newest expenses, with a dash for each missing description."""
    return [
        {
            "date": date.fromisoformat(expense["date"]),
            "description": (expense["description"] or "").strip() or "—",
            "category": expense["category"],
            "amount": expense["amount"],
        }
        for expense in get_recent_expenses(user_id)
    ]


# ------------------------------------------------------------------ #
# Profile: summary                                                    #
# ------------------------------------------------------------------ #

def build_summary(user_id):
    """Return the total spent and number of expenses for the summary."""
    summary = get_expense_summary(user_id)
    return {"total": summary["total"], "expense_count": summary["expense_count"]}


# ------------------------------------------------------------------ #
# Profile: category breakdown                                         #
# ------------------------------------------------------------------ #

def build_category_breakdown(user_id):
    """Return each category's name, amount and whole-number percent, largest first."""
    categories = [
        {"name": row["name"], "amount": row["amount"], "percent": 0}
        for row in get_category_totals(user_id)
    ]
    total = sum(category["amount"] for category in categories)
    if total <= 0:
        return categories

    for category in categories:
        category["percent"] = round(category["amount"] / total * 100)
    # Rounding can leave the sum slightly off 100, so the largest takes the difference.
    categories[0]["percent"] += 100 - sum(category["percent"] for category in categories)
    return categories


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("profile"))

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
        return redirect(url_for("profile"))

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
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    if g.user is None:
        return redirect(url_for("login"))

    user_id = g.user["id"]
    return render_template(
        "profile.html",
        user=build_user_card(g.user),
        transactions=build_transaction_history(user_id),
        summary=build_summary(user_id),
        categories=build_category_breakdown(user_id),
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
