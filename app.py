import re, unicodedata

CONS = r'[ক-হড়ঢ়য়]'
CLUSTER = CONS + r'(?:্' + CONS + r')*(?:্য|্র)?'
PRE = r'(?<![ক-হড়ঢ়য়্])'  # কার-চিহ্নের আগে ব্যঞ্জন নেই মানেই সেটা ভুল জায়গায়

def fix_bengali(text):
    text = text.replace('\u25cc', '')  # ভাঙা লেখার ◌ চিহ্ন বাদ
    text = re.sub(PRE + r'ে(' + CLUSTER + r')া', r'\1ো', text)   # ে + মা = মো
    text = re.sub(PRE + r'ে(' + CLUSTER + r')ৗ', r'\1ৌ', text)
    text = re.sub(PRE + r'([িেৈ])(' + CLUSTER + r')', r'\2\1', text)
    return unicodedata.normalize('NFC', text)
