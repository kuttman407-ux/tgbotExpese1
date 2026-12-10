import sqlite3
import asyncio
from datetime import datetime
from zoneinfo import ZoneInfo
import logging
import time
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

def get_current_time() -> datetime:
    """Возвращает текущую дату и время в часовом поясе Бишкека (Asia/Bishkek)."""
    return datetime.now(ZoneInfo("Asia/Bishkek"))

def _init_db_sync(db_name: str) -> None:
    """Инициализация базы данных: создание таблицы и оптимизация под многопользовательский режим."""
    try:
        with sqlite3.connect(db_name, timeout=10.0) as conn:
            cursor = conn.cursor()
            # Включение режимов WAL и busy_timeout для предотвращения блокировок БД несколькими пользователями
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            info = cursor.execute("PRAGMA table_info(expenses)").fetchall()
            legacy = any(row[1] == "amount" and row[2].upper() == "REAL" for row in info)
            if legacy:
                backup_path = str(Path(db_name).with_suffix(".before_integer.db"))
                if Path(backup_path).exists():
                    raise RuntimeError("Резервная копия уже существует; проверьте её перед миграцией.")
                with sqlite3.connect(backup_path) as backup:
                    conn.backup(backup)
                cursor.execute("BEGIN IMMEDIATE")
                cursor.execute("ALTER TABLE expenses RENAME TO expenses_old")
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS expenses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    amount INTEGER NOT NULL CHECK (amount BETWEEN 1 AND 100000000000),
                    category TEXT NOT NULL,
                    date TEXT NOT NULL
                )
            """)
            if legacy:
                rows = cursor.execute("SELECT id, user_id, amount, category, date FROM expenses_old").fetchall()
                converted = [(i, u, int((Decimal(str(a)) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP)), c, d) for i, u, a, c, d in rows]
                cursor.executemany("INSERT INTO expenses (id, user_id, amount, category, date) VALUES (?, ?, ?, ?, ?)", converted)
                cursor.execute("DROP TABLE expenses_old")
            conn.commit()
    except sqlite3.Error as e:
        logging.error(f"⚠️ Ошибка СУБД SQLite при инициализации базы данных: {e}")
        raise

async def init_db(db_name: str) -> None:
    await asyncio.to_thread(_init_db_sync, db_name)

def _add_expense_sync(db_name: str, user_id: int, amount: int, category: str) -> bool:
    """Синхронное сохранение транзакции с перехватом исключений SQLite."""
    now_str = get_current_time().strftime("%Y-%m-%d %H:%M:%S")
    try:
        with sqlite3.connect(db_name, timeout=10.0) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT INTO expenses (user_id, amount, category, date) VALUES (?, ?, ?, ?)",
                (user_id, amount, category, now_str)
            )
            conn.commit()
            return True
    except sqlite3.Error as e:
        logging.error(f"⚠️ Ошибка СУБД SQLite при добавлении расхода user_id={user_id}: {e}")
        return False

async def add_expense(db_name: str, user_id: int, amount: int, category: str) -> bool:
    t_start = time.perf_counter()
    result = await asyncio.to_thread(_add_expense_sync, db_name, user_id, amount, category)
    t_end = time.perf_counter()
    delta_t = t_end - t_start
    logging.info(f"[DB PERF] add_expense выполнена за {delta_t:.4f} сек")
    return result

def _get_today_expenses_sync(db_name: str, user_id: int) -> tuple[int, list[tuple[str, int]]]:
    """Расчёт и детализация расходов за текущие сутки (Bishkek Time)."""
    today_str = get_current_time().strftime("%Y-%m-%d") + "%"
    try:
        with sqlite3.connect(db_name, timeout=10.0) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date LIKE ?",
                (user_id, today_str)
            )
            total_row = cursor.fetchone()
            total_amount = total_row[0] if (total_row and total_row[0] is not None) else 0

            cursor.execute(
                """
                SELECT category, SUM(amount) 
                FROM expenses 
                WHERE user_id = ? AND date LIKE ? 
                GROUP BY category 
                ORDER BY SUM(amount) DESC
                """,
                (user_id, today_str)
            )
            categories = cursor.fetchall()
            return total_amount, categories
    except sqlite3.Error as e:
        logging.error(f"⚠️ Ошибка СУБД SQLite при получении суточных расходов user_id={user_id}: {e}")
        return 0, []

async def get_today_expenses(db_name: str, user_id: int) -> tuple[int, list[tuple[str, int]]]:
    return await asyncio.to_thread(_get_today_expenses_sync, db_name, user_id)

def _get_month_expenses_sync(db_name: str, user_id: int) -> tuple[int, list[tuple[str, int]]]:
    """Расчёт и детализация расходов за текущий календарный месяц (Bishkek Time)."""
    month_str = get_current_time().strftime("%Y-%m") + "%"
    try:
        with sqlite3.connect(db_name, timeout=10.0) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT SUM(amount) FROM expenses WHERE user_id = ? AND date LIKE ?",
                (user_id, month_str)
            )
            total_row = cursor.fetchone()
            total_amount = total_row[0] if (total_row and total_row[0] is not None) else 0

            cursor.execute(
                """
                SELECT category, SUM(amount) 
                FROM expenses 
                WHERE user_id = ? AND date LIKE ? 
                GROUP BY category 
                ORDER BY SUM(amount) DESC
                """,
                (user_id, month_str)
            )
            categories = cursor.fetchall()
            return total_amount, categories
    except sqlite3.Error as e:
        logging.error(f"⚠️ Ошибка СУБД SQLite при получении помесячных расходов user_id={user_id}: {e}")
        return 0, []

async def get_month_expenses(db_name: str, user_id: int) -> tuple[int, list[tuple[str, int]]]:
    return await asyncio.to_thread(_get_month_expenses_sync, db_name, user_id)

def _delete_last_expense_sync(db_name: str, user_id: int) -> bool:
    """Удаление последней финансовой записи конкретного пользователя."""
    try:
        with sqlite3.connect(db_name, timeout=10.0) as conn:
            cursor = conn.cursor()
            cursor.execute("BEGIN IMMEDIATE")
            cursor.execute(
                "SELECT id FROM expenses WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,)
            )
            row = cursor.fetchone()
            if not row:
                return False
            last_id = row[0]
            cursor.execute("DELETE FROM expenses WHERE id = ? AND user_id = ?", (last_id, user_id))
            conn.commit()
            return True
    except sqlite3.Error as e:
        logging.error(f"⚠️ Ошибка СУБД SQLite при удалении последнего расхода user_id={user_id}: {e}")
        return False

async def delete_last_expense(db_name: str, user_id: int) -> bool:
    return await asyncio.to_thread(_delete_last_expense_sync, db_name, user_id)


def backup_db(db_name: str, target: str) -> None:
    """Согласованная резервная копия SQLite, включая данные WAL."""
    if not Path(db_name).is_file() or Path(db_name).resolve() == Path(target).resolve():
        raise ValueError("Укажите существующую БД и отдельный файл копии")
    with sqlite3.connect(db_name) as source, sqlite3.connect(target) as backup:
        source.backup(backup)
