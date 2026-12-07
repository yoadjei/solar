import numpy as np
import pandas as pd
from pypdf import PdfReader
from fastapi.testclient import TestClient
from app.sim.simulate import build, dispatch
from app.engine.attribution import process
from app.settings import DEFAULTS

def settings(): return {k:v[0] for k,v in DEFAULTS.items()}

def test_totals():
    d=build(); out,_=process(d,settings())
    assert len(d)==35040
    assert abs(d.pv_available_kwh.sum()-41654.25)<.1
    assert abs(out.e_pv_kwh.sum()-36917.9)<36917.9*.005
    assert abs(out.grid_kwh_avoided.sum()-36589.4)<36589.4*.005
    assert abs(out.diesel_kwh_avoided.sum()-328.5)<328.5*.005
    assert abs(out.e_grid_kwh.sum()-22258.7)<22258.7*.005
    assert abs(out.e_gen_kwh.sum()-823.4)<823.4*.005
    assert abs(d.e_load_kwh.where(d.grid_status.eq('up'),0).sum()-58848.1)<58848.1*.005
    assert abs(d.e_load_kwh.where(d.grid_status.eq('down'),0).sum()-1151.9)<1151.9*.005
    curtailed=d.pv_available_kwh-d.e_pv_kwh
    assert abs(curtailed.where(d.grid_status.eq('up'),0).sum()-4225.1)<4225.1*.005
    assert abs(curtailed.where(d.grid_status.eq('down'),0).sum()-511.2)<511.2*.005
    outages=d.grid_status.eq('down') & d.grid_status.shift(1).fillna('up').eq('up')
    assert outages.sum()==91
    assert abs((d.grid_status=='down').sum()*.25-168)<1e-9
    assert abs(out.savings_ghs.sum()/11.5646-7247)<7247*.005
    net=out.co2_kg_gross.sum()-d.pv_available_kwh.sum()*.041-30*8760/1000*.413
    assert abs(net-13572)<13572*.005

def test_attribution_accuracy():
    d=build(); out,_=process(d,settings())
    assert len(out)==35040 and (out.tag==out.true_tag).all()

def test_energy_balance():
    _,flags=process(build(),settings())
    assert not [f for f in flags if f[1]=='BALANCE']

def test_fault_injection():
    pristine=build(); d=pristine.copy().reset_index(drop=True); rng=np.random.default_rng(22)
    candidates=np.flatnonzero(d.e_pv_kwh.to_numpy()>0); ix=rng.choice(candidates,50,replace=False)
    original,_=process(pristine.iloc[ix].reset_index(drop=True),settings())
    for j,i in enumerate(ix):
        if j%4==0:d.loc[i,'e_pv_kwh']*=1.5
        elif j%4==1:d.loc[i,'e_pv_kwh']=None
        elif j%4==2:d.loc[i,'e_pv_kwh']=-.2
        else:d.loc[i,['grid_status','e_gen_kwh','e_pv_kwh']]=['down',0,.2]
    out,flags=process(d,settings())
    assert out.iloc[ix].tag.eq('excluded').all()
    assert len([f for f in flags if f[0] in set(ix) and f[2]=='error'])>=50
    clean,_=process(pristine,settings())
    assert np.isclose(out.savings_ghs.sum(),clean.savings_ghs.sum()-original.savings_ghs.sum(),atol=.01)

def test_settings_recompute():
    d=build();s=settings();a,_=process(d,s)
    s['diesel_price_ghs_per_l']=20;b,_=process(d,s)
    mask=a.tag.eq('diesel_displaced')
    assert np.isclose(b.loc[mask,'savings_ghs'].sum(),a.loc[mask,'savings_ghs'].sum()*20/17.77)
    assert np.isclose(a.co2_kg_gross.sum(),b.co2_kg_gross.sum())
    assert np.isclose(a.grid_kwh_avoided.sum(),b.grid_kwh_avoided.sum())

def test_replay_cut_grid():
    d=build(); row=d[(d.ts.dt.strftime('%Y-%m-%d')=='2027-12-10')&(d.ts.dt.strftime('%H:%M')=='10:00')].iloc[0]
    load=row.e_load_kwh*4;available=row.pv_available_kwh*4
    _,gen,pv=dispatch(load,available,False)
    assert gen>0 and pv<=(load-7.2)+1e-9

