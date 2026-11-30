#!/bin/bash
# usage: export_sheet.sh <sheet_id> <outdir> ; writes <outdir>/<tab>.csv (formatted values) + raw/<id>.xlsx
set -u; id=$1; d=$2; X=$(dirname "$0")/xlsx2csv.py; PY=${PY:-$HOME/envs/pytorch/bin/python}
mkdir -p "$d/raw"; rm -f "$d"/*.csv
curl -sL -o "$d/raw/$id.xlsx" "https://docs.google.com/spreadsheets/d/$id/export?format=xlsx"
file "$d/raw/$id.xlsx" | grep -qE 'Zip|Excel|OOXML' || { echo "FAIL $id"; rm -rf "$d"; exit 1; }
curl -sL "https://docs.google.com/spreadsheets/d/$id/htmlview" | grep -oE '\{name: "[^"]*", pageUrl: "[^"]*gid=[0-9]+' \
 | sed -E 's/.*name: "([^"]*)".*gid=([0-9]+)/\2\t\1/' > "$d/raw/tabs.tsv"
while IFS=$'\t' read -r gid name; do
  name=$(printf '%b' "$name"); f=$(echo "$name" | sed -E 's/[^A-Za-z0-9._-]+/_/g; s/^_+|_+$//g'); [ -z "$f" ] && f=sheet_$gid
  curl -sL -o "$d/$f.csv" "https://docs.google.com/spreadsheets/d/$id/export?format=csv&gid=$gid"; sleep 1
done < "$d/raw/tabs.tsv"
# tabs missing from htmlview (hidden): fall back to xlsx values
tmp=$(mktemp -d); $PY -I "$X" "$d/raw/$id.xlsx" "$tmp" >/dev/null
for f in "$tmp"/*.csv; do b=$(basename "$f"); [ -e "$d/$b" ] || { cp "$f" "$d/$b"; echo "  (xlsx fallback) $b"; }; done; rm -rf "$tmp"
find "$d" -maxdepth 1 -name '*.csv' -size 0 -delete
echo "OK $d: $(ls "$d"/*.csv | wc -l) tabs"
