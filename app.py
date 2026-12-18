# -*- coding: utf-8 -*-
"""
Voter info Telegram bot — একসাথে অনেক database, Google Drive থেকে আসবে।
কোনো pip install লাগবে না, শুধু Python থাকলেই চলবে।

আগে voters.db ফাইলটা Google Drive-এ আপলোড করে শেয়ারিং
"Anyone with the link" করে দাও, তারপর লিংক থেকে FILE_ID নাও।
লিংক দেখতে এমন: https://drive.google.com/file/d/FILE_ID/view

চালানো (যত খুশি DB, কমা দিয়ে আলাদা করে):
  BOT_TOKEN=তোমার_টোকেন DRIVE_FILE_IDS=নাম1:FILE_ID1,নাম2:FILE_ID2 python bot_multi_db.py
  যেমন: DRIVE_FILE_IDS=mymensingh10:abc123,gaffargaon:def456

বট প্রথমবার চালু হলে Drive থেকে সব DB ডাউনলোড করে databases/ ফোল্ডারে
রেখে দেবে, এরপর সবগুলোতে একসাথে সার্চ করবে। নিজের কাছে DB ফাইল থাকলে
সরাসরি databases/ ফোল্ডারে রেখে দিলেও হবে।
"""
import json
import os
import sqlite3
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

DB_DIR = Path(__file__).parent / "databases"
MAX_RESULTS = 10

def db_files():
    files = sorted(DB_DIR.glob("*.db")) if DB_DIR.exists() else []
    legacy = Path(__file__).parent / "voters.db"
    if legacy.exists():
        files.append(legacy)
    return files

def download(file_id, dest):
    url = ("https://drive.usercontent.google.com/download"
           f"?id={file_id}&export=download&confirm=t")
    print(f"Drive থেকে {dest.name} ডাউনলোড হচ্ছে...")
    tmp = dest.with_suffix(".db.part")
    with urllib.request.urlopen(url, timeout=300) as resp, open(tmp, "wb") as f:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            f.write(chunk)
    if tmp.stat().st_size < 1_000_000:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"{dest.name} ডাউনলোড হয়নি। Drive শেয়ারিং "
                         "'Anyone with the link' করা আছে কিনা দেখো।")
    tmp.rename(dest)

def ensure_databases():
    DB_DIR.mkdir(exist_ok=True)
    spec = os.environ.get("DRIVE_FILE_IDS", "").strip()
    if not spec:
        spec = os.environ.get("DRIVE_FILE_ID", "").strip()
        if spec:
            spec = "voters:" + spec
    for item in [x.strip() for x in spec.split(",") if x.strip()]:
        name, _, file_id = item.partition(":")
        if not file_id:
            name, file_id = f"db{abs(hash(item)) % 9999}", item
        dest = DB_DIR / (name if name.endswith(".db") else name + ".db")
        if not (dest.exists() and dest.stat().st_size > 1_000_000):
            download(file_id, dest)
    files = db_files()
    if not files:
        raise SystemExit("কোনো DB পাওয়া যায়নি। DRIVE_FILE_IDS দাও অথবা "
                         "databases/ ফোল্ডারে .db ফাইল রাখো।")
    print(f"{len(files)}টা database তৈরি: " + ", ".join(f.name for f in files))

BN_TO_EN = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

def normalize(text):
    return unicodedata.normalize("NFC", (text or "").strip())

def _search_one(db_path, q, digits):
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        if digits.isdigit() and len(digits) >= 6:
            rows = con.execute(
                "SELECT * FROM voters WHERE voter_no_en = ? LIMIT ?",
                (digits, MAX_RESULTS)).fetchall()
            return [dict(r) for r in rows], len(rows)
        if "," in q:
            name, father = [normalize(x) for x in q.split(",", 1)]
            where, params = "name LIKE ? AND father LIKE ?", (f"%{name}%", f"%{father}%")
        else:
            where, params = "name LIKE ?", (f"%{q}%",)
        rows = con.execute(
            f"SELECT * FROM voters WHERE {where} LIMIT ?",
            params + (MAX_RESULTS,)).fetchall()
        total = con.execute(
            f"SELECT COUNT(*) FROM voters WHERE {where}", params).fetchone()[0]
        return [dict(r) for r in rows], total
    finally:
        con.close()

def search(query):
    """সব DB-তে একসাথে খোঁজো; একই ভোটার দুই DB-তে থাকলে একবারই দেখাও।"""
    q = normalize(query).replace("،", ",")
    digits = q.translate(BN_TO_EN).replace(" ", "").replace("-", "")
    results, total, seen = [], 0, set()
    for db_path in db_files():
        rows, count = _search_one(db_path, q, digits)
        total += count
        for r in rows:
            if r["voter_no"] not in seen and len(results) < MAX_RESULTS:
                seen.add(r["voter_no"])
                results.append(r)
    return results, total

def format_record(r):
    return (f"নাম: {r['name']}\nভোটার নং: {r['voter_no']}\n"
            f"পিতা: {r['father']}\nমাতা: {r['mother']}\n"
            f"পেশা: {r['occupation']}, জন্ম তারিখ: {r['dob']}\n"
            f"ঠিকানা: {r['address']}")

def main():
    ensure_databases()
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN দাও, যেমন: BOT_TOKEN=তোমার_নতুন_টোকেন python bot.py")
    api = f"https://api.telegram.org/bot{token}"

    def call(method, params):
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"{api}/{method}", data=data, timeout=40) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send(chat_id, text):
        call("sendMessage", {"chat_id": chat_id, "text": text})

    print("Bot চালু হয়েছে... বন্ধ করতে Ctrl+C চাপো")
    offset = 0
    while True:
        try:
            for update in call("getUpdates", {"offset": offset, "timeout": 30}).get("result", []):
                offset = update["update_id"] + 1
                msg = update.get("message") or {}
                text = (msg.get("text") or "").strip()
                if not text:
                    continue
                chat_id = msg["chat"]["id"]
                if text.startswith("/start"):
                    send(chat_id, "নাম লিখে পাঠাও, আমি ভোটার তালিকা থেকে খুঁজে দেবো।\n"
                                  "ভোটার নং দিয়েও খোঁজা যাবে (বাংলা বা ইংরেজি অঙ্কে)।\n"
                                  "একই নামে অনেকজন থাকলে এভাবে লিখো: নাম, পিতার নাম")
                    continue
                results, total = search(text)
                if not results:
                    send(chat_id, f"“{text}” খুঁজে পাওয়া যায়নি। বানানটা দেখে আবার চেষ্টা করো।")
                    continue
                send(chat_id, f"{total} জন পাওয়া গেছে" +
                     (f", প্রথম {MAX_RESULTS} জন দেখাচ্ছি। নির্দিষ্ট করতে লিখো: নাম, পিতার নাম"
                      if total > MAX_RESULTS else ":"))
                for r in results:
                    send(chat_id, format_record(r))
        except Exception as e:
            print("Error:", e)
            time.sleep(5)

if __name__ == "__main__":
    main()
