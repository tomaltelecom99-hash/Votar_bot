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
        parts = [clean(x) for x in str(a or "").split(",") if clean(x)]
        d = parts[-1] if len(parts) >= 3 else ""
        u = parts[-2] if len(parts) >= 3 else "সব উপজেলা"
        un = parts[0] if len(parts) >= 3 else ""
        if d:
            AREAS.setdefault(d, {}).setdefault(u, set())
            if un:
                AREAS[d][u].add(un)
    print("Ready", len(rows))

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
        await update.message.reply_text("নাম লিখে পাঠাও। পিতার নামসহ: নাম
