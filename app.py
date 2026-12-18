import os, re, json, sqlite3, urllib.request, urllib.parse, http.cookiejar
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DRIVE_IDS = [x.strip() for x in os.environ.get("DRIVE_FILE_ID", "").split(",") if x.strip()]
voters = []
seen = set()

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

def add_records(records):
    added = 0
    for v in records:
        key = (clean(v.get("voter_no")), clean(v.get("name")), clean(v.get("dob")), clean(v.get("address")))
        if key in seen:
            continue
        seen.add(key)
        voters.append(v)
        added += 1
    return added

def show(v):
    lines = []
    labels = [("serial", "ক্রমিক"), ("name", "নাম"), ("voter_no", "ভোটার নং"),
              ("father", "পিতা"), ("mother", "মাতা"), ("occupation", "পেশা"),
              ("dob", "জন্ম তারিখ"), ("address", "ঠিকানা")]
    for key, label in labels:
        if clean(v.get(key)):
            lines.append(f"{label}: {clean(v.get(key))}")
    if len(lines) <= 1 and v.get("_raw"):
        lines = [f"{k}: {clean(val)}" for k, val in v["_raw"].items() if clean(val)]
    return "\n".join(lines)

def download_drive(fid):
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    opener.addheaders = [("User-Agent", "Mozilla/5.0")]
    url = f"https://drive.google.com/uc?export=download&id={fid}"
    data = opener.open(url, timeout=60).read()
    if data[:1] == b"<":
        html = data.decode("utf-8", "ignore")
        action = re.search(r'action="([^"]+)"', html)
        if action:
            fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', html))
            query = urllib.parse.urlencode(fields)
            data = opener.open(action.group(1) + "?" + query, timeout=60).read()
    return data

FIELD_WORDS = {
    "serial": ["serial", "ক্রমিক", "sl_no", "slno"],
    "name": ["name", "নাম", "voter_name"],
    "voter_no": ["voter_no", "voter_number", "ভোটার নং", "ভোটার নম্বর", "nid", "id_no"],
    "father": ["father", "পিতা"],
    "mother": ["mother", "মাতা"],
    "occupation": ["occupation", "পেশা", "profession"],
    "dob": ["dob", "birth", "জন্ম"],
    "address": ["address", "ঠিকানা", "village", "গ্রাম"],
}

def map_columns(cols):
    mapping = {}
    used = set()
    for field, words in FIELD_WORDS.items():
        for col in cols:
            low = col.lower()
            if col in used:
                continue
            if field == "name" and any(x in low for x in ["father", "mother", "পিতা", "মাতা"]):
                continue
            if any(w in low or w in col for w in words):
                mapping[field] = col
                used.add(col)
                break
    return mapping

def load_sqlite(data):
    with open("/tmp/data.db", "wb") as f:
        f.write(data)
    con = sqlite3.connect("/tmp/data.db")
    con.row_factory = sqlite3.Row
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    print("TABLES:", tables)
    total = 0
    for t in tables:
        cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
        count = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        print(f"TABLE {t} rows={count} columns={cols}")
        if count == 0:
            continue
        mapping = map_columns(cols)
        print("MAPPING:", mapping)
        if "name" not in mapping:
            continue
        records = []
        for row in con.execute(f"SELECT * FROM {t}"):
            raw = dict(row)
            rec = {field: raw.get(col, "") for field, col in mapping.items()}
            rec["_raw"] = raw
            records.append(rec)
        total += add_records(records)
    con.close()
    return total

async def load_saved(app):
    for fid in DRIVE_IDS:
        try:
            data = download_drive(fid)
            print("Downloaded bytes:", len(data), data[:30])
            if data[:6] == b"SQLite":
                added = load_sqlite(data)
                print(f"DB loaded, added {added}, total {len(voters)}")
            else:
                add_records(json.loads(data.decode("utf-8")))
                print(f"JSON loaded, total {len(voters)}")
        except Exception as e:
            print("Drive load failed:", e)
    print(f"Loaded {len(voters)} voters")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("স্বাগতম! আপনার নাম লিখে পাঠান, আমি ভোটার লিস্টে খুঁজে দিচ্ছি।")

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        return
    await update.message.reply_text(f"বটে এখন মোট {len(voters)} জন ভোটার আছে।")

async def handle_json(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধু অ্যাডমিন লিস্ট আপলোড করতে পারবে।")
        return
    doc = update.message.document
    f = await doc.get_file()
    data = bytes(await f.download_as_bytearray())
    try:
        if data[:6] == b"SQLite":
            added = load_sqlite(data)
        else:
            added = add_records(json.loads(data.decode("utf-8")))
    except Exception:
        await update.message.reply_text("এই ফাইলটা পড়তে পারলাম না।")
        return
    await update.message.reply_text(f"হয়ে গেছে! ✅ নতুন {added} জন, সব মিলিয়ে মোট {len(voters)} জন।")

async def search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not voters:
        await update.message.reply_text("ভোটার লিস্ট এখনো লোড হয়নি। একটু পরে আবার চেষ্টা করুন।")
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
app.add_handler(CommandHandler("start
