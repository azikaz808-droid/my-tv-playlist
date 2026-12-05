import urllib.request, re, json, sys
H={"User-Agent":"Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}
u="https://www.biathlonworld.com/calendar"
b=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=25).read().decode("utf-8","ignore")
print("len", len(b))
m=re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', b, re.S)
print("next_data:", bool(m))
if m:
    d=json.loads(m.group(1))
    s=json.dumps(d)[:0]
    # find arrays of events
    def walk(o,path="",out=None,depth=0):
        if out is None: out=[]
        if depth>6: return out
        if isinstance(o,dict):
            for k,v in o.items(): walk(v,path+"/"+k,out,depth+1)
        elif isinstance(o,list) and o and isinstance(o[0],dict):
            keys=set(o[0].keys())
            if {"StartDate"} & keys or {"startDate"} & keys:
                out.append((path,len(o),list(keys)[:8]))
            for i,v in enumerate(o[:3]): walk(v,path+f"[{i}]",out,depth+1)
        return out
    for p,n,k in walk(d)[:10]: print(p,n,k)
