import pandas as pd

def process(df: pd.DataFrame, settings: dict):
    """Vectorised quality checks and auditable rule-based attribution."""
    d=df.copy().reset_index(drop=True)
    flags=[]
    energy=['e_grid_kwh','e_gen_kwh','e_pv_kwh','e_load_kwh']
    for c in energy:
        if c not in d: d[c]=None
    missing=d[energy].isna().any(axis=1)
    neg=d[energy].lt(0).any(axis=1)
    threshold=pd.concat([pd.Series(settings['balance_tolerance_kwh'],index=d.index),d.e_load_kwh.fillna(0)*settings['balance_tolerance_pct']],axis=1).max(axis=1)
    balance=(d[['e_grid_kwh','e_gen_kwh','e_pv_kwh']].fillna(0).sum(axis=1)-d.e_load_kwh.fillna(0)).abs()>threshold
    anti=d.grid_status.eq('down') & d.e_gen_kwh.fillna(0).eq(0) & d.e_pv_kwh.fillna(0).gt(0)
    for code,mask,msg in [('MISSING',missing,'One or more meter values are missing.'),('NEGATIVE',neg,'An energy meter reported a negative value.'),('BALANCE',balance,'Energy inputs do not balance within tolerance.'),('ANTI_ISLANDING',anti,'PV is present while grid and generator are off.')]:
        for i in d.index[mask]: flags.append((i,code,'error',msg))
    gridgen=d.grid_status.eq('up') & d.e_gen_kwh.fillna(0).gt(.01)
    fuelhigh=(d.e_gen_kwh.fillna(0).gt(0) & (d.fuel_l.fillna(0)/d.e_gen_kwh.replace(0,float('nan'))).gt(.45)) | (d.e_gen_kwh.fillna(0).eq(0) & d.fuel_l.fillna(0).gt(0))
    for code,mask,msg in [('GRID_AND_GEN',gridgen,'Grid and generator are both supplying energy.'),('FUEL_HIGH',fuelhigh,'Fuel use exceeds 0.45 L/kWh.')]:
        for i in d.index[mask]: flags.append((i,code,'warning',msg))
    # Repeated non-zero exact values on each meter, 8 or more consecutive intervals.
    interval_steps=pd.to_datetime(d.ts,errors='coerce').diff().eq(pd.Timedelta(minutes=15)) if 'ts' in d else pd.Series(True,index=d.index)
    for c in energy:
        valid=d[c].notna() & d[c].ne(0)
        continued=(d[c].eq(d[c].shift()) & interval_steps)
        groups=(~valid | ~continued).cumsum()
        for _,ix in d[valid].groupby(groups[valid]).groups.items():
            if len(ix)>=8:
                for i in ix: flags.append((i,'STUCK_METER','warning',f'{c} remained at the same value for at least 8 intervals.'))
    errors={i for i,code,sev,msg in flags if sev=='error'}
    pv=d.e_pv_kwh.fillna(0); egrid=d.e_grid_kwh.fillna(0); egen=d.e_gen_kwh.fillna(0)
    tag=[]; ga=[]; da=[]; la=[]
    for i,row in d.iterrows():
        if i in errors: t='excluded'
        elif pv.iloc[i]<=0: t='none'
        elif row.grid_status=='up': t='grid_displaced'
        elif row.grid_status=='down' and egen.iloc[i]>0: t='diesel_displaced'
        else: t='excluded'; flags.append((i,'ANTI_ISLANDING','error','PV is present while grid and generator are off.')); errors.add(i)
        tag.append(t); ga.append(pv.iloc[i] if t=='grid_displaced' else 0); da.append(pv.iloc[i] if t=='diesel_displaced' else 0); la.append(pv.iloc[i]*settings['fuel_l_per_kwh'] if t=='diesel_displaced' else 0)
    d['tag']=tag; d['grid_kwh_avoided']=ga; d['diesel_kwh_avoided']=da; d['diesel_l_avoided']=la
    d['savings_ghs']=d.grid_kwh_avoided*settings['grid_tariff_ghs_per_kwh']+d.diesel_l_avoided*settings['diesel_price_ghs_per_l']
    d['co2_kg_gross']=d.grid_kwh_avoided*settings['grid_ef_kg_per_kwh']+d.diesel_l_avoided*settings['diesel_ef_kg_per_l']
    return d,flags
