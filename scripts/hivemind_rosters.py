import csv, glob, json, os, sys, time, urllib.request
out = sys.argv[1]; os.makedirs(f'{out}/raw', exist_ok=True)
def fetch_all(ep):
    cache = f'{out}/raw/{ep}.json'
    if os.path.exists(cache): return json.load(open(cache))
    url, rows = f'https://kqhivemind.com/api/tournament/{ep}/?format=json', []
    while url:
        d = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'kq-archive-script'}), timeout=60))
        rows += d['results']; url = d['next'] and 'https://kqhivemind.com' + d['next']
        time.sleep(1)
    json.dump(rows, open(cache, 'w')); return rows
T = {t['id']: t for f in glob.glob(f'{out}/raw/raw_tournaments_*.json') for t in json.load(open(f))['results']}
teams = {t['id']: t for t in fetch_all('team')}
players = fetch_all('player')
TODAY = '2026-11-25'
with open(f'{out}/tournaments.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['tournament_id','date','name','scene','link_type','num_teams','url'])
    nteams = {}
    for tm in teams.values(): nteams[tm['tournament']] = nteams.get(tm['tournament'], 0) + 1
    for t in sorted(T.values(), key=lambda t: (t['date'], t['id'])):
        w.writerow([t['id'], t['date'], t['name'], t['scene_name'], t['link_type'], nteams.get(t['id'], 0), f"https://kqhivemind.com/t/{t['scene_name']}/{t['slug']}"])
with open(f'{out}/rosters.csv', 'w', newline='') as f:
    w = csv.writer(f); w.writerow(['tournament_id','date','tournament','tournament_scene','team_id','team','player_id','player','player_scene','games','wins','losses'])
    n = 0
    for p in sorted(players, key=lambda p: (T.get(p['tournament'], {}).get('date', ''), p['tournament'], p['team'] or 0, p['name'])):
        t = T.get(p['tournament'], {}); 
        if t.get('date', '9') >= TODAY: continue
        st = {s['name']: s['value'] for s in p.get('stats') or []}
        w.writerow([p['tournament'], t.get('date'), t.get('name'), t.get('scene_name'), p['team'], teams.get(p['team'], {}).get('name', ''), p['id'], p['name'], p['scene'], st.get('games'), st.get('wins'), st.get('losses')]); n += 1
print('tournaments', len(T), 'teams', len(teams), 'player rows written', n)
