import urllib.request
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
def get(name,url,hdr=None):
    h=dict(H); h.update(hdr or {})
    try:
        r=urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=15); b=r.read()
        print(f"OK  {name}: {r.status} len={len(b)} :: {b[:200]!r}")
    except Exception as e: print(f"ERR {name}: {e}")
get("tsdb_v2_rpl","https://www.thesportsdb.com/api/v2/json/3/eventsnextleague.php?id=4356")
get("tsdb_v2_day","https://www.thesportsdb.com/api/v2/json/3/eventsday.php?d=2026-12-06&s=Soccer")
get("flashscore_feed","https://local-global.flashscore.ninja/2/x/feed/f_1_0_3_ru_1",{"x-fsign":"SW9D1eZo"})
get("flashscore_sport","https://d.flashscore.com/x/feed/f_1_0_3_en_1",{"x-fsign":"SW9D1eZo"})
get("openligadb_bl2","https://api.openligadb.de/getmatchdata/bl2/2026")
