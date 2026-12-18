import os, re, sqlite3, unicodedata, urllib.request, urllib.parse, http.cookiejar
from pathlib import Path
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN") or os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DRIVE_IDS = [x.strip() for x in os.environ.get("DRIVE_FILE_ID", "").split(",") if x.strip()]
DB_DIR = Path("/tmp/databases")
MAX_RESULTS = 10
BN_TO_EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def clean(s):
    s = str(s or "").replace("\x00", "").strip()
    s = s.replace("আেয়শা", "আয়েশা").replace("জােয়দা", "জায়েদা")
    s = s.replace("গৃহিনী", "গৃহিণী")
    return re.sub(r"^[, ]+", "", s)

def skeleton_word(s):
    s = unicodedata.normalize("NFC", str(s or ""))
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    s = s.replace("ঃ", "").replace(":", "").replace(".", "")
    s = re.sub(r"[ািীুূৃেৈোৌংঁ্‌‍]", "", s)
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def skeleton(s):
    return " ".join(w for w in (skeleton_word(x) for x in str(s or "").split()) if w)

def download_drive(fid, dest):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", "Mozilla/5.0")]
    url = f"https://drive.google.com/uc?export=download&id={fid}"
    data = opener.open(url, timeout=120).read()
    if data[:1] == b"<":
        html = data.decode("utf-8", "ignore")
        action = re.search(r'action="([^"]+)"', html)
        if action:
            fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', html))
            query = urllib.parse.urlencode(fields)
            data = opener.open(action.group(1) + "?" + query, timeout=120).read()
    print("Downloaded bytes:", len(data), data[:30])
    dest.write_bytes(data)

def db_files():
    return sorted(DB_DIR.glob("*.db")) if DB_DIR.exists() else []

def prepare(db_path):
    con = sqlite3.connect(db_path)
    cols = [r[1] for r in con.execute("PRAGMA table_info(voters)")]
    print(db_path, "columns:", cols)
    if "name_norm" not in cols:
        con.execute("ALTER TABLE voters ADD COLUMN name_norm TEXT")
        con.execute("ALTER TABLE voters ADD COLUMN father_norm TEXT")
    rows = con.execute("SELECT rowid, name, father FROM voters").fetchall()
    con.executemany("UPDATE voters SET name_norm=?, father_norm=? WHERE rowid=?",
                    [(skeleton(n), skeleton(f), rid) for rid, n, f in rows])
    con.commit()
    print(db_path, "normalized", len(rows), "rows")
    con.close()

def total_voters():
    total = 0
    for db_path in db_files():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            total += con.execute("SELECT COUNT(*) FROM voters").fetchone()[0]
            con.close()
        except Exception as e:
            print("Count failed:", db_path, e)
    return total

async def load_saved(app):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    for i, fid in enumerate(DRIVE_IDS):
        try:
            dest = DB_DIR / f"db{i}.db"
            download_drive(fid, dest)
            prepare(dest)
        except Exception as e:
            print("Drive load failed:", e)
    print(f"Loaded {len(db_files())} databases, {total_voters()} voters")

def word_condition(column, words):
    parts, params = [], []
    for w in words:
        parts.append(f"({column} = ? OR {column} LIKE ? OR {column} LIKE ? OR {column} LIKE ?)")
        params += [w, w + " %", "% " + w + " %", "% " + w]
    return " AND ".join(parts), params

def search_one(db_path, q, digits):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if digits.isdigit() and len(digits) >= 6:
            rows = con.execute("SELECT * FROM voters WHERE voter_no_en = ? LIMIT ?",
                               (digits, MAX_RESULTS)).fetchall()
            return [dict(r) for r in rows], len(rows)
        if "," in q:
            name, father = [x.strip() for x in q.split(",", 1)]
            name_words = skeleton(name).split()
            father_words = skeleton(father).split()
            if not name_words:
                return [], 0
            where1, params1 = word_condition("name_norm", name_words)
            where, params = where1, params1
            if father_words:
                where2, params2 = word_condition("father_norm", father_words)
                where = f"{where1} AND {where2}"
                params = params1 + params2
        else:
            words = skeleton(q).split()
            if not words:
                return [], 0
            where, params = word_condition("name_norm", words)
        rows = con.execute(f"SELECT * FROM voters WHERE {where} LIMIT ?",
                           params + [MAX_RESULTS]).fetchall()
        total = con.execute(f"SELECT COUNT(*) FROM voters WHERE {where}", params).fetchone()[0]
        return [dict(r) for r in rows], total
    finally:
        con.close()

def search(query):
    q = query.replace("،", ",").strip()
    digits = q.translate(BN_TO_EN).replace(" ", "").replace("-", "")
    results, total, seen = [], 0, set()
    for db_path in db_files():
        try:
            rows, count = search_one(db_path, q, digits)
        except Exception as e:
            print("Search failed:", db_path, e)
            continue
        total += count
        for r in rows:
            if r.get("voter_no") not in seen and len(results) < MAX_RESULTS:
                seen.add(r.get("voter_no"))
                results.append(r)
    return results, total

def format_record(r):
    return (f"নাম: {clean(r.get('name'))}\n"
            f"ভোটার নং: {clean(r.get('voter_no'))}\n"
            f"পিতা: {clean(r.get('father'))}\n"
            f"মাতা: {clean(r.get('mother'))}\n"
            f"পেশা: {clean(r.get('occupation'))}, জন্ম তারিখ: {clean(r.get('dob'))}\n"
            f"ঠিকানা: {clean(r.get('address'))}")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "নাম লিখে পাঠাও, আমি ভোটার তালিকা থেকে খুঁজে দেবো।\n"
        "ভোটার নং দিয়েও খোঁজা যাবে (বাংলা বা ইংরেজি অঙ্কে)।\n"
        "একই নামে অনেকজন থাকলে এভাবে লিখো: নাম, পিতার নাম")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(f"বটে এখন {len(db_files())}টা ডাটাবেসে মোট {total_voters()} জন ভোটার আছে।")

async def handle_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not db_files():
        await update.message.reply_text("ভোটার লিস্ট এখনো লোড হয়নি। একটু পরে আবার চেষ্টা করুন।")
        return
    text = update.message.text.strip()
    results, total = search(text)
    if not results:
        await update.message.reply_text(f"“{text}” খুঁজে পাওয়া যায়নি। বানানটা দেখে আবার চেষ্টা করো।")
        return
    await update.message.reply_text(
        f"{total} জন পাওয়া গেছে" +
        (f", প্রথম {MAX_RESULTS} জন দেখাচ্ছি। নির্দিষ্ট করতে লিখো: নাম, পিতার নাম"
         if total > MAX_RESULTS else ":"))
    for r in results:
        await update.message.reply_text(format_record(r))

app = Application.builder().token(TOKEN).post_init(load_saved).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("status", status))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_search))

port = int(os.environ.get("PORT", 10000))
url = os.environ.get("RENDER_EXTERNAL_URL")
if url:
    app.run_webhook(listen="0.0.0.0", port=port, url_path=TOKEN, webhook_url=f"{url}/{TOKEN}")
else:
    app.run_polling()
