import json
r=json.load(open('results.json'));L=sorted([o for o in r['offers'] if o[0].startswith('from_in')],key=lambda o:o[8]);seen={}
print("PRB n",len(L))
for o in L:
    k=(o[0],o[1])
    if k not in seen:
        seen[k]=1;print("PRB",o[0],o[1],o[3],o[4],o[8],o[9],"stops",o[10],o[11],"wait",o[20],o[21],"pair" if o[23] else "",o[24],o[26])
