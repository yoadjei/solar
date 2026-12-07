from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
import asyncio, json, io, os
import re
import pandas as pd
from fastapi import FastAPI, HTTPException, UploadFile, File, Body
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from app.db import DATA_DIR, connect, initialise, settings
from app.engine.attribution import process
from app.sim.simulate import build, dispatch

ROOT=Path(__file__).resolve().parent.parent
MAX_INGEST_READINGS=5000
events: asyncio.Queue=asyncio.Queue()
replay={'running':False,'date':'2027-12-10','cursor':0,'cut':False,'fault':False,'task':None}
BASE_COLS=['ts','grid_status','e_grid_kwh','e_gen_kwh','e_pv_kwh','e_load_kwh','pv_available_kwh','fuel_l','true_tag']

def frame(source='simulated',period=None):
    with connect() as c:
        q="select r.*,a.tag,a.grid_kwh_avoided,a.diesel_kwh_avoided,a.diesel_l_avoided,a.savings_ghs,a.co2_kg_gross from readings r left join attributions a on a.reading_id=r.id where r.source=?"
        params=[source]
        if period:
            q+=" and r.ts like ?"; params.append(period+'%')
        return pd.read_sql_query(q,c,params=params,parse_dates=['ts'])

def recompute():
    s=settings()
    with connect() as c:
        d=pd.read_sql_query("select * from readings where source!='replay'",c)
        if d.empty:return
        out,flags=process(d,s)
        c.execute('delete from attributions'); c.execute('delete from flags')
        c.executemany('insert into attributions values(?,?,?,?,?,?,?)',[(int(r.id),r.tag,float(r.grid_kwh_avoided),float(r.diesel_kwh_avoided),float(r.diesel_l_avoided),float(r.savings_ghs),float(r.co2_kg_gross)) for r in out.itertuples()])
        c.executemany('insert into flags(reading_id,code,severity,message) values(?,?,?,?)',[(int(out.iloc[i].id),code,sev,msg) for i,code,sev,msg in flags])

def seed():
    initialise()
    with connect() as c:
        # Earlier local builds omitted the explicit source column; migrate those rows in place.
        migrated=c.execute("update readings set source='simulated' where source is null").rowcount
        count=c.execute('select count(*) from readings').fetchone()[0]
    if count:
        if migrated: recompute()
        return
    d=build()
    if not os.environ.get('VERCEL'):
        d.to_csv(ROOT/'data'/'reference_site_2027.csv',index=False)
    with connect() as c:
        rows=[(1,*[str(v) if col=='ts' else (None if pd.isna(v) else (float(v) if col not in ('grid_status','true_tag') else str(v))) for col,v in zip(BASE_COLS,r)]) for r in d[BASE_COLS].itertuples(index=False,name=None)]
        c.executemany("insert into readings(site_id,ts,grid_status,e_grid_kwh,e_gen_kwh,e_pv_kwh,e_load_kwh,pv_available_kwh,fuel_l,source,true_tag) values(?,?,?,?,?,?,?,?,?,'simulated',?)",rows)
    recompute()