def test_december_handcheck():
    d=build(); dec=d[d.ts.dt.month==12]; out,_=process(dec,settings())
    assert abs(out.e_pv_kwh.sum()-3248.6)<3248.6*.005
    assert abs(out.grid_kwh_avoided.sum()-3192.3)<3192.3*.005
    assert abs(out.diesel_kwh_avoided.sum()-56.3)<56.3*.005
    assert abs(out.savings_ghs.sum()/11.5646-645.7)<645.7*.005
    lca=dec.pv_available_kwh.sum()*.041
    monitoring=30*(31*24)/1000*.413
    assert abs(out.co2_kg_gross.sum()-lca-monitoring-1203.5)<1203.5*.005
    assert dec.grid_status.eq('down').sum()*.25==18.25
    day=dec[dec.ts.dt.strftime('%Y-%m-%d')=='2027-12-10']
    outage=day[day.grid_status.eq('down')]
    assert outage.ts.iloc[0].strftime('%H:%M')=='11:15'
    assert outage.ts.iloc[-1].strftime('%H:%M')=='16:00'
    assert abs(day.e_load_kwh.sum()-166.5)<166.5*.005
    day_out,_=process(day,settings())
    assert abs(day_out.grid_kwh_avoided.sum()-51.1)<51.1*.005
    assert abs(day_out.diesel_kwh_avoided.sum()-28.5)<28.5*.005

def test_reports(tmp_path,monkeypatch):
    import app.reports.pdf as pdf
    import app.db as db
    from app.main import summary_for
    monkeypatch.setattr(db,'DATA_DIR',tmp_path)
    monkeypatch.setattr(pdf,'DATA_DIR',tmp_path)
    dec=build(); dec=dec[dec.ts.dt.month==12]; out,_=process(dec,settings())
    totals=summary_for(out,'2027-12')
    for kind in ('sme','lender'):
        path=pdf.generate('2027-12',kind,totals)
        reader=PdfReader(path);text='\n'.join(page.extract_text() or '' for page in reader.pages)
        assert 'SIMULATED DATA' in text and len(reader.pages)==1

def test_validation_panel():
    from app.main import app
    with TestClient(app) as client:
        result=client.get('/api/validation')
        assert result.status_code==200
        report=result.json()
        assert report['attribution_accuracy_pct']==100
        assert report['balance_flags']==0
        assert len(report['checks'])==33
        assert all(item['passed'] for item in report['checks'])

def test_monthly_baseline_uses_monthly_estimate():
    from app.main import summary_for
    d=build(); d=d[d.ts.dt.month==12]; out,_=process(d,settings())
    result=summary_for(out,'2027-12')
    assert result['baseline_period_bill_usd']==11931/12
    assert result['actual_bill_usd']==round(11931/12-result['savings_usd'],2)
    assert result['baseline_period_tco2e']==25.28/12

def test_stuck_meter_requires_consecutive_quarter_hours():
    readings=pd.DataFrame({
        'ts':pd.date_range('2028-01-01',periods=8,freq='15min'),
        'grid_status':['up']*8,'e_grid_kwh':[1.0]*8,'e_gen_kwh':[0.0]*8,
        'e_pv_kwh':[0.0]*8,'e_load_kwh':[1.0]*8,'fuel_l':[0.0]*8,
    })
    _,flags=process(readings,settings())
    stuck=[f for f in flags if f[1]=='STUCK_METER']
    assert len(stuck)==16
    readings.loc[4:,'ts']+=pd.Timedelta(minutes=15)
    _,flags=process(readings,settings())
    assert not [f for f in flags if f[1]=='STUCK_METER']

def test_upload_csv_reports_quality_and_gap_placeholders(tmp_path,monkeypatch):
    import app.db as db
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(db,'DATA_DIR',tmp_path)
    monkeypatch.setattr(db,'DB_PATH',tmp_path/'upload-test.sqlite3')
    csv=('ts,grid_status,e_grid_kwh,e_gen_kwh,e_pv_kwh,e_load_kwh,pv_available_kwh,fuel_l\n'
         '2028-01-01T00:00:00,up,0.5,0,0,0.5,0,0\n'
         '2028-01-01T00:30:00,down,0,2,0.5,2.4,0.5,0.63\n')
    with TestClient(app) as client:
        response=client.post('/api/upload',files={'file':('readings.csv',csv,'text/csv')})
        assert response.status_code==200
        result=response.json()
        assert result['accepted']==2
        assert result['placeholders_created']==1
        assert result['results'][1]['tag']=='excluded'
        assert any(f['code']=='BALANCE' for f in result['results'][1]['flags'])
        assert client.get('/api/summary?period=2027-13').status_code==400
        assert client.get('/api/flags?month=2027-13').status_code==422
        assert client.post('/api/readings',json={'ts':'2028-02-01T00:00:00','source':'simulated'}).status_code==422
