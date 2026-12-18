import os, re, json
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
FILE_ID = os.environ.get("DATABASE_FILE_ID", "")
voters = []

def clean(s):
    s = str(s or "").replace("\x00", "").strip()
    s = s.replace("আেয়শা", "আয়েশা").replace("জােয়দা", "জায়েদা")
    s = s.replace("গৃহিনী", "গৃহিণী")
    return re.sub(r"^[, ]+", "", s)

def skeleton(s):
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    s = re.sub(r"[ািীুূৃেৈোৌংঃঁ্‌‍]", "", s)
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def normal(s):
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def show(v):
    return (
        f"ক্রমিক: {clean(v.get('serial'))}\n"
        f"নাম: {clean(v.get('name'))}\n"
        f"ভোটার নং: {clean(v.get('voter_no'))}\n"
        f"পিতা: {clean(v.get('father'))}\n"
        f"মাতা: {clean(v.get('mother'))}\n"
        f"পেশা: {clean(v.get('occupation'))}, জন্ম তারিখ: {clean(v.get('dob'))}\n"
        f"ঠিকানা: {clean(v.get('address'))}"
    )

async def load_saved(app):
    if not FILE_ID:
        return
    try:
        f = await app.bot.get_file(FILE_ID)
        data = bytes(await f.download_as_bytearray())
        voters.clear()
        voters.extend(json.loads(data.decode("utf-8")))
        print(f"Loaded {len(voters)} voters")
    except Exception as e:
        print("Load failed:", e)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("স্বাগতম! আপনার নাম লিখে পাঠান, আমি ভোটার লিস্টে খুঁজে দিচ্ছি।")

async def handle_json(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধু অ্যাডমিন লিস্ট আপলোড করতে পারবে।")
        return
    doc = update.message.document
    f = await doc.get_file()
    data = bytes(await f.download_as_bytearray())
    try:
        records = json.loads(data.decode("utf-8"))
    except Exception:
        await update.message.reply_text("এই ফাইলটা পড়তে পারলাম না। database.json ফাইলটাই পাঠাও।")
        return
    voters.clear()
    voters.extend(records)
    await update.message.reply_text(f"হয়ে গেছে! ✅ মোট {len(voters)} জন ভোটারের তথ্য নিছি।")
    await update.message.reply_text("নিচের লম্বা কোডটা কপি করে Render এ DATABASE_FILE_ID নামে বসাও:")
    await update.message.reply_text(doc.file_id)

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not voters:
        await update.message.reply_text("ভোটার লিস্ট আপলোড হয়নি। আগে অ্যাডমিনকে database.json পাঠাতে বলুন।")
        return
    text = update.message.text.strip()
    for mode in ["exact", "skeleton"]:
        func = normal if mode == "exact" else skeleton
        query = [func(w) for w in text.split() if func(w)]
        results = []
        for v in voters:
            name_words = [func(w) for w in clean(v.get("name")).split() if func(w)]
            if query and all(any(nw == q or nw.startswith(q) for nw in name_words) for q in query):
                results.append(v)
                if len(results) >= 5:
                    break
        if results:
            for v in results:
                await update.message.reply_text(show(v))
            if len(results) == 5:
                await update.message.reply_text("আরও আছে। পুরা নামটা লিখলে নির্দিষ্ট জনকে পাবা।")
            return
    await update.message.reply_text("দুঃখিত, এই নামে কাউকে পাইনি। বানানটা লিস্টের মতো করে আবার লিখুন।")

app = Application.builder().token(TOKEN).post_init(load_saved).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.Document.ALL, handle_json))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, search))

port = int(os.environ.get("PORT", 10000))
url = os.environ.get("RENDER_EXTERNAL_URL")
if url:
    app.run_webhook(listen="0.0.0.0", port=port, url_path=TOKEN, webhook_url=f"{url}/{TOKEN}")
else:
    app.run_polling()