def summary_for(d,period):
    if d.empty:return {}
    s=settings(); numeric=lambda col:pd.to_numeric(d[col],errors='coerce').fillna(0)
    pv=numeric('e_pv_kwh'); available=numeric('pv_available_kwh'); available=available.where(d.pv_available_kwh.notna(),pv)
    gross=numeric('co2_kg_gross').sum(); lca=available.sum()*s['pv_lca_g_per_kwh']/1000
    hours=len(d)*.25; monitoring=s['monitoring_kit_w']*hours/1000*s['grid_ef_kg_per_kwh']
    errors=d.tag.eq('excluded') if 'tag' in d else pd.Series(False,index=d.index)
    valid=len(d)-int(errors.sum()); gridcut=d.grid_status.eq('up')
    if period=='2027':expected=35040
    elif re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',period):expected=pd.Period(period,freq='M').days_in_month*96
    elif re.fullmatch(r'\d{4}-\d{2}-\d{2}',period):expected=96
    else:expected=max(len(d),1)
    outage_count=int(((~gridcut) & gridcut.shift(1,fill_value=True)).sum())
    savings_usd=numeric('savings_ghs').sum()/s['fx_ghs_per_usd']
    monthly_period=len(period)==7 and period!='2027'
    baseline_bill=s['baseline_annual_bill_usd']/12 if monthly_period else s['baseline_annual_bill_usd']
    baseline_emissions=s['baseline_annual_tco2e']/12 if monthly_period else s['baseline_annual_tco2e']
    return {'period':period,'intervals':len(d),'solar_available_kwh':round(available.sum(),2),'solar_used_kwh':round(pv.sum(),2),'solar_pct_load':round(pv.sum()/max(numeric('e_load_kwh').sum(),1)*100,1),'self_consumption_pct':round(pv.sum()/max(available.sum(),1)*100,1),'grid_displaced_kwh':round(numeric('grid_kwh_avoided').sum(),2),'diesel_displaced_kwh':round(numeric('diesel_kwh_avoided').sum(),2),'diesel_l_avoided':round(numeric('diesel_l_avoided').sum(),2),'fuel_used_l':round(numeric('fuel_l').sum(),2),'solar_during_outages_kwh':round(float(pv.where(~gridcut,0).sum()),2),'baseline_grid_kwh':round(float(numeric('e_load_kwh').where(gridcut,0).sum()),2),'baseline_gen_kwh':round(float(numeric('e_load_kwh').where(~gridcut,0).sum()),2),'grid_kwh':round(numeric('e_grid_kwh').sum(),2),'gen_kwh':round(numeric('e_gen_kwh').sum(),2),'load_kwh':round(numeric('e_load_kwh').sum(),2),'savings_ghs':round(numeric('savings_ghs').sum(),2),'savings_usd':round(savings_usd,2),'grid_savings_usd':round(numeric('grid_kwh_avoided').sum()*s['grid_tariff_ghs_per_kwh']/s['fx_ghs_per_usd'],2),'diesel_savings_usd':round(numeric('diesel_l_avoided').sum()*s['diesel_price_ghs_per_l']/s['fx_ghs_per_usd'],2),'baseline_annual_bill_usd':s['baseline_annual_bill_usd'],'baseline_period_bill_usd':baseline_bill,'actual_bill_usd':round(baseline_bill-savings_usd,2),'baseline_annual_tco2e':s['baseline_annual_tco2e'],'baseline_period_tco2e':baseline_emissions,'actual_tco2e':round(baseline_emissions-(gross-lca-monitoring)/1000,3),'grid_savings_ghs':round(numeric('grid_kwh_avoided').sum()*s['grid_tariff_ghs_per_kwh'],2),'diesel_savings_ghs':round(numeric('diesel_l_avoided').sum()*s['diesel_price_ghs_per_l'],2),'co2_gross_kg':round(gross,2),'grid_co2_kg':round(numeric('grid_kwh_avoided').sum()*s['grid_ef_kg_per_kwh'],2),'diesel_co2_kg':round(numeric('diesel_l_avoided').sum()*s['diesel_ef_kg_per_l'],2),'pv_lca_kg':round(lca,2),'monitoring_kg':round(monitoring,2),'co2_net_kg':round(gross-lca-monitoring,2),'co2_net_t':round((gross-lca-monitoring)/1000,3),'curtailed_kwh':round(max(0,available.sum()-pv.sum()),2),'curtailed_grid_up_kwh':round(float((available-pv).where(gridcut,0).sum()),2),'curtailed_grid_down_kwh':round(float((available-pv).where(~gridcut,0).sum()),2),'tip_kwh':round(float((available-pv).where(gridcut & d.ts.dt.hour.between(10,14),0).sum()),2),'outage_hours':round(float((~gridcut).sum()*.25),2),'outage_events':outage_count,'completeness_pct':round(valid/max(expected,1)*100,2),'excluded_intervals':int(errors.sum())}

