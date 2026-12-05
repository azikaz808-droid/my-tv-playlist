import urllib.request
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","Accept":"application/json"}
def get(name,url):
    try:
        r=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=15); b=r.read()
        print(f"OK  {name}: {r.status} len={len(b)} :: {b[:150]!r}")
    except Exception as e: print(f"ERR {name}: {e}")
get("openligadb","https://api.openligadb.de/getmatchdata/bl1/2026")
get("sofascore","https://api.sofascore.com/api/v1/sport/football/scheduled-events/2026-12-06")
get("tsdb3","https://www.thesportsdb.com/api/v1/json/3/eventsday.php?d=2026-12-06&s=Soccer")
get("fifa","https://api.fifa.com/api/v3/calendar/matches?count=10")
get("wikipedia","https://ru.wikipedia.org/api/rest_v1/page/summary/%D0%A0%D0%9F%D0%9B")
get("flashscore","https://www.flashscore.com/")
