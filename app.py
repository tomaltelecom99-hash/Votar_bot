import os, re, sqlite3, unicodedata, urllib.request, urllib.parse, http.cookiejar
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
IDS = [x.strip() for x in os.environ.get("DRIVE_FILE_ID", "").split(",") if x.strip()]
DIR = Path("/tmp/databases")
MAXR = 50
BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
AREAS = {}

def exact(s):
    s = unicodedata.normalize("NFC", str(s or ""))
    s = s.replace("য়", "য").replace("ড়", "ড").replace("ঢ়", "ঢ")
    s = s.replace("ঃ", "").replace(":", "").replace(".", "")
    s = s.replace("ী", "ি").replace("ূ", "ু").replace("ৈ", "ে").replace("ৌ", "ো")
    s = s.replace("ঈ", "ই").replace("ঊ", "উ").replace("ণ", "ন")
    s = s.replace("ষ", "শ").replace("ছ", "স")
    return re.sub(r"[^ঀ-৿0-9]", "", s)

def clean(s):
    return str(s or "").replace("\x00", "").strip().strip(", ")

def download(fid, dest):
    jar = http.cookiejar.CookieJar()
    op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    op.addheaders = [("User-Agent", "Mozilla/5.0")]
    data = op.open("https://drive.google.com/uc?export=download&id=" + fid, timeout=120).read()
    if data[:1] == b"<":
        html = data.decode("utf-8", "ignore")
        m = re.search(r'action="([^"]+)"', html)
        if m:
            f = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', html))
            data = op.open(m.group(1) + "?" + urllib.parse.urlencode(f), timeout=120).read()
    dest.write_bytes(data)
    print("Downloaded", len(data))

def grab(a, labels):
    for label in labels:
        m = re.search(label + r"\s*[:ঃ]?\s*([^,;]+)", str(a or ""))
        if m:
            return clean(m.group(1))
    return ""

def prepare(path):
    con = sqlite3.connect(path)
    cols = [r[1] for r in con.execute("PRAGMA table_info(voters)")]
    for c in ["name_c", "father_c", "addr_c"]:
        if c not in cols:
            con.execute("ALTER TABLE voters ADD COLUMN " + c + " TEXT")
    rows = con.execute("SELECT rowid,name,father,address FROM voters").fetchall()
    con.executemany("UPDATE voters SET name_c=?,father_c=?,addr_c=? WHERE rowid=?",
        [(exact(n), exact(f), exact(a), rid) for rid, n, f, a in rows])
    con.commit()
    con.close()
    for rid, n, f, a in rows:
        d = grab(a, ["জেলা"])
        u = grab(a, ["উপজেলা", "থানা"]) or "সব উপজেলা"
        un = grab(a, ["ইউনিয়ন", "ইউনিয়ন", "ওয়ার্ড", "ওয়ার্ড"])
        if d:
            AREAS.setdefault(d, {}).setdefault(u, set())
            if un:
                AREAS[d][u].add(un)
    print("Ready", len(rows), AREAS)

async def load_saved(app):
    DIR.mkdir(parents=True, exist_ok=True)
    for i, fid in enumerate(IDS):
        try:
            dest = DIR / ("db" + str(i) + ".db")
            download(fid, dest)
            prepare(dest)
        except Exception as e:
            print("Load failed", e)

def db_files():
    return sorted(DIR.glob("*.db")) if DIR.exists() else []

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
    ds = sorted(AREAS.keys())
    if not ds:
        await update.message.reply_text("নাম লিখে পাঠাও। পিতার নামসহ: নাম, পিতার নাম")
    else:
        await update.message.reply_text("প্রথমে জেলা বেছে নাও:", reply_markup=buttons(ds, "d"))

