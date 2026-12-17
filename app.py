import os
import fitz
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ["TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
voter_lines = []

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("স্বাগতম!\nআপনার নাম লিখে পাঠান, আমি ভোটার লিস্টে খুঁজে দিচ্ছি।")

async def handle_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global voter_lines
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধু অ্যাডমিন ফাইল আপলোড করতে পারবে।")
        return
    await update.message.reply_text("PDF পাইছি, পড়তেছি... একটু দাঁড়াও")
    file = await update.message.document.get_file()
    await file.download_to_drive("voter.pdf")
    voter_lines = []
    doc = fitz.open("voter.pdf")
    for page in doc:
        for line in page.get_text().split("\n"):
            if line.strip():
                voter_lines.append(line.strip())
    await update.message.reply_text(f"হয়ে গেছে! মোট {len(doc)} পেজ পড়া হইছে।\nএখন নাম দিয়ে সার্চ করা যাবে।")

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not voter_lines:
        await update.message.reply_text("এখনো ভোটার লিস্ট আপলোড করা হয়নি।")
        return
    name = update.message.text.strip()
    results = []
    for i, line in enumerate(voter_lines):
        if name in line:
            results.append("\n".join(voter_lines[max(0,i-1):i+4]))
            if len(results) >= 5:
                break
    if not results:
        await update.message.reply_text("এই নামে কাউকে পাওয়া যায়নি। PDF এ যেভাবে নাম লেখা আছে, হুবহু ওইভাবে লিখুন।")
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
