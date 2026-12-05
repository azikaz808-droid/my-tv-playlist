import urllib.request, re
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
u="https://www.fis-ski.com/DB/general/calendar-results.html?seasoncode=2027&categorycode=WC&sectorcode=CC&gendercode=&disciplinecode=&place=&nationcode=&skiingdistance="
try:
    b=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=30).read().decode("utf-8","ignore")
    print("len",len(b))
    # find rows with dates
    rows=re.findall(r'<div class="[^"]*event-row[^"]*".{0,4000}?</div>', b, re.S)
    print("rows", len(rows))
    idx=b.find("event-row")
    print(b[idx-300:idx+1500].replace("\n"," ")[:1800] if idx>0 else "no event-row")
except Exception as e:
    print("ERR", e)
