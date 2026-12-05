import urllib.request
H={"User-Agent":"Mozilla/5.0","x-fsign":"SW9D1eZo"}
u="https://local-global.flashscore.ninja/2/x/feed/f_41_0_3_en_1"
t=urllib.request.urlopen(urllib.request.Request(u,headers=H),timeout=20).read().decode("utf-8","ignore")
t=t.replace("\u00ac","|").replace("\u00f7",":")
print(t[:1500].encode("ascii","replace").decode())
