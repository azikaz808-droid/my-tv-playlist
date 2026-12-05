import urllib.request, json
def get(name,url,hdr=None):
    h={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
    if hdr: h.update(hdr)
    try:
        r=urllib.request.urlopen(urllib.request.Request(url,headers=h),timeout=12); b=r.read()
        print(f"OK  {name}: {r.status} len={len(b)} :: {b[:180]!r}")
    except Exception as e: print(f"ERR {name}: {e}")
get("fis_v1_root","https://api.fis-ski.com/v1/")
get("fis_cal","https://api.fis-ski.com/v1/calendar?season=2027&discipline=CC&gender=all")
get("fis_cal2","https://api.fis-ski.com/calendar?season=2027")
get("fis_site","https://www.fis-ski.com/DB/general/calendar-results.html?seasoncode=2027")
get("ibu_root","https://biathlonresults.com/modules/sportapi/api/")
get("ibu_events","https://biathlonresults.com/modules/sportapi/api/Events?SeasonId=2526")
get("ibu_events2","https://biathlonresults.com/modules/sportapi/api/Events?SeasonId=2526&SportId=1")
get("espn_ua","https://site.api.espn.com/apis/site/v2/sports/soccer/rus.1/scoreboard")
