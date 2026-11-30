import csv, glob, os, re, sys
root = sys.argv[1]; dry = '--dry' in sys.argv
KEEP = re.compile(r'^(Challonge.*|Teams|Teams_Free_Agents|Teams_old|Teams_and_pools|Team_Sheet.*|Team_Signups|KQ_Team_Signup|Signup|Sign_Ups|Sheet1|Registration|Still_need_to_register|Distributed_Groups|December_2026|Team_List|Hype_List)\.csv$')
HDR = re.compile(r'contact|e-?mail|phone|venmo|paypal|cash ?app|paid|t-?shirt|dietary|address|point of contact|need housing', re.I)
PII = [re.compile(p, re.I) for p in [
    r'[\w.+-]+@[\w-]+\.[\w.]+',                       # email
    r'\(?\b\d{3}\)?[\s.-]*\d{3}[\s.-]*\d{4}\b',       # phone
    r'\b[\w.]{2,32}#\d{4}\b',                          # old discord tag
    r'\b(discord|disc|insta|instagram|twitter|ig|fb|facebook)\s*[:@-]\s*@?[\w.]+']]
stats = dict(deleted=0, kept=0, cols=0, cells=0)
for d in sorted(glob.glob(f'{root}/*/')):
    for f in sorted(glob.glob(d + '*.csv')):
        if not KEEP.match(os.path.basename(f)):
            stats['deleted'] += 1; print('DEL ', f[len(root)+1:]) if dry else os.remove(f); continue
        stats['kept'] += 1
        rows = list(csv.reader(open(f, newline='')))
        dead = set()
        for r in rows:
            hits = {i for i, v in enumerate(r) if len(v) < 40 and HDR.search(v)}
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