async def on_button(update, context):
    q = update.callback_query
    await q.answer()
    kind, idx = q.data.split(":")
    idx = int(idx)
    if kind == "d":
        d = sorted(AREAS.keys())[idx]
        context.user_data["district"] = d
        await q.edit_message_text("জেলা: " + d + "\nউপজেলা বেছে নাও:", reply_markup=buttons(sorted(AREAS[d]), "u"))
    elif kind == "u":
        d = context.user_data["district"]
        u = sorted(AREAS[d])[idx]
        context.user_data["upazila"] = u
        uns = sorted(AREAS[d][u])
        if uns:
            await q.edit_message_text("জেলা: " + d + "\nউপজেলা: " + u + "\nইউনিয়ন বেছে নাও:", reply_markup=buttons(["সব ইউনিয়ন"] + uns, "un"))
        else:
            context.user_data["union"] = ""
            await q.edit_message_text("জেলা: " + d + "\nউপজেলা: " + u + "\n\nনাম লিখে পাঠাও। পিতার নামসহ: নাম, পিতার নাম")
    else:
        d = context.user_data["district"]
        u = context.user_data["upazila"]
        un = (["সব ইউনিয়ন"] + sorted(AREAS[d][u]))[idx]
        context.user_data["union"] = "" if un == "সব ইউনিয়ন" else un
        await q.edit_message_text("জেলা: " + d + "\nউপজেলা: " + u + "\nইউনিয়ন: " + un + "\n\nনাম লিখে পাঠাও। পিতার নামসহ: নাম, পিতার নাম")

async def status(update, context):
    if update.effective_user.id == ADMIN_ID:
        total = 0
        for p in db_files():
            con = sqlite3.connect("file:" + str(p) + "?mode=ro", uri=True)
            total += con.execute("SELECT COUNT(*) FROM voters").fetchone()[0]
            con.close()
        await update.message.reply_text("মোট " + str(total) + " জন। এলাকা: " + str(AREAS))

def search(text, area):
    digits = text.translate(BN).replace(" ", "").replace("-", "")
    if "," in text:
        name, father = [x.strip() for x in text.split(",", 1)]
    else:
        name, father = text, ""
    results, total, seen = [], 0, set()
    for p in db_files():
        con = sqlite3.connect("file:" + str(p) + "?mode=ro", uri=True)
        con.row_factory = sqlite3.Row
        if digits.isdigit() and len(digits) >= 6:
            rows = con.execute("SELECT * FROM voters WHERE voter_no_en=? LIMIT ?", (digits, MAXR)).fetchall()
            total += len(rows)
        else:
            parts, params = ["name_c LIKE ?"], ["%" + exact(name) + "%"]
            if father:
                parts.append("father_c LIKE ?")
                params.append("%" + exact(father) + "%")
            for key in ["district", "upazila", "union"]:
                v = area.get(key, "")
                if v and not v.startswith("সব"):
                    parts.append("addr_c LIKE ?")
                    params.append("%" + exact(v) + "%")
            where = " AND ".join(parts)
            rows = con.execute("SELECT * FROM voters WHERE " + where + " ORDER BY LENGTH(name) LIMIT ?", params + [MAXR]).fetchall()
            total += con.execute("SELECT COUNT(*) FROM voters WHERE " + where, params).fetchone()[0]
        con.close()
        for r in rows:
            r = dict(r)
            if r.get("voter_no") not in seen and len(results) < MAXR:
                seen.add(r.get("voter_no"))
                results.append(r)
    return results, total

async def handle(update, context):
    if not db_files():
        await update.message.reply_text("লিস্ট এখনো লোড হয়নি, একটু পরে চেষ্টা করো।")
        return
    text = update.message.text.strip()
    area = {k: context.user_data.get(k, "") for k in ["district", "upazila", "union"]}
    results, total = search(text, area)
    if not results:
        await update.message.reply_text("“" + text + "” এই এলাকায় পাওয়া যায়নি। /start দিয়ে এলাকা বদলাও।")
        return
    await update.message.reply_text(str(total) + " জন পাওয়া গেছে, প্রথম " + str(min(total, MAXR)) + " জন:")
    for r in results:
        msg = "নাম: " + clean(r.get("name")) + "\nভোটার নং: " + clean(r.get("voter_no"))
        msg += "\nপিতা: " + clean(r.get("father")) + "\nমাতা: " + clean(r.get("mother"))
        msg += "\nপেশা: " + clean(r.get("occupation")) + ", জন্ম: " + clean(r.get("dob"))
        msg += "\nঠিকানা: " + clean(r.get("address"))
        await update.message.reply_text(msg)

app = Application.builder().token(TOKEN).post_init(load_saved).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("status", status))
app.add_handler(CallbackQueryHandler(on_button))
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle))
url = os.environ.get("RENDER_EXTERNAL_URL")
port = int(os.environ.get("PORT", 10000))
if url:
    app.run_webhook(listen="0.0.0.0", port=port, url_path=TOKEN, webhook_url=url + "/" + TOKEN)
else:
    app.run_polling()