@asynccontextmanager
async def lifespan(app):
    await asyncio.to_thread(seed)
    yield

deployed=bool(os.environ.get('VERCEL'))
app=FastAPI(
    title='Measured Solar',
    lifespan=lifespan,
    docs_url=None if deployed else '/docs',
    redoc_url=None if deployed else '/redoc',
    openapi_url=None if deployed else '/openapi.json',
)
app.mount('/static',StaticFiles(directory=ROOT/'app'/'static'),name='static')

@app.get('/',response_class=HTMLResponse)
def home(): return (ROOT/'app'/'static'/'index.html').read_text(encoding='utf-8')
@app.get('/api/site')
def site():
    with connect() as c:return dict(c.execute('select * from sites where id=1').fetchone())
@app.get('/api/summary')
def summary(period:str='2027'):
    if period=='2027':d=frame()
    elif re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',period):d=frame(period=period)
    else:raise HTTPException(400,'Use period=2027 or YYYY-MM')
    return summary_for(d,period)
@app.get('/api/monthly')
def monthly(year:int=2027):
    d=frame(); out=[]
    for m in range(1,13):
        part=d[d.ts.dt.year.eq(year)&d.ts.dt.month.eq(m)]
        x=summary_for(part,f'{year}-{m:02}') if not part.empty else {}
        out.append({'month':f'{year}-{m:02}',**x})
    return out
@app.get('/api/intervals')
def intervals(date:str='2027-12-10'):
    try:
        if pd.Timestamp(date).strftime('%Y-%m-%d')!=date:raise ValueError()
    except Exception:raise HTTPException(422,'date must be a valid YYYY-MM-DD value.')
    d=frame(period=date)
    with connect() as c:
        f=pd.read_sql_query("select r.ts, f.code, f.severity, f.message from flags f join readings r on r.id=f.reading_id where r.ts like ?",c,params=[date+'%'])
    by_ts={}
    for row in f.itertuples(index=False):
        ts=pd.Timestamp(row.ts).strftime('%Y-%m-%dT%H:%M:%S')
        by_ts.setdefault(ts,[]).append({'code':row.code,'severity':row.severity,'message':row.message})
    d['flags']=d.ts.dt.strftime('%Y-%m-%dT%H:%M:%S').map(lambda ts:by_ts.get(ts,[]))
    return d.replace({float('nan'):None}).to_dict(orient='records')
