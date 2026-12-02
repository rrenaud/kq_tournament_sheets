import csv, glob, os, re, sys
root = sys.argv[1]; dry = '--dry' in sys.argv
KEEP = re.compile(r'^(Challonge.*|Teams|Teams_Free_Agents|Teams_old|Teams_and_pools|Team_Sheet.*|Team_Signups|KQ_Team_Signup|Signup|Sign_Ups|Sign_Up|Sheet1|Registration|Still_need_to_register|Distributed_Groups|December_2026|.*Team_List|Hype_List|Teams_and_Players|Registered_Teams|Names|Pool_[A-Z]|Hive_City_Classic_2021)\.csv$', re.I)
HDR = re.compile(r'contact|e-?mail|phone|venmo|paypal|cash ?app|paid|t-?shirt|shirt|flight arrival|arrival|going where|dietary|address|point of contact', re.I)
NOT_HDR = re.compile(r'click here|^\s*\$|^\s*(yes|no)\b', re.I)  # link labels, prices, answers that mention a keyword
def is_header(v):
    # a column label: starts with a keyword ("Contact Info", "Shirt Size") or is a
    # question/label ending in ? or : ("Did you preorder a shirt?"); not a note,
    # a player cell like "Nick (No T-Shirt)", a link label, a price or an answer
    v = v.strip()
    if len(v) >= 60 or NOT_HDR.search(v) or not HDR.search(v): return False
    return bool(HDR.match(v.lstrip(' *#-')) or v.endswith(('?', ':')))
PII = [re.compile(p, re.I) for p in [
    r'[\w.+-]+@[\w-]+\.[\w.]+',                       # email
    r'\(?\b\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}\b',       # phone
    r'\b[\w.]{2,32}#\d{4}\b',                          # old discord tag
    r'\b(discord|disc|insta|instagram|twitter|ig|fb|facebook)\s*[:@-]\s*@?[\w.]+',
    r'\b(venmo|paypal|cash ?app|zelle)[ \t]*[:@-][ \t]*[@$]?[\w.-]+',                # payment handle
    r'(https?://)?(www\.)?(paypal\.me|venmo\.com|cash\.app)/[\w./-]+']]       # payment link
stats = dict(deleted=0, kept=0, cols=0, cells=0)
for d in sorted(glob.glob(f'{root}/*/')):
    for f in sorted(glob.glob(d + '*.csv')):
        if not KEEP.match(os.path.basename(f)):
            stats['deleted'] += 1; print('DEL ', f[len(root)+1:]) if dry else os.remove(f); continue
        stats['kept'] += 1
        rows = list(csv.reader(open(f, newline='')))
        dead = set()
        for r in rows:
            hits = {i for i, v in enumerate(r) if is_header(v)}
            for i in hits - dead: print(f'  col {i} "{r[i].strip()[:30]}" in {f[len(root)+1:]}'); stats['cols'] += 1
            for i in dead:
                if i < len(r) and r[i].strip(): r[i] = ''; stats['cells'] += 1
            dead |= hits
        for r in rows:
            for i, v in enumerate(r):
                nv = v
                for p in PII: nv = p.sub('', nv)
                if nv != v: r[i] = nv.strip(' ,;/') ; stats['cells'] += 1
        if not dry: csv.writer(open(f, 'w', newline='')).writerows(rows)
    if not dry:
        for x in glob.glob(d + 'raw/*.xlsx'): os.remove(x)
print(stats)
