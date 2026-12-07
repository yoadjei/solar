"""Team 404 reference-site simulator (deterministic). Produces 15-minute data for 2027
for a Kumasi SME: 30.25 kWp grid-tied PV (zero export), 30 kVA diesel generator, 60,000 kWh/yr load."""
import numpy as np
import pandas as pd

SEED=404
OUTAGE_SEED=16
PV_ANNUAL_KWH=41654.25
LOAD_ANNUAL_KWH=60000.0
INV_AC_KW=30.0
GEN_KW=24.0
GEN_MIN_FRAC=0.30
OUTAGE_EVENTS=91
OUTAGE_HOURS=168.0
MAX_OUTAGE_INTERVALS=24
FUEL_L_PER_KWH=0.315

def dispatch(load_kw, pv_available_kw, grid_up, gen_kw=24, gen_min_frac=0.30):
    pv_used = min(pv_available_kw, load_kw) if grid_up else min(pv_available_kw, max(0, load_kw-gen_kw*gen_min_frac))
    grid = max(0, load_kw-pv_used) if grid_up else 0.0
    gen = 0.0 if grid_up else max(0, load_kw-pv_used)
    return grid, gen, pv_used

def build():
    rng=np.random.default_rng(SEED)
    idx=pd.date_range("2027-01-01",periods=365*96,freq="15min")
    n=len(idx); h=(idx.hour+idx.minute/60).values; doy=idx.dayofyear.values
    bell=np.clip(np.sin(np.pi*(h-6)/12),0,None)**1.2
    season=np.where(np.isin(idx.month,[12,1,2]),0.80,np.where(np.isin(idx.month,[6,7,8,9]),0.68,0.78))
    daily=np.clip(rng.normal(1.0,0.15,365),0.45,1.25)[doy-1]
    cloud=np.clip(1-np.abs(rng.normal(0,0.12,n)),0.5,1.0)
    pv=bell*season*daily*cloud
    pv=np.minimum(pv/pv.sum()*PV_ANNUAL_KWH*4,INV_AC_KW)
    pv=pv/pv.sum()*PV_ANNUAL_KWH*4
    base=3.0*(1+rng.normal(0,0.05,n))
    prod=np.where((h>=6)&(h<19),6+10*np.clip(np.sin(np.pi*(h-6)/13),0,None),0)
    prod=prod*np.clip(rng.normal(1.0,0.10,365),0.7,1.3)[doy-1]*(1+rng.normal(0,0.05,n))
    load=base+prod; load=load/load.sum()*LOAD_ANNUAL_KWH*4
    grid_up=np.ones(n,bool)
    durs=rng.exponential(1.0,OUTAGE_EVENTS); durs=np.maximum(1,np.round(durs/durs.sum()*OUTAGE_HOURS*4)).astype(int)
    durs=np.minimum(durs,MAX_OUTAGE_INTERVALS)
    while durs.sum()!=int(OUTAGE_HOURS*4):
        i=rng.integers(OUTAGE_EVENTS)
        if durs.sum()<OUTAGE_HOURS*4 and durs[i]<MAX_OUTAGE_INTERVALS: durs[i]+=1
        elif durs.sum()>OUTAGE_HOURS*4 and durs[i]>1: durs[i]-=1
    ro=np.random.default_rng(OUTAGE_SEED)
    starts=np.sort(ro.choice(n-1000,OUTAGE_EVENTS,replace=False)); ro.shuffle(durs)
    end=-4
    for k in range(OUTAGE_EVENTS):
        st=max(int(starts[k]),end+4); grid_up[st:st+durs[k]]=False; end=st+durs[k]
    gen_min=GEN_KW*GEN_MIN_FRAC
    pv_used=np.where(grid_up,np.minimum(pv,load),np.minimum(pv,np.maximum(0,load-gen_min)))
    grid=np.where(grid_up,load-pv_used,0.0); gen=np.where(grid_up,0.0,load-pv_used)
    q=0.25
    return pd.DataFrame({"ts":idx,"grid_status":np.where(grid_up,"up","down"),"e_grid_kwh":grid*q,"e_gen_kwh":gen*q,"e_pv_kwh":pv_used*q,"e_load_kwh":load*q,"pv_available_kwh":pv*q,"fuel_l":gen*q*FUEL_L_PER_KWH,"true_tag":np.where(pv_used>0,np.where(grid_up,"grid_displaced","diesel_displaced"),"none")})
