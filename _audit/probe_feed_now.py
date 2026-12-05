import time

import requests

BASE = "https://local-global.flashscore.ninja/2/x/feed/"
H = {"x-fsign": "SW9D1eZo", "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

LEAGUES = {
    "RUSSIA: Premier League": "РПЛ",
    "SPAIN: LaLiga": "Ла Лига",
    "ENGLAND: Premier League": "АПЛ",
    "NETHERLANDS: Eredivisie": "Эредивизи",
    "ITALY: Serie A": "Серия А",
    "GERMANY: Bundesliga": "Бундеслига",
    "FRANCE: Ligue 1": "Лига 1",
}

SEP = "\u00ac"
KV = "\u00f7"
BLOCK = SEP + "~"


def fields(block):
    out = {}
    for part in block.split(SEP):
        i = part.find(KV)
        if i > 0 and part[:i] not in out:
            out[part[:i]] = part[i + 1:]
    return out


def fetch(sid):
    r = requests.get(BASE + f"f_{sid}_0_3_en_1", headers=H, timeout=40)
    return r.status_code, r.text


now = int(time.time())
for sid in (1, 40, 41):
    code, body = fetch(sid)
    blocks = [b for b in body.split(BLOCK) if b.strip()]
    print(f"feed {sid}: HTTP {code}, blocks={len(blocks)}, len={len(body)}")
    if code != 200:
        continue
    titles, zs = [], []
    for b in blocks[:400]:
        f = fields(b)
        if "ZA" in f:
            zs.append(f["ZA"])
        if "AE" in f and "AF" in f:
            titles.append(f"{f['AE']} — {f['AF']} @{f.get('AD')} state={f.get('AB')} score={f.get('AG')}:{f.get('AH')}")
    print("  sample ZA:", zs[:8])
    print("  league matches:", [z for z in zs if z in LEAGUES])
    print("  sample matches:", titles[:5])
    if sid in (40, 41):
        kinds = [f for f in (fields(b) for b in blocks) if "ZA" in f and "AE" not in f and "ZN" in f]
        print("  winter events:", len(kinds), [(k.get("ZA", "")[:50], k.get("ZN", "")[:20]) for k in kinds[:4]])
