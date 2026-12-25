import urllib.request,urllib.parse,re,html,time
def g(u):
    r=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0 (compatible; fare-sale-reader/1.0)","Accept-Language":"en"})
    x=urllib.request.urlopen(r,timeout=20);return x.geturl(),x.read().decode('utf-8','replace')
for t in ["Jazeera Airways Launches New Year Sale with Up to 30% Off All Seats on All Flights","Vietjet Celebrates 15 Years With Three-Day Anniversary Sale For Indian Travellers"]:
    try:
        u,x=g("https://www.bing.com/news/search?"+urllib.parse.urlencode({"q":t,"format":"rss"}))
        it=re.findall(r"<item>(.*?)</item>",x,re.S);print("PRB bing",len(it))
        for i in it[:4]:
            i=html.unescape(i);print("PRB   ",re.sub(r"\s+"," ",re.sub(r"<News:Image>.*","",i,flags=re.S))[:700])
    except Exception as e:print("PRB bing ERR",e)
for u in ["https://timeskuwait.com/jazeera-airways-launches-new-year-sale-with-up-to-30-off-all-seats-on-all-flights/","https://menafn.com/1112160657/Vietjet-Celebrates-15-Years-With-Three-Day-Anniversary-Sale-For-Indian-Travellers"]:
    try:
        v,x=g(u);s=re.sub(r"\s+"," ",html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>"," ",x,flags=re.S)))
        i=s.lower().find("sale");print("PRB page",u[:40],len(x));
        for q in re.split(r"(?<=[.!?]) ",s):
            if re.search(r"\b(20\d\d|January|February|October|November|December)\b",q) and re.search(r"\b(book|sale|travel|valid|available|fares?)\b",q,re.I):print("PRB     >",q[:400])
    except Exception as e:print("PRB page ERR",u[:40],e)