@app.post('/api/readings')
def ingest(payload:dict|list=Body(...)):
    items=payload if isinstance(payload,list) else payload.get('readings',[payload])
    if not isinstance(items,list) or len(items)>MAX_INGEST_READINGS:raise HTTPException(413,f'Ingest up to {MAX_INGEST_READINGS} readings per request.')
    items=sorted(items,key=lambda x:str(x.get('ts','')) if isinstance(x,dict) else '')
    results=[]
    gaps=[]
    with connect() as c:
        for item in items:
            if not isinstance(item,dict):raise HTTPException(422,'Each reading must be an object.')
            for key in ['grid_status','e_grid_kwh','e_gen_kwh','e_pv_kwh','e_load_kwh','pv_available_kwh','fuel_l','true_tag']:
                item.setdefault(key,None)
            if item.get('source')=='replay':table='replay_readings'
            else:table='readings'
            try:
                stamp=pd.Timestamp(item['ts'])
                if stamp.tzinfo is not None:stamp=stamp.tz_convert('UTC').tz_localize(None)
                if stamp.minute%15 or stamp.second or stamp.microsecond or stamp.nanosecond:raise ValueError()
                item['ts']=stamp.strftime('%Y-%m-%d %H:%M:%S')
            except Exception:raise HTTPException(422,'Each reading needs a valid ISO-8601 timestamp.')
            if item.get('source','upload') not in ('replay','upload'):raise HTTPException(422,'source must be upload or replay; simulated readings are generated by the reference simulator.')
            if item.get('grid_status') not in ('up','down',None):raise HTTPException(422,'grid_status must be up or down.')
            for key in ('e_grid_kwh','e_gen_kwh','e_pv_kwh','e_load_kwh','pv_available_kwh','fuel_l'):
                value=item.get(key)
                if value is not None and (isinstance(value,bool) or not isinstance(value,(int,float)) or not pd.notna(value) or abs(value)>1e12):raise HTTPException(422,f'{key} must be a finite number or null.')
            cols=['site_id','ts','grid_status','e_grid_kwh','e_gen_kwh','e_pv_kwh','e_load_kwh','pv_available_kwh','fuel_l','source','true_tag']
            vals=[1,item.get('ts'),item.get('grid_status'),item.get('e_grid_kwh'),item.get('e_gen_kwh'),item.get('e_pv_kwh'),item.get('e_load_kwh'),item.get('pv_available_kwh'),item.get('fuel_l'),item.get('source','upload'),item.get('true_tag')]
            try:c.execute(f"insert into {table}({','.join(cols)}) values({','.join('?' for _ in cols)})",vals)
            except Exception as ex:raise HTTPException(422,str(ex))
            results.append({'ts':item.get('ts'),'stored_as':table})
        for src in sorted({x.get('source','upload') for x in items if x.get('source')!='replay'}):
            stamps=sorted(x['ts'] for x in items if x.get('source','upload')==src)
            if len(stamps)<2:continue
            expected=pd.date_range(stamps[0],stamps[-1],freq='15min').strftime('%Y-%m-%d %H:%M:%S')
            present={r[0] for r in c.execute("select ts from readings where source=? and ts between ? and ?",(src,stamps[0],stamps[-1]))}
            for ts in expected:
                if ts not in present:
                    c.execute("insert or ignore into readings(site_id,ts,grid_status,e_grid_kwh,e_gen_kwh,e_pv_kwh,e_load_kwh,pv_available_kwh,fuel_l,source,true_tag) values(1,?,NULL,NULL,NULL,NULL,NULL,NULL,NULL,?,NULL)",(ts,src));gaps.append(ts)
        c.commit()
    if any(x.get('source')!='replay' for x in items):recompute()
    checked,quality_flags=process(pd.DataFrame(items),settings())
    by_index={i:[] for i in range(len(items))}
    for i,code,severity,message in quality_flags:by_index.setdefault(i,[]).append({'code':code,'severity':severity,'message':message})
    for i,result in enumerate(results):
        result.update({'tag':checked.iloc[i].tag,'flags':by_index.get(i,[])})
    return {'accepted':len(results),'placeholders_created':len(gaps),'results':results}
@app.post('/api/upload')
async def upload(file:UploadFile=File(...)):
    if not file.filename or not file.filename.lower().endswith('.csv'):raise HTTPException(415,'Upload a CSV file.')
    raw=await file.read(25_000_001)
    if len(raw)>25_000_000:raise HTTPException(413,'CSV exceeds the 25 MB upload limit.')
    try:d=pd.read_csv(io.BytesIO(raw))
    except Exception as ex:raise HTTPException(400,f'Invalid CSV: {ex}')
    if len(d)>MAX_INGEST_READINGS:raise HTTPException(413,f'CSV may contain at most {MAX_INGEST_READINGS} readings.')
    required=set(BASE_COLS)-{'true_tag'}
    if not required.issubset(d.columns):raise HTTPException(422,'CSV is missing required simulator columns.')
    d['source']='upload'
    result=ingest({'readings':d.astype(object).where(pd.notna(d),None).to_dict(orient='records')})
    return result
