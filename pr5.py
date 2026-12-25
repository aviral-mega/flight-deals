import flight_tracker as f,time,datetime as dt
d=f.today_gst();v=dict(id='v',al='VJ',air='Vietjet',codes=['VJ'],t='Vietjet sale',src='M',u='https://n',d=str(d),home=True,tm=dict(till=str(d),t1='2027-01-04',t2='2027-10-31',p=8999,cur='INR',ow=True,notax=False,mk='India'))
f.load_sales=lambda:[v];st=f.load_json('state.json',{});sec=f.load_secrets();t=time.time()
f.check_sales({},st,{},lambda a,b:f.custom_search(a,b,secrets=sec,log=lambda *z:None),lambda *a:print("PRB",*a))
print("PRB",st['sales_fit'],round(time.time()-t))
