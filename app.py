import os, re, hashlib
import fitz
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
voter_lines = []
seen_files = set()

def clean(s):
    s = s.replace("×", "ক্ত").replace("Ï", "\u09cb")
    s = re.sub(r"\u09cb([ক-হড়ঢ়য়])া", r"\1ো", s)
    s = re.sub(r"ি([ক-হ]্[ক-হ])", r"\1ি", s)
    s = re.sub(r"ি([ক-হড়ঢ়য়])", r"\1ি", s)
    s = re.sub(r"([ক-হ])র্(?![ক-হ])", r"র্\1", s)
    s = re.sub(r"জ\S{0,3}\s*তারিখ", "জন্ম তারিখ", s)
    s = re.sub(r"গফরগ\S{0,3}ও", "গফরগাঁও", s)
    words = {
        "পিশা": "পেশা", "বিগম": "বেগম", "শিখ": "শেখ",
        "তিরখ": "তারিখ", "নিবাচনী": "নির্বাচনী", "সদিয়া": "সাদিয়া",
        "মিহলা": "মহিলা", "জিলা": "জেলা", "উপজিলা": "উপজেলা",
        "ডিঙন": "উদ্দিন", "ডিএন": "উদ্দিন", "ফিরাজা": "ফিরোজা",
        "ফোতমা": "ফাতেমা", "মোর্টফা": "মোস্তফা", "গৃহিনী": "গৃহিণী",
        "গুহিনী": "গৃহিণী", "ছেহাসন": "হোসেন", "হোসন": "হোসেন",
        "টলতানা": "সুলতানা",
    }
    for a, b in words.items():
        s = s.replace(a, b)
    return s

def skeleton(s):
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    s = re.sub(r"[ািীুূৃেৈোৌংঃঁ্‌‍]", "", s)
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def normal(s):
    return re.sub(r"[^ঀ-৿0-9]", "", s)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("স্বাগতম! আপনার নাম লিখে পাঠান, আমি ভোটার লিস্টে খুঁজে দিচ্ছি।")

async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    voter_lines.clear()
    seen_files.clear()
    await update.message.reply_text("সব পুরান লিস্ট মুছে ফেলছি। এখন PDF গুলা একবার করে পাঠাও।")

async def debug(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    for line in voter_lines:
        if "রজিয়া" in line or "পশা" in line:
            codes = " ".join(hex(ord(c)) for c in line)
            await update.message.reply_text(line + "\n" + codes)
            return
    await update.message.reply_text("লাইন পাইনি, আগে PDF পাঠাও।")

async def handle_pdf(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধু অ্যাডমিন লিস্ট আপলোড করতে পারবে।")
        return
    f = await update.message.document.get_file()
    data = bytes(await f.download_as_bytearray())
    h = hashlib.md5(data).hexdigest()
    if h in seen_files:
        await update.message.reply_text("এই PDF টা আগেই পাঠাইছো, আবার নিলাম না। পরেরটা পাঠাও।")
        return
    seen_files.add(h)
    await update.message.reply_text("PDF পাইছি, পড়তেছি... একটু দাঁড়াও ⏳")
    doc = fitz.open(stream=data, filetype="pdf")
    count = 0
    for page in doc:
        for line in page.get_text().split("\n"):
            if line.strip():
                voter_lines.append(clean(line.strip()))
                count += 1
    await update.message.reply_text(f"হয়ে গেছে! ✅ {len(doc)} পেজ, {count} লাইন পড়ছি। এখন মোট {len(voter_lines)} লাইন আছে।")

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not voter_lines:
        await update.message.reply_text("ভোটার লিস্ট আপলোড হয়নি। আগে অ্যাডমিনকে PDF পাঠাতে বলুন।")
        return
    text = update.message.text.strip()
    for mode in ["exact", "skeleton"]:
        func = normal if mode == "exact" else skeleton
        query = [func(w) for w in text.split() if func(w)]
        results = []
        for i, line in enumerate(voter_lines):
            if "নাম" not in line:
                continue
            name_words = [func(w) for w in line.split("নাম", 1)[-1].split() if func(w)]
            if query and all(any(nw == q or nw.startswith(q) for nw in name_words) for q in query):
                results.append("\n".join(voter_lines[i:i+6]))
                if len(results) >= 5:
                    break
        if results:
            for r in results:
                await update.message.reply_text(r)
            return
    await update.message.reply_text("দুঃখিত, এই নামে কাউকে পাইনি। বানানটা লিস্টের মতো করে আবার লিখুন।")

app = Application.builder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("clear", clear))
app.add_handler(CommandHandler("debug", debug))
app.add_handler(MessageHandler(filters.Document.PDF, handle_pdf))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, search))

port = int(os.environ.get("PORT", 10000))
url = os.environ.get("RENDER_EXTERNAL_URL")
if url:
    app.run_webhook(listen="0.0.0.0", port=port, url_path=TOKEN, webhook_url=f"{url}/{TOKEN}")
else:
    app.run_polling()