@app.get('/api/flags')
def flags(month:str='2027'):
    if month!='2027' and not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise HTTPException(422,'month must be YYYY or YYYY-MM.')
    with connect() as c:return [dict(r) for r in c.execute('select f.*,r.ts,r.source from flags f join readings r on r.id=f.reading_id where r.ts like ? order by r.ts',(month+'%',))]
@app.get('/api/validation')
def validation():
    d=frame(); clean=d[d.source.eq('simulated')]; matched=(clean.tag==clean.true_tag).mean() if len(clean) else 0
    with connect() as c:
        bal=c.execute("select count(*) from flags f join readings r on r.id=f.reading_id where f.code='BALANCE' and r.source='simulated'").fetchone()[0]
    annual=summary_for(clean,'2027')
    december=summary_for(clean[clean.ts.dt.month.eq(12)],'2027-12')
    dec10=summary_for(clean[clean.ts.dt.strftime('%Y-%m-%d').eq('2027-12-10')],'2027-12-10')
    targets=[
        ('Intervals',35040,annual['intervals'],0),('Solar available (kWh)',41654.2,annual['solar_available_kwh'],.005),
        ('Solar used (kWh)',36917.9,annual['solar_used_kwh'],.005),('Self-consumption (%)',88.6,annual['self_consumption_pct'],.005),
        ('Grid-displaced solar (kWh)',36589.4,annual['grid_displaced_kwh'],.005),('Diesel-displaced solar (kWh)',328.5,annual['diesel_displaced_kwh'],.005),
        ('Diesel avoided (L)',103.5,annual['diesel_l_avoided'],.005),('Grid energy (kWh)',22258.7,annual['grid_kwh'],.005),
        ('Generator energy (kWh)',823.4,annual['gen_kwh'],.005),('Generator fuel (L)',259.4,annual['fuel_used_l'],.005),
        ('Baseline grid (kWh)',58848.1,annual['baseline_grid_kwh'],.005),('Baseline generator (kWh)',1151.9,annual['baseline_gen_kwh'],.005),
        ('Curtailment, grid up (kWh)',4225.1,annual['curtailed_grid_up_kwh'],.005),('Curtailment, grid down (kWh)',511.2,annual['curtailed_grid_down_kwh'],.005),
        ('Outage hours',168.0,annual['outage_hours'],0),('Outage events',91,annual['outage_events'],0),
        ('Total savings (US$)',7247,annual['savings_usd'],.005),('Grid savings (US$)',7088,annual['grid_savings_usd'],.005),
        ('Diesel savings (US$)',159,annual['diesel_savings_usd'],.005),('Grid CO₂e (kg)',15111,annual['grid_co2_kg'],.005),
        ('Diesel CO₂e (kg)',277,annual['diesel_co2_kg'],.005),('PV lifecycle (kg)',1708,annual['pv_lca_kg'],.005),
        ('Monitoring (kg)',109,annual['monitoring_kg'],.005),('Net CO₂e (kg)',13572,annual['co2_net_kg'],.005),
        ('December solar used (kWh)',3248.6,december['solar_used_kwh'],.005),('December grid-displaced (kWh)',3192.3,december['grid_displaced_kwh'],.005),
        ('December diesel-displaced (kWh)',56.3,december['diesel_displaced_kwh'],.005),('December outage hours',18.25,december['outage_hours'],0),
        ('December savings (US$)',645.7,december['savings_usd'],.005),('December net CO₂e (kg)',1203.5,december['co2_net_kg'],.005),
        ('10 Dec grid-displaced (kWh)',51.1,dec10['grid_displaced_kwh'],.005),('10 Dec diesel-displaced (kWh)',28.5,dec10['diesel_displaced_kwh'],.005),
        ('10 Dec load (kWh)',166.5,dec10['load_kwh'],.005)]
    checks=[{'metric':name,'expected':float(expected),'actual':float(actual),'tolerance_pct':float(tolerance*100),'passed':bool(abs(actual-expected)<=1e-9 if tolerance==0 else abs(actual-expected)<=abs(expected)*tolerance)} for name,expected,actual,tolerance in targets]
    return {'intervals':len(clean),'attribution_accuracy_pct':round(matched*100,3),'balance_flags':bal,'expected':{'annual':{'solar_used_kwh':36917.9,'grid_displaced_kwh':36589.4,'diesel_displaced_kwh':328.5,'outage_hours':168,'outage_events':91,'savings_usd':7247,'net_co2_kg':13572},'december':{'solar_used_kwh':3248.6,'grid_displaced_kwh':3192.3,'diesel_displaced_kwh':56.3,'outage_hours':18.25,'savings_usd':645.7,'net_co2_kg':1203.5},'december_10':{'grid_displaced_kwh':51.1,'diesel_displaced_kwh':28.5,'load_kwh':166.5}},'actual':{**annual,'december':december,'december_10':dec10},'checks':checks}
