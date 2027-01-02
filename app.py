import os
import re
import secrets
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import (
    Flask,
    abort,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from database.db import (
    authenticate_user,
    create_expense,
    create_user,
    get_category_totals,
    get_expense,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
)

# something@domain.tld, with no whitespace and no empty domain parts
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s.]+(\.[^@\s.]+)+")
MIN_PASSWORD_LENGTH = 8

EXPENSE_CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Entertainment",
    "Shopping",
    "Other",
]
MIN_AMOUNT = Decimal("0.01")
MAX_AMOUNT = Decimal("9999999.99")
MAX_DESCRIPTION_LENGTH = 100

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
# Profile: date filter                                                #
# ------------------------------------------------------------------ #


def parse_date_range(start_text, end_text):
    """Return the start date, end date and error message, each None if absent.

    Dates are returned as YYYY-MM-DD text, and both are None if there is an error.
    Inputs must already be trimmed.
    """
    try:
        # isoformat() because some Python versions also accept forms such as 20261201.
        start_date = date.fromisoformat(start_text).isoformat() if start_text else None
        end_date = date.fromisoformat(end_text).isoformat() if end_text else None
    except ValueError:
        return None, None, "Please enter valid dates."
    if start_date and end_date and start_date > end_date:
        return None, None, "The start date must be on or before the end date."
    return start_date, end_date, None


def build_date_presets(today, start_date, end_date, has_error=False):
    """Return each quick option's label and dates, and whether it is active.

    The option matching the given dates is active, or none if there was an error.
    """
    this_month_start = today.replace(day=1)
    this_month_end = today.replace(day=monthrange(today.year, today.month)[1])
    last_month_end = this_month_start - timedelta(days=1)
    last_month_start = last_month_end.replace(day=1)
    three_months_start = (last_month_start - timedelta(days=1)).replace(day=1)
    ranges = [
        ("All time", None, None),
        ("This month", this_month_start.isoformat(), this_month_end.isoformat()),
        ("Last month", last_month_start.isoformat(), last_month_end.isoformat()),
        ("Last 3 months", three_months_start.isoformat(), this_month_end.isoformat()),
    ]
    return [
        {
            "label": label,
            "start_date": start,
            "end_date": end,
            "active": not has_error and (start, end) == (start_date, end_date),
        }
        for label, start, end in ranges
    ]


# ------------------------------------------------------------------ #
# Profile: transaction history                                        #
# ------------------------------------------------------------------ #


def build_transaction_history(user_id, start_date=None, end_date=None):
    """Return the user's newest expenses, with a dash for each missing description.

    Only expenses within the date range count, if one is given.
    """
    return [
        {
            "id": expense["id"],
            "date": date.fromisoformat(expense["date"]),
            "description": (expense["description"] or "").strip() or "—",
            "category": expense["category"],
            "amount": expense["amount"],
        }
        for expense in get_recent_expenses(
            user_id, start_date=start_date, end_date=end_date
        )
    ]


# ------------------------------------------------------------------ #
# Profile: summary                                                    #
# ------------------------------------------------------------------ #


def build_summary(user_id, start_date=None, end_date=None):
    """Return the total spent and number of expenses for the summary.

    Only expenses within the date range count, if one is given.
    """
    summary = get_expense_summary(user_id, start_date, end_date)
    return {"total": summary["total"], "expense_count": summary["expense_count"]}


# ------------------------------------------------------------------ #
# Profile: category breakdown                                         #
# ------------------------------------------------------------------ #


def build_category_breakdown(user_id, start_date=None, end_date=None):
    """Return each category's name, amount and whole-number percent, largest first.

    Only expenses within the date range count, if one is given.
    """
    categories = [
        {"name": row["name"], "amount": row["amount"], "percent": 0}
        for row in get_category_totals(user_id, start_date, end_date)
    ]
    total = sum(category["amount"] for category in categories)
    if total <= 0:
        return categories

    for category in categories:
        category["percent"] = round(category["amount"] / total * 100)
    # Rounding can leave the sum slightly off 100, so the largest takes the difference.
    categories[0]["percent"] += 100 - sum(
        category["percent"] for category in categories
    )
    return categories


# ------------------------------------------------------------------ #
# Add and edit expense                                                #
# ------------------------------------------------------------------ #


