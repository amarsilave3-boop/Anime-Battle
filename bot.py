import os
import sqlite3
import random
import time
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

# ============== الإعدادات ==============
TOKEN = os.environ.get("BOT_TOKEN","9179072094:AAEgmIEr1HdCNS17-2U6lAbv1z9TP4CiQBM" )
DB_PATH = "game.db"

MAX_HEALTH = 100
HEAL_AMOUNT = 30
HEAL_COOLDOWN = 60 * 30       # نصف ساعة بين كل شفاء
RELOAD_COOLDOWN = 60 * 2      # دقيقتين لإعادة التعبئة
MAX_AMMO = 6
SHOOT_MIN_DAMAGE = 10
SHOOT_MAX_DAMAGE = 35
MISS_CHANCE = 0.2             # احتمال إخطاء الطلقة
KILL_REWARD = 20              # ذهب يكسبه القاتل

# ============== قاعدة البيانات ==============
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS players (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            health INTEGER DEFAULT 100,
            ammo INTEGER DEFAULT 6,
            gold INTEGER DEFAULT 0,
            kills INTEGER DEFAULT 0,
            deaths INTEGER DEFAULT 0,
            last_heal REAL DEFAULT 0,
            last_reload REAL DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def get_or_create_player(user_id, username):
    conn = get_db()
    row = conn.execute("SELECT * FROM players WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        conn.execute(
            "INSERT INTO players (user_id, username, health, ammo, gold, kills, deaths) "
            "VALUES (?, ?, ?, ?, 0, 0, 0)",
            (user_id, username, MAX_HEALTH, MAX_AMMO),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM players WHERE user_id = ?", (user_id,)).fetchone()
    else:
        # تحديث اسم المستخدم إن تغيّر
        conn.execute("UPDATE players SET username = ? WHERE user_id = ?", (username, user_id))
        conn.commit()
    conn.close()
    return row

def update_player(user_id, **fields):
    conn = get_db()
    set_clause = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [user_id]
    conn.execute(f"UPDATE players SET {set_clause} WHERE user_id = ?", values)
    conn.commit()
    conn.close()

# ============== أوامر البوت ==============

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    get_or_create_player(user.id, user.username or user.first_name)
    await update.message.reply_text(
        "🔫 أهلاً بك في لعبة إطلاق النار الجماعية!\n\n"
        "الأوامر المتاحة:\n"
        "/shoot (بالرد على رسالة شخص) — أطلق النار عليه\n"
        "/reload — أعد تعبئة الذخيرة\n"
        "/heal — اشفِ نفسك\n"
        "/stats — إحصائياتك\n"
        "/leaderboard — المتصدرون\n"
    )

async def shoot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    shooter = update.effective_user
    if not update.message.reply_to_message:
        await update.message.reply_text("⚠️ يجب الرد على رسالة الشخص الذي تريد إطلاق النار عليه.")
        return

    target_user = update.message.reply_to_message.from_user
    if target_user.id == shooter.id:
        await update.message.reply_text("🙃 لا يمكنك إطلاق النار على نفسك!")
        return
    if target_user.is_bot:
        await update.message.reply_text("🤖 لا يمكن إطلاق النار على بوت.")
        return

    shooter_row = get_or_create_player(shooter.id, shooter.username or shooter.first_name)
    target_row = get_or_create_player(target_user.id, target_user.username or target_user.first_name)

    if target_row["health"] <= 0:
        await update.message.reply_text(f"💀 {target_row['username']} ميت بالفعل! انتظر حتى يشفى نفسه.")
        return

    if shooter_row["ammo"] <= 0:
        await update.message.reply_text("🔧 ذخيرتك فارغة! استخدم /reload لإعادة التعبئة.")
        return

    # استهلاك طلقة
    update_player(shooter.id, ammo=shooter_row["ammo"] - 1)

    if random.random() < MISS_CHANCE:
        await update.message.reply_text(f"💨 {shooter_row['username']} أطلق النار لكنه أخطأ الهدف!")
        return

    damage = random.randint(SHOOT_MIN_DAMAGE, SHOOT_MAX_DAMAGE)
    new_health = max(0, target_row["health"] - damage)
    update_player(target_user.id, health=new_health)

    if new_health == 0:
        update_player(target_user.id, deaths=target_row["deaths"] + 1)
        update_player(
            shooter.id,
            kills=shooter_row["kills"] + 1,
            gold=shooter_row["gold"] + KILL_REWARD,
        )
        await update.message.reply_text(
            f"💥 {shooter_row['username']} أطلق النار على {target_row['username']} وأرداه قتيلاً! 💀\n"
            f"+{KILL_REWARD} ذهب لـ {shooter_row['username']} 🏆"
        )
    else:
        await update.message.reply_text(
            f"🔫 {shooter_row['username']} أصاب {target_row['username']} بـ {damage} ضرر!\n"
            f"❤️ صحة {target_row['username']} المتبقية: {new_health}/{MAX_HEALTH}"
        )

async def reload_ammo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    row = get_or_create_player(user.id, user.username or user.first_name)

    now = time.time()
    if row["ammo"] >= MAX_AMMO:
        await update.message.reply_text("🔫 ذخيرتك ممتلئة بالفعل!")
        return

    elapsed = now - row["last_reload"]
    if elapsed < RELOAD_COOLDOWN:
        remaining = int(RELOAD_COOLDOWN - elapsed)
        await update.message.reply_text(f"⏳ انتظر {remaining} ثانية قبل إعادة التعبئة مجدداً.")
        return

    update_player(user.id, ammo=MAX_AMMO, last_reload=now)
    await update.message.reply_text(f"🔧 تمت إعادة التعبئة! ذخيرتك الآن {MAX_AMMO}/{MAX_AMMO}")

async def heal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    row = get_or_create_player(user.id, user.username or user.first_name)

    if row["health"] >= MAX_HEALTH:
        await update.message.reply_text("❤️ صحتك ممتلئة بالفعل!")
        return

    now = time.time()
    elapsed = now - row["last_heal"]
    if elapsed < HEAL_COOLDOWN:
        remaining = int((HEAL_COOLDOWN - elapsed) / 60) + 1
        await update.message.reply_text(f"⏳ يجب الانتظار {remaining} دقيقة قبل الشفاء مجدداً.")
        return

    new_health = min(MAX_HEALTH, row["health"] + HEAL_AMOUNT)
    update_player(user.id, health=new_health, last_heal=now)
    await update.message.reply_text(f"💊 تم الشفاء! صحتك الآن {new_health}/{MAX_HEALTH}")

async def stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    row = get_or_create_player(user.id, user.username or user.first_name)
    await update.message.reply_text(
        f"📊 إحصائيات {row['username']}:\n"
        f"❤️ الصحة: {row['health']}/{MAX_HEALTH}\n"
        f"🔫 الذخيرة: {row['ammo']}/{MAX_AMMO}\n"
        f"💰 الذهب: {row['gold']}\n"
        f"☠️ عمليات قتل: {row['kills']}\n"
        f"💀 مرات الموت: {row['deaths']}"
    )

async def leaderboard(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    rows = conn.execute(
        "SELECT username, kills, gold FROM players ORDER BY kills DESC, gold DESC LIMIT 10"
    ).fetchall()
    conn.close()

    if not rows:
        await update.message.reply_text("لا يوجد لاعبون بعد!")
        return

    text = "🏆 المتصدرون:\n\n"
    medals = ["🥇", "🥈", "🥉"]
    for i, row in enumerate(rows):
        medal = medals[i] if i < 3 else f"{i+1}."
        text += f"{medal} {row['username']} — {row['kills']} قتلى | {row['gold']} ذهب\n"

    await update.message.reply_text(text)

# ============== تشغيل البوت ==============
def main():
    init_db()
    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("shoot", shoot))
    app.add_handler(MessageHandler(filters.Regex(r"^اهجم$"), shoot))
    app.add_handler(CommandHandler("reload", reload_ammo))
    app.add_handler(CommandHandler("heal", heal))
    app.add_handler(CommandHandler("stats", stats))
    app.add_handler(CommandHandler("leaderboard", leaderboard))

    print("✅ البوت يعمل الآن...")
    app.run_polling()

if __name__ == "__main__":
    main()
