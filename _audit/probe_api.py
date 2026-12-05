import json,sys,urllib.request
def get(name,url,hdr=None):
    req=urllib.request.Request(url,headers=hdr or {"User-Agent":"Mozilla/5.0 (Linux; Android 14; X96) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"})
    try:
        r=urllib.request.urlopen(req,timeout=15); b=r.read()
        print(f"{name}: HTTP {r.status} len={len(b)} :: {b[:200]!r}")
    except Exception as e:
        print(f"{name}: ERR {e}")
get("espn_rus","https://site.api.espn.com/apis/site/v2/sports/soccer/rus.1/scoreboard")
get("fis","https://api.fis-ski.com/v1/calendar?discipline=FS&season=2027&limit=3")
get("ibu","https://biathlonresults.com/modules/sportapi/api/Events?SeasonId=2627")
get("tsdb","https://www.thesportsdb.com/api/v1/json/3/eventsday.php?d=2026-12-06&s=Soccer")
