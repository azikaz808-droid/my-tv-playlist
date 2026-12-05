import urllib.request, sys
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","x-fsign":"SW9D1eZo"}
def probe(sid):
    url=f"https://local-global.flashscore.ninja/2/x/feed/f_{sid}_0_3_en_1"
    try: b=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=10).read()
    except Exception as e: return None
    t=b.decode("utf-8","ignore")
    if len(b)<50: return None
    low=t.lower()
    if "biathlon" in low or "ski jumping" in low or "cross-country" in low or "alpine" in low:
        return (sid,len(b),t[:100].encode('ascii','replace').decode())
    return None
for sid in range(31,95):
    r=probe(sid)
    if r: print(r); sys.stdout.flush()
print("done")
