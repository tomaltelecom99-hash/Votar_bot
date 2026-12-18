import os, re, sqlite3, unicodedata, urllib.request, urllib.parse, http.cookiejar
from pathlib import Path
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN") or os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DRIVE_IDS = [x.strip() for x in os.environ.get("DRIVE_FILE_ID", "").split(",") if x.strip()]
DB_DIR = Path("/tmp/databases")
MAX_RESULTS = 50
BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
AREAS = {}

def clean(s):
    s = str(s or "").replace("\x00", "").strip()
    s = s.replace("আেয়শা", "আয়েশা").replace("জােয়দা", "জায়েদা")
    return re.sub(r"^[, ]+", "", s.replace("গৃহিনী", "গৃহিণী"))

def base(s):
    s = unicodedata.normalize("NFC", str(s or ""))
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    return s.replace("ঃ", "").replace(":", "").replace(".", "")

def exact(s):
    s = base(s)
    s = s.replace("ী", "ি").replace("ূ", "ু").replace("ৈ", "ে").replace("ৌ", "ো")
    s = s.replace("ঈ", "ই").replace("ঊ", "উ").replace("ণ", "ন")
    s = s.replace("ষ", "শ").replace("ছ", "স")
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def skel(s):
    s = re.sub(r"[ািীুূৃেৈোৌংঁ্‌‍]", "", base(s))
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def download(fid, dest):
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    op.addheaders = [("User-Agent", "Mozilla/5.0")]
    data = op.open("https://drive.google.com/uc?export=download&id=" + fid, timeout=120).read()
    if data[:1] == b"<":
        html = data.decode("utf-8", "ignore")
        m = re.search(r'action="([^"]+)"', html)
        if m:
            fields = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', html))
            data = op.open(m.group(1) + "?" + urllib.parse.urlencode(fields), timeout=120).read()
    print("Downloaded:", len(data))
    dest.write_bytes(data)

def db_files():
    return sorted(DB_DIR.glob("*.db")) if DB_DIR.exists() else []

def grab(address, labels):
    for label in labels:
        m = re.search(label + r"\s*[:ঃ]?\s*([^,;]+)", str(address or ""))
        if m:
            return clean(m.group(1))
    return ""

def prepare(path):
    con = sqlite3.connect(path)
    cols = [r[1] for r in con.execute("PRAGMA table_info(voters)")]
    for col in ["name_c", "father_c", "name_s", "father_s", "addr_c"]:
        if col not in cols:
            con.execute("ALTER TABLE voters ADD COLUMN " + col + " TEXT")
    rows = con.execute("SELECT rowid, name, father, address FROM voters").fetchall()
    con.executemany("UPDATE voters SET name_c=?,father_c=?,name_s=?,father_s=?,addr_c=? WHERE rowid=?",
        [(exact(n), exact(f), skel(n), skel(f), exact(a), rid) for rid, n, f, a in rows])
    con.commit()
    con.close()
    for row in rows:
        d = grab(row[3], ["জেলা"])
        u = grab(row[3], ["উপজেলা", "থানা"]) or "সব উপজেলা"
        un = grab(row[3], ["ইউনিয়ন", "ইউনিয়ন", "ওয়ার্ড", "ওয়ার্ড"])
        if d:
            AREAS.setdefault(d, {}).setdefault(u, set())
            if un:
                AREAS[d][u].add(un)
    print("Ready:", len(rows), AREAS)

async def load_saved(app):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    for i, fid in enumerate(DRIVE_IDS):
        try:
            dest = DB_DIR / ("db" + str(i) + ".db")
            download(fid, dest)
            prepare(dest)
        except Exception as e:
            print("Load failed:", e)

def total_voters():
    total = 0
    for path in db_files():
        con = sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)
        total += con.execute("SELECT COUNT(*) FROM voters").fetchone()[0]
        con.close()
    return total

def buttons(items, prefix):
    rows, row = [], []
    for i, item in enumerate(items):
        row.append(InlineKeyboardButton(item, callback_data=prefix + ":" + str(i)))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    return InlineKeyboardMarkup(rows)

async def start(update, context):
    context.user_data.clear()
    districts = sorted(AREAS.keys())
    if not districts:
        await update.message.reply_text("নাম লিখে পাঠাও। পিতার নামসহ খুঁজতে লিখো: নাম, পিতার নাম")
        return
    await update.message.reply_text("প্রথমে জেলা বেছে নাও:", reply_markup=buttons(districts, "d"))

async def on_button(update, context):
    q = update.callback_query
    await q.answer()
    kind, idx = q.data.split(":")
    idx = int(idx)
    if kind == "d":
        district = sorted(AREAS.keys())[idx]
        context.user_data["district"] = district
        ups = sorted(AREAS[district].keys())
        await q.edit_message_text("জেলা: " + district + "\nএবার উপজেলা বেছে নাও:", reply_markup=buttons(ups, "u"))
    elif kind == "u":
        district = context.user_data.get("district", "")
        upazila = sorted(AREAS[district].keys())[idx]
        context.user_data["upazila"] = upazila
        unions = sorted(AREAS[district][upazila])
        if not unions:
            context.user_data["union"] = ""
            await q.edit_message_text("জেলা: " + district + "\nউপজেলা: " + upazila + "\n\nএবার নাম লিখে পাঠাও।\nপিতার নামসহ: নাম, পিতার নাম")
        else:
            await q.edit_message_text("জেলা: " + district + "\nউপজেলা: " + upazila + "\nএবার ইউনিয়ন বেছে নাও:", reply_markup=buttons(["সব ইউনিয়ন"] + unions, "un"))
    elif kind == "un":
        district = context.user_data.get("district", "")
        upazila = context.user_data.get("upazila", "")
        union = (["সব ইউনিয়ন"] + sorted(AREAS[district][upazila]))[idx]
        context.user_data["union"] = "" if union == "সব ইউনিয়ন" else union
        await q.edit_message_text("জেলা: " + district + "\nউপজেলা: " + upazila + "\nইউনিয়ন: " + union + "\n\nএবার নাম লিখে পাঠাও।\nপিতার নামসহ: নাম, পিতার নাম")

async def status(update, context):
    if update.effective_user.id == ADMIN_ID:
        await update.message.reply_text("মোট " + str(total_voters()) + " জন ভোটার আছে।\nএলাকা: " + str(AREAS))

def search_one(path, text, digits, area):
    con = sqlite3.connect("file:" + str(path) + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if digits.isdigit() and len(digits) >= 6:
            rows = con.execute("SELECT * FROM voters WHERE voter_no_en=? LIMIT ?", (digits, MAX_RESULTS)).fetchall()
            return [dict(r) for r
