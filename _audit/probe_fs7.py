import urllib.request, re, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
H={"User-Agent":"Mozilla/5.0","x-fsign":"SW9D1eZo"}
t=urllib.request.urlopen(urllib.request.Request("https://local-global.flashscore.ninja/2/x/feed/f_1_0_3_en_1",headers=H),timeout=25).read().decode("utf-8","ignore")
blocks=t.split("\u00ac~")
cur=None; n=0
for b in blocks:
    fields={}
    for part in b.split("\u00ac"):
        if "\u00f7" in part:
            k,v=part.split("\u00f7",1); fields.setdefault(k,v)
    if "ZA" in fields and "AE" not in fields:
        cur=fields["ZA"]
    if "AE" in fields and "AF" in fields:
        if cur and ("ENGLAND: Premier League" in cur or "GERMANY: Bundesliga" in cur or "SPAIN" in cur):
            print(cur,"|",fields.get("AE"),"vs",fields.get("AF"),"| AD",fields.get("AD"),"| AB",fields.get("AB"),"| keys",list(fields.keys())[:14]); n+=1
            if n>=6: break
