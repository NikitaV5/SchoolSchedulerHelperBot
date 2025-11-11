#!/usr/bin/env python3
import os
import sqlite3
import logging
from datetime import datetime, timedelta, date
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, ContextTypes, filters

TOKEN = "8540059114:AAFULbs6PP90fBiyzdRekL3DVmflMj3hkdg"
DB_PATH = "duty_bot.db"
DEFAULT_SCHEDULE_DAYS = 30

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
    CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL
    )
    """)
    cur.execute("""
    CREATE TABLE IF NOT EXISTS schedule (
        day TEXT PRIMARY KEY,
        student_id INTEGER,
        FOREIGN KEY(student_id) REFERENCES students(id)
    )
    """)
    conn.commit()
    conn.close()

def db_execute(query, params=(), fetch=False):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(query, params)
    data = cur.fetchall() if fetch else None
    conn.commit()
    conn.close()
    return data

def main_menu():
    keyboard = [
        ["➕ Add Student", "❌ Remove Student"],
        ["📋 List Students", "🗓 Create Schedule"],
        ["👀 Show Schedule"],
        ["📅 Who's on duty today", "🔍 Who's on duty on..."]
    ]
    return ReplyKeyboardMarkup(keyboard, resize_keyboard=True)

def daterange(start_date, end_date):
    for n in range(int((end_date - start_date).days) + 1):
        yield start_date + timedelta(n)

def is_weekday(d: date):
    return d.weekday() < 5

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Welcome! Choose an action:", reply_markup=main_menu())

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()
    action = context.user_data.get('action')

    if action:
        if action == 'add_student':
            db_execute("INSERT OR IGNORE INTO students (name) VALUES (?)", (text,))
            await update.message.reply_text(f"✅ Added: {text}", reply_markup=main_menu())

        elif action == 'remove_student':
            db_execute("DELETE FROM students WHERE name = ?", (text,))
            await update.message.reply_text(f"🗑 Removed: {text}", reply_markup=main_menu())

        elif action == 'create_schedule':
            try:
                start_date = datetime.strptime(text, "%Y-%m-%d").date()
                if start_date < date.today():
                    start_date = date.today()
                await create_schedule_from_date(update, start_date)
            except ValueError:
                await update.message.reply_text("Invalid date format. Use YYYY-MM-DD.")
        context.user_data['action'] = None
        return

    if text == "➕ Add Student":
        await update.message.reply_text("Enter the student's name:", reply_markup=ReplyKeyboardRemove())
        context.user_data['action'] = 'add_student'

    elif text == "❌ Remove Student":
        await update.message.reply_text("Enter the student's name to remove:", reply_markup=ReplyKeyboardRemove())
        context.user_data['action'] = 'remove_student'

    elif text == "📋 List Students":
        rows = db_execute("SELECT name FROM students ORDER BY id", fetch=True)
        msg = "\n".join(r[0] for r in rows) if rows else "No students yet."
        await update.message.reply_text(msg, reply_markup=main_menu())

    elif text == "🗓 Create Schedule":
        await update.message.reply_text("Enter start date (YYYY-MM-DD):", reply_markup=ReplyKeyboardRemove())
        context.user_data['action'] = 'create_schedule'

    elif text == "👀 Show Schedule":
        await show_schedule(update, context)

    elif text == "📅 Who's on duty today":
        await show_today(update, context)

    elif text == "🔍 Who's on duty on...":
        days_keyboard = [["Monday", "Tuesday"], ["Wednesday", "Thursday"], ["Friday"], ["🏠 Main Menu"]]
        await update.message.reply_text("Choose a day:", reply_markup=ReplyKeyboardMarkup(days_keyboard, resize_keyboard=True))

    elif text in ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]:
        await show_specific_day(update, context, text.lower())

    elif text == "🏠 Main Menu":
        await update.message.reply_text("Main menu:", reply_markup=main_menu())

    else:
        await update.message.reply_text("Please use the menu buttons.", reply_markup=main_menu())

async def create_schedule_from_date(update: Update, start_date):
    students = db_execute("SELECT id, name FROM students ORDER BY id", fetch=True)
    if not students:
        await update.message.reply_text("No students found. Add some first.", reply_markup=main_menu())
        return

    student_ids = [s[0] for s in students]
    chosen_days = []
    d = start_date
    while len(chosen_days) < DEFAULT_SCHEDULE_DAYS:
        if is_weekday(d):
            chosen_days.append(d)
        d += timedelta(days=1)

    assignments = [(d.isoformat(), student_ids[i % len(student_ids)]) for i, d in enumerate(chosen_days)]
    for day_str, sid in assignments:
        db_execute("INSERT OR REPLACE INTO schedule (day, student_id) VALUES (?, ?)", (day_str, sid))

    await update.message.reply_text(
        f"📅 Schedule created for {len(assignments)} weekdays starting {start_date}.",
        reply_markup=main_menu()
    )

async def show_today(update: Update, context: ContextTypes.DEFAULT_TYPE):
    today = date.today().isoformat()
    row = db_execute("SELECT s.name FROM schedule sc LEFT JOIN students s ON sc.student_id = s.id WHERE sc.day = ?", (today,), fetch=True)
    msg = f"👩‍🏫 Today: {row[0][0]}" if row else "No duty assigned today."
    await update.message.reply_text(msg, reply_markup=main_menu())

async def show_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    rows = db_execute("""
        SELECT sc.day, s.name
        FROM schedule sc
        LEFT JOIN students s ON sc.student_id = s.id
        ORDER BY sc.day
    """, fetch=True)
    msg = "\n".join([f"{r[0]} — {r[1]}" for r in rows]) if rows else "No schedule found."
    await update.message.reply_text(msg, reply_markup=main_menu())

async def show_specific_day(update: Update, context: ContextTypes.DEFAULT_TYPE, day_name: str):
    weekday_index = ["monday", "tuesday", "wednesday", "thursday", "friday"].index(day_name)
    today = date.today()
    days_ahead = (weekday_index - today.weekday()) % 7
    target_date = today + timedelta(days=days_ahead)
    row = db_execute("SELECT s.name FROM schedule sc LEFT JOIN students s ON sc.student_id = s.id WHERE sc.day = ?", (target_date.isoformat(),), fetch=True)
    msg = f"🗓 On {day_name.capitalize()} ({target_date}) duty: {row[0][0]}" if row else f"No duty for {day_name.capitalize()}."
    await update.message.reply_text(msg, reply_markup=main_menu())

def main():
    init_db()
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))
    print("🤖 Duty bot started!")
    app.run_polling()

if __name__ == "__main__":
    main()
