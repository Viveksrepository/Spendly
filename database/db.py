import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"

# (day of month, amount in ₹, category, description)
# Days stay at 28 or below so they are valid in every month.
SAMPLE_EXPENSES = [
    (2, 450.00, "Food", "Groceries"),
    (5, 180.00, "Transport", "Metro card recharge"),
    (8, 1450.00, "Bills", "Electricity bill"),
    (11, 620.00, "Health", "Pharmacy"),
    (15, 499.00, "Entertainment", "Movie tickets"),
    (19, 1899.00, "Shopping", "Running shoes"),
    (23, 250.00, "Other", "Gift wrapping"),
    (27, 780.00, "Food", "Dinner with friends"),
]


def get_db():
    """Return a new SQLite connection. The caller must close it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create the tables if they do not exist."""
    # closing() closes the connection; the inner conn commits or rolls back.
    with closing(get_db()) as conn, conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                date TEXT NOT NULL,
                description TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """)


def create_user(name, email, password):
    """Insert a user and return its id, or None if the email is already taken.

    Inputs must already be validated, and the email lowercased: the UNIQUE
    constraint is case-sensitive.
    """
    password_hash = generate_password_hash(password)
    try:
        with closing(get_db()) as conn, conn:
            return conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, password_hash),
            ).lastrowid
    except sqlite3.IntegrityError:
        return None


def authenticate_user(email, password):
    """Return the user's id, or None if the email or password is wrong.

    The email must already be lowercased, as in create_user().
    """
    with closing(get_db()) as conn:
        user = conn.execute(
            "SELECT id, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        return None
    return user["id"]


def get_user_by_id(user_id):
    """Return the user's id, name, email and created_at, or None if not found."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()


# ------------------------------------------------------------------ #
# Profile: transaction history                                        #
# ------------------------------------------------------------------ #


def get_recent_expenses(user_id, limit=10, start_date=None, end_date=None):
    """Return the user's newest expenses, at most limit of them.

    Dates are inclusive YYYY-MM-DD text; None means no limit on that side.
    """
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ? "
            "AND date BETWEEN COALESCE(?, date) AND COALESCE(?, date) "
            "ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, start_date, end_date, limit),
        ).fetchall()


# ------------------------------------------------------------------ #
# Profile: summary                                                    #
# ------------------------------------------------------------------ #


def get_expense_summary(user_id, start_date=None, end_date=None):
    """Return the user's total spent and expense_count, both 0 without expenses.

    Dates are inclusive YYYY-MM-DD text; None means no limit on that side.
    """
    with closing(get_db()) as conn:
        # Unlike SUM, TOTAL returns 0.0 when there are no rows.
        return conn.execute(
            "SELECT ROUND(TOTAL(amount), 2) AS total, COUNT(*) AS expense_count "
            "FROM expenses WHERE user_id = ? "
            "AND date BETWEEN COALESCE(?, date) AND COALESCE(?, date)",
            (user_id, start_date, end_date),
        ).fetchone()


# ------------------------------------------------------------------ #
# Profile: category breakdown                                         #
# ------------------------------------------------------------------ #


def get_category_totals(user_id, start_date=None, end_date=None):
    """Return the name and total amount of each of the user's categories, largest first.

    Dates are inclusive YYYY-MM-DD text; None means no limit on that side.
    """
    with closing(get_db()) as conn:
        # "ORDER BY amount" sorts by the rounded total, not by expenses.amount.
        return conn.execute(
            "SELECT category AS name, ROUND(SUM(amount), 2) AS amount "
            "FROM expenses WHERE user_id = ? "
            "AND date BETWEEN COALESCE(?, date) AND COALESCE(?, date) "
            "GROUP BY category ORDER BY amount DESC, category",
            (user_id, start_date, end_date),
        ).fetchall()


# ------------------------------------------------------------------ #
# Add and edit expense                                                #
# ------------------------------------------------------------------ #


def create_expense(user_id, amount, category, expense_date, description=None):
    """Insert an expense and return its id.

    Inputs must already be validated, and the date must be YYYY-MM-DD text.
    """
    with closing(get_db()) as conn, conn:
        return conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            # SQLite cannot store a Decimal.
            (user_id, float(amount), category, expense_date, description),
        ).lastrowid


def get_expense(expense_id, user_id):
    """Return the expense's id, amount, category, date and description.

    Return None if the user has no such expense.
    """
    try:
        with closing(get_db()) as conn:
            return conn.execute(
                "SELECT id, amount, category, date, description FROM expenses "
                "WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            ).fetchone()
    except OverflowError:
        # The id is too large for SQLite, so no expense can have it.
        return None


def update_expense(
    expense_id, user_id, amount, category, expense_date, description=None
):
    """Update the expense and return True, or False if the user has no such expense.

    Inputs must already be validated, and the date must be YYYY-MM-DD text.
    """
    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
            "WHERE id = ? AND user_id = ?",
            # SQLite cannot store a Decimal.
            (float(amount), category, expense_date, description, expense_id, user_id),
        )
        # A matching row counts even if none of its values changed.
        return cursor.rowcount == 1


# ------------------------------------------------------------------ #
# Seed data                                                           #
# ------------------------------------------------------------------ #


def seed_db():
    """Insert a demo user and sample expenses, unless users already exist."""
    with closing(get_db()) as conn, conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", generate_password_hash("demo123")),
        ).lastrowid

        today = date.today()
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                (
                    user_id,
                    amount,
                    category,
                    today.replace(day=day).isoformat(),
                    description,
                )
                for day, amount, category, description in SAMPLE_EXPENSES
            ],
        )
