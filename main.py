from fastmcp import FastMCP
import os
import sqlite3
from datetime import datetime
from typing import Optional

# ---------- PATHS ----------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "expense.db")
CATEGORIES_PATH = os.path.join(BASE_DIR, "categories.json")

mcp = FastMCP("ExpenseTracker")

# ---------- HELPERS ----------
def validate_date(date: str):
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("date must be in YYYY-MM-DD format")

def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

# ---------- INIT DB ----------
def init_db():
    with get_connection() as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT NOT NULL,
                amount REAL NOT NULL CHECK (amount > 0),
                category TEXT NOT NULL,
                subcategory TEXT DEFAULT '',
                note TEXT DEFAULT ''
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_date ON expenses(date)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_category ON expenses(category)")
        conn.commit()

init_db()

# ---------- ADD EXPENSE ----------
@mcp.tool()
def add_expense(
    date: str,
    amount: float,
    category: str,
    subcategory: str = "",
    note: str = ""
):
    validate_date(date)

    if amount <= 0:
        raise ValueError("amount must be positive")

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO expenses (date, amount, category, subcategory, note)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                date,
                amount,
                category.lower(),
                subcategory.lower(),
                note
            )
        )
        conn.commit()
        return {"status": "ok", "id": cur.lastrowid}

# ---------- LIST EXPENSES ----------
@mcp.tool()
def list_expenses(start_date: str, end_date: str):
    validate_date(start_date)
    validate_date(end_date)

    with get_connection() as conn:
        cur = conn.execute(
            """
            SELECT id, date, amount, category, subcategory, note
            FROM expenses
            WHERE date BETWEEN ? AND ?
            ORDER BY date ASC
            """,
            (start_date, end_date)
        )
        return [dict(row) for row in cur.fetchall()]

# ---------- UPDATE EXPENSE ----------
@mcp.tool()
def update_expense(
    expense_id: int,
    amount: Optional[float] = None,
    category: Optional[str] = None,
    subcategory: Optional[str] = None,
    note: Optional[str] = None
):
    fields = []
    params = []

    if amount is not None:
        if amount <= 0:
            raise ValueError("amount must be positive")
        fields.append("amount = ?")
        params.append(amount)

    if category is not None:
        fields.append("category = ?")
        params.append(category.lower())

    if subcategory is not None:
        fields.append("subcategory = ?")
        params.append(subcategory.lower())

    if note is not None:
        fields.append("note = ?")
        params.append(note)

    if not fields:
        return {"status": "noop"}

    params.append(expense_id)

    with get_connection() as conn:
        conn.execute(
            f"UPDATE expenses SET {', '.join(fields)} WHERE id = ?",
            params
        )
        conn.commit()

    return {"status": "updated", "id": expense_id}

# ---------- DELETE EXPENSE ----------
@mcp.tool()
def delete_expense(expense_id: int):
    with get_connection() as conn:
        conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        conn.commit()
    return {"status": "deleted", "id": expense_id}

# ---------- SUMMARIZE ----------
@mcp.tool()
def summarize(
    start_date: str,
    end_date: str,
    category: Optional[str] = None
):
    validate_date(start_date)
    validate_date(end_date)

    base_query = """
        FROM expenses
        WHERE date BETWEEN ? AND ?
    """
    params = [start_date, end_date]

    if category:
        base_query += " AND LOWER(category) = LOWER(?)"
        params.append(category)

    with get_connection() as conn:
        cur = conn.cursor()

        cur.execute(f"""
            SELECT category, SUM(amount) AS total
            {base_query}
            GROUP BY category
            ORDER BY total DESC
        """, params)
        breakdown = [dict(row) for row in cur.fetchall()]

        cur.execute(f"""
            SELECT SUM(amount) AS grand_total
            {base_query}
        """, params)
        total = cur.fetchone()["grand_total"] or 0

    return {
        "total": total,
        "breakdown": breakdown
    }

# ---------- CATEGORIES RESOURCE ----------
@mcp.resource("expense://categories", mime_type="application/json")
def categories():
    with open(CATEGORIES_PATH, "r", encoding="utf-8") as f:
        return f.read()

# ---------- RUN ----------
if __name__ == "__main__":
    mcp.run(
        transport="http",
        host="0.0.0.0",
        port=8000
    )
