import logging
import os
import gspread

from oauth2client.service_account import ServiceAccountCredentials
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

from datetime import datetime, timedelta


# =========================
# CONFIG
# =========================

BOT_TOKEN = os.getenv("BOT_TOKEN")

PORT = int(os.environ.get("PORT", 8000))
WEBHOOK_URL = os.getenv("WEBHOOK_URL")

BOOKING_TOPIC = 2
CHAT_TOPIC = 5


# =========================
# GOOGLE SHEETS
# =========================

scope = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive"
]

creds = ServiceAccountCredentials.from_json_keyfile_name(
    "credentials.json",
    scope
)

client = gspread.authorize(creds)

spreadsheet = client.open("REAL_ESTATE_DB")

sheet_data = spreadsheet.worksheet("DATA")
sheet_users = spreadsheet.worksheet("USERS")
sheet_bookings = spreadsheet.worksheet("BOOKINGS")


# =========================
# HELPER
# =========================

def get_username(update):

    username = update.effective_user.username

    if username:
        return f"@{username}"

    return update.effective_user.first_name


def log_booking(can, sales, action):

    sheet_bookings.append_row([
        can,
        sales,
        action,
        datetime.now().strftime("%Y-%m-%d %H:%M")
    ])


def load_data():
    return sheet_data.get_all_records()


# =========================
# START
# =========================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    telegram_id = update.effective_user.id
    username = get_username(update)

    sheet_users.append_row([
        telegram_id,
        username,
        "sales",
        datetime.now().strftime("%Y-%m-%d %H:%M")
    ])

    msg = """
🤖 Victory Real Estate Bot

Commands:

/check B2-1201 → kiểm tra căn
/booking B2-1201 → giữ căn
/release B2-1201 → huỷ giữ căn
/giohang → dashboard giỏ hàng
/top → bảng xếp hạng sales
/project → thống kê dự án
"""

    await update.message.reply_text(msg)


# =========================
# CHECK CAN
# =========================

async def check_can(update: Update, context: ContextTypes.DEFAULT_TYPE):

    args = context.args

    if not args:
        await update.message.reply_text("Ví dụ: /check B2-1201")
        return

    can = args[0].upper()

    data = load_data()

    for row in data:

        if row["CAN"].upper() == can:

            status = row.get("STATUS") or "AVAILABLE"
            sales = row.get("SALES") or ""
            link_ptg = row.get("LINK_PTG") or ""

            msg = f"""
🏠 CĂN {can}

Block: {row['BLOCK']}
Project: {row['PROJECT']}
Giá: {row['GIA']}

Status: {status}
Sales: {sales if sales else "—"}

📂 PTG: {link_ptg if link_ptg else "Chưa có"}
"""

            await update.message.reply_text(msg)

            return

    await update.message.reply_text("❌ Không tìm thấy căn")


# =========================
# BOOKING
# =========================

async def booking(update: Update, context: ContextTypes.DEFAULT_TYPE):

    args = context.args

    if not args:
        await update.message.reply_text("Ví dụ: /booking B2-1201")
        return

    can = args[0].upper()

    sales_name = get_username(update)

    data = load_data()

    for i, row in enumerate(data):

        if row["CAN"].upper() == can:

            status = row.get("STATUS", "")

            if status == "HOLDING":
                await update.message.reply_text("❌ Căn đã được giữ bởi " + row["SALES"])
                return

            row_index = i + 2

            lock_time = datetime.now()
            lock_expire = lock_time + timedelta(minutes=30)

            sheet_data.batch_update([
                {
                    "range": f"D{row_index}:H{row_index}",
                    "values": [[
                        "HOLDING",
                        sales_name,
                        "",
                        lock_time.strftime("%Y-%m-%d %H:%M"),
                        lock_expire.strftime("%Y-%m-%d %H:%M")
                    ]]
                }
            ])

            log_booking(can, sales_name, "BOOK")

            await update.message.reply_text(f"✅ Bạn đã giữ căn {can}")

            return

    await update.message.reply_text("❌ Không tìm thấy căn")


# =========================
# RELEASE
# =========================

async def release(update: Update, context: ContextTypes.DEFAULT_TYPE):

    args = context.args

    if not args:
        await update.message.reply_text("Ví dụ: /release B2-1201")
        return

    can = args[0].upper()

    sales_name = get_username(update)

    data = load_data()

    for i, row in enumerate(data):

        if row["CAN"].upper() == can:

            row_index = i + 2

            sheet_data.batch_update([
                {
                    "range": f"D{row_index}:H{row_index}",
                    "values": [["", "", "", "", ""]]
                }
            ])

            log_booking(can, sales_name, "RELEASE")

            await update.message.reply_text(f"🔓 Đã huỷ giữ căn {can}")

            return


# =========================
# DASHBOARD
# =========================

async def dashboard(update: Update, context: ContextTypes.DEFAULT_TYPE):

    data = load_data()

    total = len(data)
    available = 0
    holding = 0
    sold = 0

    for row in data:

        status = row.get("STATUS", "AVAILABLE")

        if status == "AVAILABLE":
            available += 1

        elif status == "HOLDING":
            holding += 1

        elif status == "SOLD":
            sold += 1

    msg = f"""
📊 DASHBOARD

Total căn: {total}

🟢 Available: {available}
🟡 Holding: {holding}
🔴 Sold: {sold}
"""

    await update.message.reply_text(msg)


# =========================
# LEADERBOARD
# =========================

async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):

    data = load_data()

    sales = {}

    for row in data:

        s = row.get("SALES")

        if s:
            sales[s] = sales.get(s, 0) + 1

    sorted_sales = sorted(sales.items(), key=lambda x: x[1], reverse=True)

    text = "🏆 TOP SALES\n\n"

    for i, (k, v) in enumerate(sorted_sales[:10]):
        text += f"{i+1}. {k} — {v} căn\n"

    await update.message.reply_text(text)


# =========================
# PROJECT STATS
# =========================

async def project_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):

    data = load_data()

    stats = {}

    for row in data:

        project = row.get("PROJECT", "Unknown")
        status = row.get("STATUS", "AVAILABLE")

        if project not in stats:
            stats[project] = {"AVAILABLE": 0, "HOLDING": 0, "SOLD": 0}

        stats[project][status] += 1

    text = "📊 THỐNG KÊ DỰ ÁN\n\n"

    for p, v in stats.items():

        text += f"""{p}

🟢 Available: {v['AVAILABLE']}
🟡 Holding: {v['HOLDING']}
🔴 Sold: {v['SOLD']}

"""

    await update.message.reply_text(text)


# =========================
# AUTO DELETE
# =========================

async def auto_delete(update: Update, context: ContextTypes.DEFAULT_TYPE):

    msg = update.message

    if msg is None:
        return

    thread_id = msg.message_thread_id

    if thread_id is None:
        return

    if thread_id != CHAT_TOPIC:

        if not msg.text.startswith("/booking"):

            try:
                await msg.delete()
            except:
                pass


# =========================
# MAIN
# =========================

logging.basicConfig(level=logging.INFO)

app = ApplicationBuilder().token(BOT_TOKEN).build()

app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("check", check_can))
app.add_handler(CommandHandler("booking", booking))
app.add_handler(CommandHandler("release", release))
app.add_handler(CommandHandler("giohang", dashboard))
app.add_handler(CommandHandler("top", leaderboard))
app.add_handler(CommandHandler("project", project_stats))

app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), auto_delete))


print("BOT RUNNING WITH WEBHOOK...")

app.run_webhook(
    listen="0.0.0.0",
    port=PORT,
    webhook_url=WEBHOOK_URL
)