def parse_amount(text):
    """Return the amount as a Decimal, or None if it is not allowed."""
    try:
        amount = Decimal(text)
    except InvalidOperation:
        return None
    # Decimal accepts nan and inf, and comparing nan raises an exception.
    if not amount.is_finite() or not MIN_AMOUNT <= amount <= MAX_AMOUNT:
        return None
    # Check the range first: round() raises an exception for huge numbers.
    return amount if amount == round(amount, 2) else None


def read_expense_form(submitted):
    """Return each expense field's trimmed text, empty if the field is missing."""
    return {
        field: submitted.get(field, "").strip()
        for field in ("amount", "category", "date", "description")
    }


def build_expense_form(expense):
    """Return a saved expense as the text to show in the form."""
    return {
        "amount": f"{expense['amount']:.2f}",
        "category": expense["category"],
        "date": expense["date"],
        "description": (expense["description"] or "").strip(),
    }


def parse_expense_form(form):
    """Return the values for create_expense() or update_expense(), and an error.

    One of the two is always None. Inputs must already be trimmed.
    """
    amount = parse_amount(form["amount"])
    if amount is None:
        return None, (
            f"Please enter an amount from ₹{MIN_AMOUNT} to ₹{MAX_AMOUNT:,}, "
            "with at most two decimal places."
        )
    if form["category"] not in EXPENSE_CATEGORIES:
        return None, "Please choose a category."
    try:
        # isoformat() because some Python versions also accept forms such as 20261201.
        expense_date = date.fromisoformat(form["date"]).isoformat()
    except ValueError:
        return None, "Please enter a valid date."
    if len(form["description"]) > MAX_DESCRIPTION_LENGTH:
        return None, f"Description must be at most {MAX_DESCRIPTION_LENGTH} characters."
    expense = {
        "amount": amount,
        "category": form["category"],
        "expense_date": expense_date,
        "description": form["description"] or None,
    }
    return expense, None


def render_edit_form(expense_id, form, error=None):
    """Return the edit page with the given form values, and the error if any."""
    return render_template(
        "edit_expense.html",
        categories=EXPENSE_CATEGORIES,
        expense_id=expense_id,
        form=form,
        error=error,
    )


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
        return (
            render_template("register.html", error=error, name=name, email=email),
            400,
        )

    if create_user(name, email, password) is None:
        error = "That email is already registered."
        return (
            render_template("register.html", error=error, name=name, email=email),
            409,
        )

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
    start_text = request.args.get("start_date", "").strip()
    end_text = request.args.get("end_date", "").strip()
    start_date, end_date, error = parse_date_range(start_text, end_text)

    page = render_template(
        "profile.html",
        user=build_user_card(g.user),
        date_presets=build_date_presets(
            date.today(), start_date, end_date, has_error=bool(error)
        ),
        start_value=start_text if error else start_date,
        end_value=end_text if error else end_date,
        filtered=bool(start_date or end_date),
        error=error,
        transactions=build_transaction_history(user_id, start_date, end_date),
        summary=build_summary(user_id, start_date, end_date),
        categories=build_category_breakdown(user_id, start_date, end_date),
    )
    return page, 400 if error else 200


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if g.user is None:
        return redirect(url_for("login"))

    # Flask also sends HEAD requests here, and only POST may save.
    if request.method != "POST":
        form = {"date": date.today().isoformat()}
        return render_template(
            "add_expense.html", categories=EXPENSE_CATEGORIES, form=form
        )

    form = read_expense_form(request.form)
    expense, error = parse_expense_form(form)
    if error:
        page = render_template(
            "add_expense.html", categories=EXPENSE_CATEGORIES, form=form, error=error
        )
        return page, 400

    create_expense(g.user["id"], **expense)
    return redirect(url_for("profile", added=1))


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if g.user is None:
        return redirect(url_for("login"))

    saved = get_expense(id, g.user["id"])
    if saved is None:
        abort(404)

    # Flask also sends HEAD requests here, and only POST may save.
    if request.method != "POST":
        return render_edit_form(id, build_expense_form(saved))

    form = read_expense_form(request.form)
    expense, error = parse_expense_form(form)
    if error:
        return render_edit_form(id, form, error), 400

    # The expense may have been deleted since it was fetched.
    if not update_expense(id, g.user["id"], **expense):
        abort(404)
    return redirect(url_for("profile", updated=1))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
