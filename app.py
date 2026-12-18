import os, re, sqlite3, shutil, threading, unicodedata, urllib.request, urllib.parse, http.cookiejar
from pathlib import Path
from telegram import InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, filters

TOKEN = os.environ.get("TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
IDS = [x.strip() for x in os.environ.get("DRIVE_FILE_ID", "").split(",") if x.strip()]
DIR = Path("/tmp/databases")
MAXR = 200
BN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")
AREAS = {}
STATE = "শুরু হয়নি"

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
    resp = op.open("https://drive.google.com/uc?export=download&id=" + fid, timeout=120)
    first = resp.read(1)
    if first == b"<":
        html = (first + resp.read()).decode("utf-8", "ignore")
        m = re.search(r'action="([^"]+)"', html)
        if not m:
            raise Exception("Drive লিংক খুলতেছে না, Anyone with the link করা আছে কিনা দেখো")
        f = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', html))
        resp = op.open(m.group(1) + "?" + urllib.parse.urlencode(f), timeout=120)
        with open(dest, "wb") as out:
            shutil.copyfileobj(resp, out, 1024 * 256)
    else:
        with open(dest, "wb") as out:
            out.write(first)
            shutil.copyfileobj(resp, out, 1024 * 256)
    print("Downloaded", dest.stat().st_size, flush=True)

def prepare(path):
    con = sqlite3.connect(path)
    tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")]
    if "voters" not in tables:
        raise Exception("voters টেবিল নাই, আছে: " + str(tables))
    cols = [r[1] for r in con.execute("PRAGMA table_info(voters)")]
    for c in ["name_c", "father_c", "addr_c"]:
        if c not in cols:
            con.execute("ALTER TABLE voters ADD COLUMN " + c + " TEXT")
    cur = con.execute("SELECT rowid,name,father,address FROM voters")
    batch, count = [], 0
    for rid, n, f, a in cur:
        batch.append((exact(n), exact(f), exact(a), rid))
        parts = [clean(x) for x in str(a or "").split(",") if clean(x)]
        if len(parts) >= 3:
            AREAS.setdefault(parts[-1], {}).setdefault(parts[-2], set()).add(parts[0])
        count += 1
        if len(batch) >= 5000:
            con.executemany("UPDATE voters SET name_c=?,father_c=?,addr_c=? WHERE rowid=?", batch)
            batch = []
    if batch:
        con.executemany("UPDATE voters SET name_c=?,father_c=?,addr_c=? WHERE rowid=?", batch)
    con.commit()
    con.close()
    print("Ready", count, flush=True)

def load_all():
    global STATE
    DIR.mkdir(parents=True, exist_ok=True)
    if not IDS:
        STATE = "DRIVE_FILE_ID ঘর খালি"
        return
    for i, fid in enumerate(IDS):
        try:
            STATE = "ডাউনলোড হইতেছে " + fid[:8]
            tmp = DIR / ("db" + str(i) + ".tmp")
            dest = DIR / ("db" + str(i) + ".db")
            download(fid, tmp)
            STATE = "নাম সাজানো হইতেছে, সাইজ " + str(tmp.stat().st_size)
            prepare(tmp)
            tmp.rename(dest)
            STATE = "লোড শেষ"
        except Exception as e:
            STATE = "সমস্যা: " + str(e)
            print("Load failed", e, flush=True)

async def load_saved(app):
    threading.Thread(target=load_all, daemon=True).start()

def db_files():
    return sorted(DIR.glob("*.db")) if DIR.exists() else []

def buttons(items, prefix):
    return InlineKeyboardMarkup([[InlineKeyboardButton(item, callback_data=prefix + ":" + str(i))] for i, item in enumerate(items)])

async def start(update, context):
    context.user_data.clear()
    ds = sorted(AREAS.keys())
    if not ds:
        await update.message.reply_text("নাম লিখে পাঠাও")
    else:
        await update.message.reply_text("-- জেলা সিলেক্ট করুন --", reply_markup=buttons(ds, "d"))

async def on_button(update, context):
    q = update.callback_query
    await q.answer()
    kind, idx = q.data.split(":")
    idx = int(idx)
    if kind == "d":
        d = sorted(AREAS.keys())[idx]
        context.user_data["district"] = d
        await q.edit_message_text("-- উপজেলা সিলেক্ট করুন --", reply_markup=buttons(sorted(AREAS[d]), "u"))
    elif kind == "u":
        d = context.user_data["district"]
        u = sorted(AREAS[d])[idx]
        context.user_data["upazila"] = u
        uns = sorted(AREAS[d][u])
        if uns:
            await q.edit_message_text("-- ইউনিয়ন/এলাকা সিলেক্ট করুন --", reply_markup=buttons(["সব এলাকা"] + uns, "un"))
        else:
            context.user_data["union"] = ""
            await q.edit_message_text("নাম লিখে পাঠাও")
    else:
        d = context.user_data["district"]
        u = context.user_data["upazila"]
        un = (["সব এলাকা"] + sorted(AREAS[d][u]))[idx]
        context.user_data["union"] = "" if un == "সব এলাকা" else un
        await q.edit_message_text("জেলা: " + d + "\nউপজেলা: " + u + "\nএলাকা: " + un + "\n\nনাম লিখে পাঠাও। পিতার নামসহ লিখতে পারো, মাঝখানে কমা দিয়া। ঠিকানাসহ খুঁজতে নামের পরে @ দিয়া ঠিকানা লিখো।")

async def status(update, context):
    if update.effective_user.id == ADMIN_ID:
        total = 0
        for p in db_files():
            con = sqlite3.connect("file:" + str(p) + "?mode=ro", uri=True)
            total += con.execute("SELECT COUNT(*) FROM voters").fetchone()[0]
            con.close()
        await update.message.reply_text("মোট " + str(total) + " জন। অবস্থা: " + STATE)

def search(text, area):
    digits = text.translate(BN).replace(" ", "").replace("-", "")
    addr_q = ""
    if "@" in text:
        text, addr_q = [x.strip() for x in text.split("@", 1)]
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
            if addr_q:
                parts.append("addr_c LIKE ?")
                params.append("%" + exact(addr_q) + "%")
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
        await update.message.reply_text("লিস্ট এখনো লোড হয়নি। অবস্থা: " + STATE)
        return
    text = update.message.text.strip()
    area = {k: context.user_data.get(k, "") for k in ["district", "upazila", "union"]}
    results, total = search(text, area)
    if not results:
        await update.message.reply_text("পাওয়া যায়নি। বানান বদলে বা ঠিকানা ছোট করে আবার চেষ্টা করো।")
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
