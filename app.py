import os, io, re
import fitz
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
voter_lines = []

def skeleton(s):
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    s = re.sub(r"[ািীুূৃেৈোৌংঃঁ্‌‍]", "", s)
    s = re.sub(r"[^ঀ-৿0-9]", "", s)
    return s

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("স্বাগতম! আপনার নাম লিখে পাঠান, আমি ভোটার লিস্টে খুঁজে দিচ্ছি।")

async def handle_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধু অ্যাডমিন লিস্ট আপলোড করতে পারবে।")
        return
    await update.message.reply_text("PDF পাইছি, পড়তেছি... একটু দাঁড়াও ⏳")
    f = await update.message.document.get_file()
    data = await f.download_as_bytearray()
    doc = fitz.open(stream=bytes(data), filetype="pdf")
    count = 0
    for page in doc:
        for line in page.get_text().split("\n"):
            if line.strip():
                voter_lines.append(line.strip())
                count += 1
    await update.message.reply_text(f"হয়ে গেছে! ✅ {len(doc)} পেজ, {count} লাইন পড়ছি। এখন মোট {len(voter_lines)} লাইন আছে। এখন নাম লিখে খুঁজো।")

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not voter_lines:
        await update.message.reply_text("ভোটার লিস্ট আপলোড হয়নি। আগে অ্যাডমিনকে PDF পাঠাতে বলুন।")
        return
    name = skeleton(update.message.text.strip())
    results = []
    for i, line in enumerate(voter_lines):
        if name and name in skeleton(line):
            results.append("\n".join(voter_lines[i:i+6]))
            if len(results) >= 5:
                break
    if not results:
        await update.message.reply_text("দুঃখিত, এই নামে কাউকে পাইনি। বানানটা লিস্টের মতো করে আবার লিখুন।")
        return
    for r in results:
        await update.message.reply_text(r)

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(MessageHandler(filters.Document.PDF, handle_pdf))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, search))

port = int(os.environ.get("PORT", 10000))
url = os.environ.get("RENDER_EXTERNAL_URL")
if url:
    app.run_webhook(listen="0.0.0.0", port=port, url_path=TOKEN, webhook_url=f"{url}/{TOKEN}")
else:
    app.run_polling()
