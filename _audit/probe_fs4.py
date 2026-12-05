import urllib.request, sys, re, datetime
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36","x-fsign":"SW9D1eZo"}
def feed(sid):
    url=f"https://local-global.flashscore.ninja/2/x/feed/f_{sid}_0_3_en_1"
    return urllib.request.urlopen(urllib.request.Request(url,headers=H),timeout=20).read().decode("utf-8","ignore")
for sid in (41,40):
    t=feed(sid)
    blocks=[b for b in t.split("¬~") if "AA÷" in b]
    print(f"=== sid {sid} blocks={len(blocks)}")
    # leagues
    leagues=[]
    for b in blocks:
        m=re.search(r"ZA÷([^¬]*)", b)
        if m and m.group(1) not in leagues: leagues.append(m.group(1))
    print("leagues:", leagues[:12])
    for b in blocks[:3]:
        fields=dict()
        for part in b.split("¬"):
            if "÷" in part:
                k,v=part.split("÷",1); fields[k]=v
        ts=fields.get("AD","")
        when=datetime.datetime.utcfromtimestamp(int(ts)).strftime("%Y-%m-%d %H:%M UTC") if ts.isdigit() else "?"
        print(" block:", {k:fields.get(k) for k in ("ZA","AA","AD","AE","AF","AB","XT","KP") if k in fields}, "->", when)
