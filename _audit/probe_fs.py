import urllib.request
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","x-fsign":"SW9D1eZo"}
for sid in [1,12,95,96,97,98,99,100,101,102,103,104]:
    url=f"https://local-global.flashscore.ninja/2/x/feed/f_{sid}_0_3_en_1"
    try:
        b=urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=12).read()
        txt=b.decode("utf-8","ignore")
        print(f"id={sid} len={len(b)} head={txt[:120]!r}")
    except Exception as e:
        print(f"id={sid} ERR {e}")
