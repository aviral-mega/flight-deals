import json,datetime as dt,sales
it=json.load(open('docs/sales.json'))['items'];now=dt.datetime.now(dt.timezone.utc)
for x in it:
    print("PRB links",x["air"],sales.article_links(x))
print("PRB turned",[x["air"] for x in sales.enrich(it,now)])
print("PRB",json.dumps([dict(x,u="") for x in it],ensure_ascii=False))
