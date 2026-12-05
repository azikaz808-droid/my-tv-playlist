import urllib.request, sys
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","x-fsign":"SW9D1eZo"}
def probe(sid):
    url=f"https://local-global.flashscore.ninja/2/x/feed/f_{sid}_0_3_en_1"
    try:
        b=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=12).read()
    except Exception as e:
        return f"id={sid} ERR {e}"
    txt=b.decode("utf-8","ignore")
    hits=[k for k in ("Biathlon","Ski","World Cup","Cross") if k.lower() in txt.lower()]
    return f"id={sid} len={len(b)} hits={hits} head={txt[:80].encode('ascii','replace').decode()}"
for sid in list(range(1,31)):
    print(probe(sid)); sys.stdout.flush()
