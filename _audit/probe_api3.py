import urllib.request, re
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
def grab(url):
    return urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=20).read().decode("utf-8","ignore")
try:
    h=grab("https://www.fis-ski.com/DB/general/calendar-results.html?seasoncode=2027")
    urls=sorted(set(re.findall(r'["\'](/?[A-Za-z0-9_\-./]*\.json[^"\']*)["\']', h)))[:15]
    print("FIS json refs:", urls)
    api=sorted(set(re.findall(r'https?://[A-Za-z0-9._\-]+/[A-Za-z0-9._\-/]*api[A-Za-z0-9._\-/]*', h)))[:15]
    print("FIS api refs:", api)
except Exception as e: print("FIS ERR", e)
try:
    h=grab("https://www.biathlonworld.com/calendar")
    keys=set(re.findall(r'x-api-key["\']?\s*[:=]\s*["\']([A-Za-z0-9_\-]{8,})', h))
    print("IBU keys:", keys)
    api=sorted(set(re.findall(r'https?://[A-Za-z0-9._\-]+/[A-Za-z0-9._\-/]*sportapi[A-Za-z0-9._\-/]*', h)))[:10]
    print("IBU api refs:", api)
    js=sorted(set(re.findall(r'src="([^"]+\.js[^"]*)"', h)))[:10]
    print("IBU js:", js)
except Exception as e: print("IBU ERR", e)
