import csv, re, sys, openpyxl
src, outdir = sys.argv[1], sys.argv[2]
wb = openpyxl.load_workbook(src, data_only=True)
for ws in wb:
    name = re.sub(r'[^A-Za-z0-9._-]+', '_', ws.title).strip('_') or 'sheet'
    rows = [[('' if v is None else v) for v in r] for r in ws.iter_rows(values_only=True)]
    while rows and not any(str(v).strip() for v in rows[-1]): rows.pop()
    if rows:
        w = max(max((i+1 for i,v in enumerate(r) if str(v).strip()), default=0) for r in rows)
        rows = [r[:w] for r in rows]
    with open(f'{outdir}/{name}.csv', 'w', newline='') as f:
        csv.writer(f).writerows(rows)
    print(f'  {name}.csv {len(rows)} rows')
