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
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.execute(
            """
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
            """
        )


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
                (user_id, amount, category, today.replace(day=day).isoformat(), description)
                for day, amount, category, description in SAMPLE_EXPENSES
            ],
        )