@app.get('/api/settings')
def get_settings():
    with connect() as c:return [dict(r) for r in c.execute('select * from settings order by key')]
@app.put('/api/settings')
def put_settings(payload:dict):
    items=payload.get('settings',payload)
    with connect() as c:
        for k,v in items.items():
            if isinstance(v,bool) or not isinstance(v,(int,float)) or not (0<=v<1e9):raise HTTPException(422,f'Invalid numeric value for {k}')
            if k in ('fx_ghs_per_usd','gen_rating_kw','grid_tariff_ghs_per_kwh') and v==0:raise HTTPException(422,f'{k} must be greater than zero.')
            if k in ('gen_min_fraction','balance_tolerance_pct') and v>1:raise HTTPException(422,f'{k} must be at most one.')
            cur=c.execute('update settings set value=? where key=?',(v,k))
            if cur.rowcount==0:raise HTTPException(404,f'Unknown setting: {k}')
    recompute();return get_settings()
@app.get('/api/reports')
def list_reports():
    with connect() as c:return [dict(r) for r in c.execute('select * from reports order by id desc')]
@app.post('/api/reports/{month}')
def create_report(month:str,kind:str='sme'):
    if kind not in ('sme','lender') or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',month):raise HTTPException(422,'Report month must be YYYY-MM and kind must be sme or lender.')
    d=frame(period=month); total=summary_for(d,month)
    if not total:raise HTTPException(404,'No readings for that month.')
    total['settings']=settings()
    with connect() as c:
        total['balance_flags']=c.execute("select count(*) from flags f join readings r on r.id=f.reading_id where f.code='BALANCE' and r.source='simulated' and r.ts like ?",(month+'%',)).fetchone()[0]
        total['flag_summary']=', '.join(f"{r['code']}: {r['n']}" for r in c.execute("select f.code,count(*) n from flags f join readings r on r.id=f.reading_id where r.source='simulated' and r.ts like ? group by f.code",(month+'%',))) or 'No flags'
    total['balance_pass_pct']=round((1-total['balance_flags']/max(total['intervals'],1))*100,2)
    from app.reports.pdf import generate
    path=generate(month,kind,total)
    with connect() as c:c.execute('insert into reports(site_id,month,kind,path,created_at) values(1,?,?,?,?)',(month,kind,str(path),datetime.now(timezone.utc).isoformat()))
    return {'download':f'/api/reports/file/{path.name}','path':path.name}
@app.get('/api/reports/file/{name}')
def report_file(name:str):
    path=DATA_DIR/'reports'/Path(name).name
    if not path.exists():raise HTTPException(404,'Report not found.')
    return FileResponse(path,media_type='application/pdf',filename=path.name)

