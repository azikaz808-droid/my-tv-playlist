import urllib.request, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
H={"User-Agent":"Mozilla/5.0","x-fsign":"SW9D1eZo","Accept-Encoding":"identity"}
for sid in (40,41):
    u=f"https://local-global.flashscore.ninja/2/x/feed/f_{sid}_0_3_en_1"
    t=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20).read().decode("utf-8","ignore")
    print("== feed",sid,"len",len(t))
    ev=0
    for b in t.split("\u00ac~")[:80]:
        if not b.strip(): continue
        f={}
        for part in b.split("\u00ac"):
            i=part.find("\u00f7")
            if i>0: f.setdefault(part[:i],part[i+1:])
        if "AE" in f: continue
        za=f.get("ZA")
        if not za: continue
        print("  ZA:",za,"| ZN",f.get("ZN"),"| ZAF",f.get("ZAF"),"| QMN",f.get("QMN"),"| MNM",f.get("MNM"))
        ev+=1
        if ev>=4: break
