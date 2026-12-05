import urllib.request, re, sys
sys.stdout.reconfigure(encoding="utf-8", errors="replace")
H={"User-Agent":"Mozilla/5.0","x-fsign":"SW9D1eZo"}
t=urllib.request.urlopen(urllib.request.Request("https://local-global.flashscore.ninja/2/x/feed/f_1_0_3_en_1",headers=H),timeout=25).read().decode("utf-8","ignore")
zas=[]
for b in t.split("\u00ac~"):
    if "\u00f7AE" in b: continue
    m=re.search(r"ZA\u00f7([^\u00ac]*)", b)
    if m and m.group(1) not in zas: zas.append(m.group(1))
want=[z for z in zas if re.match(r"(RUSSIA|SPAIN|ENGLAND|NETHERLANDS|ITALY|GERMANY|FRANCE|EUROPE|WORLD):", z)]
print("total", len(zas)); print("\n".join(want[:40]))