async def replay_run():
    replay['running']=True
    try:
        base=build(); day=pd.Timestamp(replay['date']); start=base.index[(base.ts.dt.date==day.date())][0]
        while replay['running'] and replay['cursor']<96:
            i=start+replay['cursor']; row=base.iloc[i]; minute=int(row.ts.hour*60+row.ts.minute)
            grid=row.grid_status=='up' if not replay['cut'] else False
            load_kw=float(row.e_load_kwh)*4; avail_kw=float(row.pv_available_kwh)*4
            gk,genk,pvk=dispatch(load_kw,avail_kw,grid,settings()['gen_rating_kw'],settings()['gen_min_fraction'])
            if replay['fault']:pvk*=1.5;replay['fault']=False
            reading={'ts':row.ts.isoformat(),'grid_status':'up' if grid else 'down','e_grid_kwh':gk*.25,'e_gen_kwh':genk*.25,'e_pv_kwh':pvk*.25,'e_load_kwh':load_kw*.25,'pv_available_kwh':avail_kw*.25,'fuel_l':genk*.25*settings()['fuel_l_per_kwh'],'source':'replay'}
            # Replay goes through the same quality and attribution engine.
            clean,fl=process(pd.DataFrame([reading]),settings()); rec=clean.iloc[0].to_dict()
            ingested=ingest({'readings':[reading]})
            with connect() as c:
                rid=c.execute('select id from replay_readings where ts=? order by id desc limit 1',(reading['ts'],)).fetchone()[0]
                for flag in ingested['results'][0]['flags']:c.execute('insert into replay_flags(replay_reading_id,code,severity,message) values(?,?,?,?)',(rid,flag['code'],flag['severity'],flag['message']))
            replay['cursor']+=1
            rec['tag']=ingested['results'][0]['tag']
            await events.put({'type':'tick','reading':{k:(v.item() if hasattr(v,'item') else v) for k,v in rec.items()},'index':replay['cursor'],'total':96,'grid_override':replay['cut']})
            await asyncio.sleep(float(replay.get('tick_seconds',1)))
    except Exception as exc:
        await events.put({'type':'error','message':str(exc)})
    finally:replay['running']=False;await events.put({'type':'stopped'})
@app.post('/api/replay/start')
async def replay_start(date:str='2027-12-10',speed:int=2):
    try:
        requested=pd.Timestamp(date)
        if requested.year!=2027 or requested.strftime('%Y-%m-%d')!=date:raise ValueError()
    except Exception:raise HTTPException(422,'Replay dates must be valid dates in 2027.')
    if replay.get('task') is not None and not replay['task'].done():
        replay['running']=False
        await replay['task']
    while not events.empty():
        try:events.get_nowait()
        except asyncio.QueueEmpty:break
    replay.update(running=False,date=date,cursor=0,cut=False,fault=False,tick_seconds=1/max(2,min(speed,4)))
    try:replay['task']=asyncio.get_running_loop().create_task(replay_run())
    except RuntimeError:raise HTTPException(500,'Replay requires async server context.')
    return {'running':True,'date':date,'speed':speed}
@app.post('/api/replay/stop')
def replay_stop():replay['running']=False;return {'running':False}
@app.post('/api/replay/cut-grid')
async def cut_grid():replay['cut']=True;await events.put({'type':'event','message':'Grid cut from the next interval.'});return {'grid':'down'}
@app.post('/api/replay/restore-grid')
async def restore_grid():replay['cut']=False;await events.put({'type':'event','message':'Grid restored from the next interval.'});return {'grid':'restored'}
@app.post('/api/replay/inject-fault')
async def inject_fault():replay['fault']=True;await events.put({'type':'event','message':'Meter fault scheduled for the next interval.'});return {'fault':'scheduled'}
@app.get('/api/replay/stream')
async def stream():
    async def gen():
        while True:
            try:item=await asyncio.wait_for(events.get(),timeout=15);yield 'data: '+json.dumps(item,default=str)+'\n\n'
            except asyncio.TimeoutError:yield ': keepalive\n\n'
    return StreamingResponse(gen(),media_type='text/event-stream')
