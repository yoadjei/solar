# Build prompt: "Measured Solar" demo platform (Team 404, KNUST)

> Paste everything below into Luna 6 as one prompt. It is self-contained: every number, rule, formula, screen and test is specified. Do not invent features, data or claims that are not in this document.

---

## 0. Your role and the outcome

You are a senior full-stack engineer. Build a **working, locally runnable web application called "Measured Solar"** for Team 404 (Kwame Nkrumah University of Science and Technology, Ghana). It will be demonstrated live, on a laptop, during a 10-minute competition pitch in Egypt (African Clean Tech Innovation Program 2026, SUTECH x Schneider Electric).

**What the product does, in one sentence:** it reads 15-minute energy meter data from a small business that has rooftop solar, a grid connection and a diesel generator, decides for every interval whether each solar kWh replaced **grid electricity** or **generator diesel**, and turns that into verified monthly savings (in Ghana cedis and US dollars) and verified CO₂e avoided, for the business owner and for the bank that financed the solar.

**What you must deliver:**
1. A FastAPI backend with a SQLite database, the attribution engine, the data-quality engine, the savings and carbon engine, and a PDF report generator.
2. A browser dashboard (served by the same FastAPI app) with six screens (section 8).
3. A **Live Replay** mode that streams a simulated day as if meters were sending data, with a presenter button to **cut the grid** and a button to **inject a meter fault** (section 9).
4. The deterministic reference-site simulator given in section 4 (use the code exactly).
5. A pytest suite that proves the numbers (section 11), and a one-command start script.
6. A README with setup, run and demo instructions.

**Hard constraints**
- Runs **fully offline** on Windows, macOS or Linux laptops (the venue Wi-Fi may fail). No CDNs: bundle Chart.js (or similar) and fonts locally. No external APIs. No login wall (one hard-coded demo site is fine).
- Python 3.11+, `numpy==2.5.3`, `pandas==3.0.5` (pin these: the simulator's random numbers must reproduce the expected totals), `fastapi`, `uvicorn`, `jinja2`, `weasyprint` or `reportlab` for PDF, `pytest`.
- **No AI/ML.** Attribution is rule-based on purpose: lenders must be able to audit every number.
- **Honesty labels:** every screen and every PDF shows a visible badge **"SIMULATED DATA – reference site, not a real customer"**. Never show the words "measured" or "verified customer" for this data. (The competition guidelines require results to be labelled MEASURED / SIMULATED / PROJECTED / TARGETED.)
- UK English throughout ("utilisation", "colour", "programme").
- Money: show GH¢ and US$; US$ = GH¢ ÷ 11.5646.

---

## 1. Background the app must reflect (do not change these facts)

- Reference site: a food-processing SME in **Kumasi, Ghana**, using **60,000 kWh a year** (5,000 kWh/month), open 7 days, production 06:00–19:00, with a 3 kW 24-hour base load (cold room, lighting, security).
- Solar: **30.25 kWp** (55 × 550 Wp panels), one Huawei SUN2000-30KTL-M3 30 kW inverter, **zero export** to the grid (export limit set to 0).
- Generator: **30 kVA (24 kW)** diesel. A DEIF ASC-4 Solar Single controller keeps the generator at or above **30% load (7.2 kW)**, so during outages solar is capped at `load − 7.2 kW`.
- Grid outages: **91 a year, 168 hours total**, none longer than 6 hours (World Bank Enterprise Surveys 2025: 7.6 outages a month, about 1.9 h each).
- Meters: four Schneider Electric PowerLogic PM5110 meters, **M1 grid, M2 generator, M3 solar (PV), M4 load**, plus a grid-status relay (up/down) and a diesel flow meter (litres). Data every 15 minutes.
- Who pays: the SME pays **US$40 per site per month**; Ecobank Ghana (GCF ASAP solar loan programme) receives portfolio reports.

---

## 2. Constants (put them in one `settings` table, editable on the Settings screen; every calculation reads from there)

| Key | Value | Unit | Source (show as tooltip) |
|---|---|---|---|
| `grid_tariff_ghs_per_kwh` | 2.2404 | GH¢/kWh | PURC Q4 2026, non-residential 224.04 GHp/kWh |
| `diesel_price_ghs_per_l` | 17.77 | GH¢/L | Pulse Ghana, 16 Sep 2026 |
| `fx_ghs_per_usd` | 11.5646 | GH¢/US$ | PURC Q4 2026 rate |
| `grid_ef_kg_per_kwh` | 0.413 | kg CO₂/kWh | JICA Climate-FIT v6.0 (2025), Ghana combined margin |
| `diesel_ef_kg_per_l` | 2.6765 | kg CO₂/L | IPCC 2006: 74,100 kg/TJ × 43.0 MJ/kg × 0.84 kg/L ÷ 10⁶ |
| `fuel_l_per_kwh` | 0.315 | L/kWh | FW Power chart, 0.30–0.33 midpoint |
| `pv_lca_g_per_kwh` | 41 | g CO₂e/kWh | IPCC AR5 WGIII Annex III, rooftop PV median |
| `monitoring_kit_w` | 30 | W | Team estimate (meters, gateway, router, relay) |
| `gen_rating_kw` | 24 | kW | 30 kVA at 0.8 pf |
| `gen_min_fraction` | 0.30 | – | DEIF minimum-load setting |
| `balance_tolerance_kwh` | 0.05 | kWh | per 15-min interval |
| `balance_tolerance_pct` | 0.02 | – | 2% of load |
| `subscription_usd_per_month` | 40 | US$ | Team 404 price |
| `baseline_annual_bill_usd` | 11,931 | US$ | Week 1 baseline (lower bound) |
| `baseline_annual_tco2e` | 25.28 | tCO₂e | Week 1 baseline |

---

## 3. Data model (SQLite)

```
sites(id, name, city, country, pv_kwp, gen_kva, load_kwh_per_year, created_at)
readings(id, site_id, ts TEXT ISO-8601, grid_status TEXT 'up'|'down',
         e_grid_kwh REAL, e_gen_kwh REAL, e_pv_kwh REAL, e_load_kwh REAL,
         pv_available_kwh REAL NULL,      -- only present in simulated data, used for curtailment display
         fuel_l REAL, source TEXT 'simulated'|'replay'|'upload',
         true_tag TEXT NULL,              -- ground truth from the simulator, used ONLY by tests and the Validation screen
         UNIQUE(site_id, ts))
attributions(reading_id PK, tag TEXT 'grid_displaced'|'diesel_displaced'|'none'|'excluded',
             grid_kwh_avoided REAL, diesel_kwh_avoided REAL, diesel_l_avoided REAL,
             savings_ghs REAL, co2_kg_gross REAL)
flags(id, reading_id, code TEXT, severity TEXT 'error'|'warning', message TEXT)
settings(key PK, value REAL, unit TEXT, source TEXT)
reports(id, site_id, month TEXT 'YYYY-MM', kind TEXT 'sme'|'lender', path TEXT, created_at)
```

Seed one site: **"Reference SME – Kumasi (simulated)"**, 30.25 kWp, 30 kVA, 60,000 kWh/yr.

---

## 4. Reference-site simulator (use this code exactly as `app/sim/simulate.py`)

```python
"""Team 404 reference-site simulator (deterministic). Produces 15-minute data for 2027
for a Kumasi SME: 30.25 kWp grid-tied PV (zero export), 30 kVA diesel generator, 60,000 kWh/yr load."""
import numpy as np, pandas as pd
SEED=404
OUTAGE_SEED=16
PV_ANNUAL_KWH=41654.25        # 1,377 kWh/kWp/yr x 30.25 kWp (Global Solar Atlas)
LOAD_ANNUAL_KWH=60000.0       # Week 1 reference site (5,000 kWh/month)
INV_AC_KW=30.0                # Huawei SUN2000-30KTL-M3
GEN_KW=24.0                   # 30 kVA genset at 0.8 pf
GEN_MIN_FRAC=0.30             # DEIF keeps genset at or above 30% of rating
OUTAGE_EVENTS=91              # 7.6 outages/month x 12 (World Bank Enterprise Surveys 2025)
OUTAGE_HOURS=168.0            # 14 h/month x 12
MAX_OUTAGE_INTERVALS=24       # cap any single outage at 6 h
FUEL_L_PER_KWH=0.315          # FW Power 0.30-0.33 L/kWh midpoint
def build():
    rng=np.random.default_rng(SEED)
    idx=pd.date_range("2027-01-01",periods=365*96,freq="15min")
    n=len(idx); h=(idx.hour+idx.minute/60).values; doy=idx.dayofyear.values
    # --- PV: clear-sky bell 06:00-18:00, seasonal clearness (harmattan Dec-Feb, rains Jun-Sep), daily + cloud noise
    bell=np.clip(np.sin(np.pi*(h-6)/12),0,None)**1.2
    season=np.where(np.isin(idx.month,[12,1,2]),0.80,np.where(np.isin(idx.month,[6,7,8,9]),0.68,0.78))
    daily=np.clip(rng.normal(1.0,0.15,365),0.45,1.25)[doy-1]
    cloud=np.clip(1-np.abs(rng.normal(0,0.12,n)),0.5,1.0)
    pv=bell*season*daily*cloud
    pv=np.minimum(pv/pv.sum()*PV_ANNUAL_KWH*4,INV_AC_KW)
    pv=pv/pv.sum()*PV_ANNUAL_KWH*4                       # kW, annual energy exact
    # --- Load: 3 kW cold room/lighting base 24/7; production 06:00-18:00 every day with midday peak
    base=3.0*(1+rng.normal(0,0.05,n))
    prod=np.where((h>=6)&(h<19),6+10*np.clip(np.sin(np.pi*(h-6)/13),0,None),0)
    prod=prod*np.clip(rng.normal(1.0,0.10,365),0.7,1.3)[doy-1]*(1+rng.normal(0,0.05,n))
    load=base+prod; load=load/load.sum()*LOAD_ANNUAL_KWH*4
    # --- Outages: 91 events, total 168 h, random start times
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
    # --- Dispatch (truth)
    gen_min=GEN_KW*GEN_MIN_FRAC
    pv_used=np.where(grid_up,np.minimum(pv,load),np.minimum(pv,np.maximum(0,load-gen_min)))
    grid=np.where(grid_up,load-pv_used,0.0); gen=np.where(grid_up,0.0,load-pv_used)
    q=0.25
    df=pd.DataFrame({"ts":idx,"grid_status":np.where(grid_up,"up","down"),
        "e_grid_kwh":grid*q,"e_gen_kwh":gen*q,"e_pv_kwh":pv_used*q,"e_load_kwh":load*q,
        "pv_available_kwh":pv*q,"fuel_l":gen*q*FUEL_L_PER_KWH,
        "true_tag":np.where(pv_used>0,np.where(grid_up,"grid_displaced","diesel_displaced"),"none")})
    return df
```

Also expose the dispatch rule as a reusable function `dispatch(load_kw, pv_available_kw, grid_up, gen_kw=24, gen_min_frac=0.30)` returning `(grid_kw, gen_kw, pv_used_kw)`; Live Replay uses it (section 9).

On first start, if the database is empty: run `build()`, write `data/reference_site_2027.csv`, load all 35,040 rows into `readings` with `source='simulated'`, and run the engines over the full year.

---

## 5. Attribution engine (rule-based, per interval)

For each reading, in this order:

1. **Data-quality checks** (section 6). If any `error` flag is raised → `tag='excluded'`, all avoided values = 0. Excluded intervals are never counted in savings or CO₂e.
2. If `e_pv_kwh ≤ 0` → `tag='none'`.
3. If `grid_status='up'` → `tag='grid_displaced'`, `grid_kwh_avoided = e_pv_kwh`.
4. If `grid_status='down'` and `e_gen_kwh > 0` → `tag='diesel_displaced'`, `diesel_kwh_avoided = e_pv_kwh`, `diesel_l_avoided = e_pv_kwh × fuel_l_per_kwh`.
5. If `grid_status='down'` and `e_gen_kwh = 0` and `e_pv_kwh > 0` → raise `ANTI_ISLANDING` (error); `tag='excluded'`. (Solar must not run with no grid and no generator.)

Per interval:
- `savings_ghs = grid_kwh_avoided × grid_tariff + diesel_l_avoided × diesel_price`
- `co2_kg_gross = grid_kwh_avoided × grid_ef + diesel_l_avoided × diesel_ef`

Monthly and annual totals (computed, not stored):
- `pv_lca_kg = Σ pv_available_kwh × pv_lca_g_per_kwh / 1000` (if `pv_available_kwh` is null, use `e_pv_kwh`)
- `monitoring_kg = monitoring_kit_w × hours_in_period / 1000 × grid_ef`
- `co2_net_kg = Σ co2_kg_gross − pv_lca_kg − monitoring_kg`
- `self_consumption = Σ e_pv_kwh / Σ pv_available_kwh`
- `curtailed_kwh = Σ (pv_available_kwh − e_pv_kwh)`, split into grid-up (zero-export limit) and grid-down (generator minimum load)

Recompute everything when a setting changes (full year in under 3 seconds; use pandas vectorised operations).

---

## 6. Data-quality engine

| Code | Severity | Rule |
|---|---|---|
| `BALANCE` | error | `|e_grid + e_gen + e_pv − e_load| > max(balance_tolerance_kwh, balance_tolerance_pct × e_load)` |
| `MISSING` | error | any of the four meter values is null, or an expected 15-min timestamp is absent (create a placeholder row flagged MISSING) |
| `NEGATIVE` | error | any energy value < 0 |
| `ANTI_ISLANDING` | error | grid down, generator 0, PV > 0 |
| `GRID_AND_GEN` | warning | grid up and `e_gen_kwh > 0.01` (changeover switch fault) |
| `FUEL_HIGH` | warning | interval `fuel_l / e_gen_kwh > 0.45` L/kWh (possible theft or failing generator) |
| `STUCK_METER` | warning | the same non-zero value on one meter for 8 or more consecutive intervals |

Data completeness = valid intervals ÷ expected intervals; the pilot target is **≥ 95%**. Show it on the Overview and the Data Quality screen.

---

## 7. API (FastAPI)

```
GET  /api/site                         site details
GET  /api/summary?period=2027|2027-12  totals: energy, savings (GH¢ and US$), CO₂e gross/LCA/monitoring/net, self-consumption, curtailment, completeness
GET  /api/monthly?year=2027            12 rows for charts
GET  /api/intervals?date=2027-12-10    96 rows with tags and flags for one day
POST /api/readings                     ingest one or many readings (JSON), as a meter gateway would; runs both engines; returns tags and flags
POST /api/upload                       CSV upload with the same columns as the simulator output
GET  /api/flags?month=2027-12          data-quality issues
GET  /api/validation                   accuracy vs true_tag, balance checks, hand-check values (section 11)
GET  /api/settings | PUT /api/settings edit constants; triggers recompute
POST /api/reports/{month}?kind=sme|lender   generate a PDF; returns a download link
POST /api/replay/start | /stop | /cut-grid | /restore-grid | /inject-fault   Live Replay control (section 9)
GET  /api/replay/stream                Server-Sent Events: one interval per tick
```

---

## 8. Dashboard screens (single page, left navigation, Team 404 green #1A6B2E, white background, large readable numbers for a projector)

Top bar on every screen: "Measured Solar · Reference SME – Kumasi" + the orange **SIMULATED DATA** badge + period selector (Year 2027 / month).

1. **Overview**
   - KPI tiles: Solar used (kWh, % of load) · Grid avoided (kWh) · Diesel avoided (L) · Savings (GH¢ and US$) · Net CO₂e avoided (t) · Data completeness (%).
   - Stacked bar: monthly energy sources (grid grey, generator orange, solar green) for 12 months.
   - Before/after card: Week 1 baseline vs this year (energy bill US$11,931 → actual; 25.28 t → actual).
2. **Live** (also used by Live Replay)
   - 24-hour line/area chart for the selected day: site load (black line), solar available (dashed green), solar used split into grid-displaced (green fill) and diesel-displaced (orange fill), grid outages shaded light orange.
   - Live counters for today: kWh grid-displaced, kWh diesel-displaced, GH¢ saved, kg CO₂ avoided.
   - Event log: "11:15 Grid outage started – generator on – solar capped at {load − 7.2} kW to keep the generator at or above 7.2 kW" (fill in the computed value).
3. **Monthly**: table and bar chart per month: solar used, grid-displaced, diesel-displaced, savings (GH¢, US$), net CO₂e, curtailed kWh (zero export / generator minimum), outage hours.
4. **Data quality**: completeness gauge vs 95% target; table of flags with timestamp, code, message; "excluded from savings" totals.
5. **Reports**: buttons "Generate SME statement" and "Generate lender report" for any month; list of generated PDFs.
6. **Settings & Method**: editable constants table with sources; a plain-English method box (copy section 5 rules); a "Validation" panel showing the test results from `/api/validation`.

---

## 9. Live Replay (the 60-second demo moment)

- Default replay day: **10 December 2027** (a sunny day with a 5-hour outage from 11:15 to 16:15). The presenter can choose any date.
- Speed: one 15-minute interval per second (a full day in 96 s); a speed selector 1×/2×/4×.
- Each tick: take the base `load` and `pv_available` for that interval from the simulated year, take the grid status from the simulated year **unless the presenter has overridden it**, compute `dispatch(...)`, build a reading exactly like a meter gateway would, and `POST` it to `/api/readings` internally (`source='replay'`). The Live screen updates from the engine's response via SSE.
- **"Cut grid"** button: from the next interval, `grid_up=False` until **"Restore grid"**. The chart must visibly switch solar from green (grid-displaced) to orange (diesel-displaced), cap solar at `load − 7.2 kW`, and log the event.
- **"Inject meter fault"** button: the next interval sends the PV meter value × 1.5 (breaks the energy balance). The engine must flag `BALANCE`, mark it `excluded`, show a red marker on the chart and add "Excluded from savings: 1 interval" to the counters.
- Replay readings are stored separately (`source='replay'`) and never change the 2027 annual totals.

---

## 10. PDF reports (A4, one page each, SIMULATED DATA watermark)

**SME monthly statement** ("Your solar this month"): site, month; kWh solar used and % of load; GH¢ saved on ECG bills; litres and GH¢ saved on diesel; total GH¢ and US$; CO₂e avoided; outage hours and how much solar covered during outages; curtailed kWh with a one-line tip ("Run flexible loads such as milling or water pumping between 10:00 and 15:00 to use about X kWh more solar"); data completeness. Footer: method summary and sources.

**Lender / programme report** (for Ecobank ASAP): same numbers plus energy-balance pass rate, flags summary, excluded intervals, emission factors used, gross → LCA → monitoring → net CO₂e waterfall, and a statement that the figures follow the method in Settings.

---

## 11. Validation and tests (pytest; also shown on the Validation panel)

The reference dataset produced by `build()` with `numpy==2.5.3` must give these annual totals (tolerance ±0.5%; outage hours exact):

| Quantity (2027) | Expected |
|---|---|
| Intervals | 35,040 |
| Solar available | 41,654.2 kWh |
| Solar used | 36,917.9 kWh (self-consumption 88.6%) |
| Grid-displaced | 36,589.4 kWh |
| Diesel-displaced | 328.5 kWh (103.5 L) |
| Grid energy with solar | 22,258.7 kWh |
| Generator energy with solar | 823.4 kWh (259.4 L) |
| Baseline grid (load while grid up) | 58,848.1 kWh |
| Baseline generator (load during outages) | 1,151.9 kWh |
| Curtailed: zero export / generator minimum | 4,225.1 / 511.2 kWh |
| Outage hours / events | 168.0 h / 91 |
| Savings | US$7,247 (grid US$7,088 + diesel US$159) |
| CO₂: grid 15,111 kg + diesel 277 kg − PV LCA 1,708 kg − monitoring 109 kg | **net 13,572 kg = 13.57 tCO₂e** |

December 2027 hand-check (test it): solar used 3,248.6 kWh; grid-displaced 3,192.3 kWh; diesel-displaced 56.3 kWh; outage hours 18.25; savings US$645.7; net CO₂e 1,203.5 kg.

10 December 2027 check: outage 11:15–16:00 (last outage interval starts 16:00); grid-displaced 51.1 kWh; diesel-displaced 28.5 kWh; load 166.5 kWh.

Required tests:
1. `test_totals`: the table above.
2. `test_attribution_accuracy`: engine tag equals `true_tag` for 100% of the 35,040 clean intervals.
3. `test_energy_balance`: zero `BALANCE` flags on clean data.
4. `test_fault_injection`: corrupt 50 random intervals (PV × 1.5, nulls, negatives, PV during grid-down with generator 0) → all 50 flagged and excluded; savings fall by exactly the excluded intervals' contribution.
5. `test_settings_recompute`: change diesel price to 20.00 → diesel savings scale by 20.00/17.77; everything else unchanged.
6. `test_replay_cut_grid`: during replay at 10:00 on 10 Dec, cut grid → next interval tag is `diesel_displaced` and `e_pv_kwh ≤ (load − 7.2 kW) × 0.25`.
7. `test_reports`: both PDFs generate for 2027-12 and contain the SIMULATED badge text.

---

## 12. Project structure and run

```
measured-solar/
  app/main.py            FastAPI app, routes, SSE
  app/db.py              SQLite schema and access
  app/sim/simulate.py    section 4 code + dispatch()
  app/engine/attribution.py  quality.py  totals.py
  app/reports/pdf.py     templates/*.html
  app/static/            index.html, app.js, styles.css, chart.umd.min.js (bundled), fonts/
  data/                  reference_site_2027.csv, measured_solar.db
  tests/test_*.py
  run.sh / run.bat       create venv, install pinned requirements, start uvicorn on http://127.0.0.1:8000
  requirements.txt       pinned versions
  README.md
```

`run.sh` / `run.bat` must work from a fresh clone with one command. First start builds the data (under 30 s). The app must open in under 2 s afterwards.

---

## 13. Presenter demo script (put it in the README; the app must support every step)

1. **Overview (15 s):** "This is a simulated year for a Kumasi food processor: 88.6% of its solar used on site, US$7,247 saved, 13.6 tonnes of CO₂e avoided after subtracting the panels' own footprint."
2. **Live Replay, 10 Dec (25 s):** press Play at 4×. "Morning: every solar kWh replaces ECG power, in green. 11:15: the grid fails, the generator starts, and the same solar now replaces diesel, in orange, capped so the generator never drops below its safe minimum."
3. **Inject fault (10 s):** "A meter misreads. The energy balance fails, the interval is excluded, and nothing unverified reaches the bank."
4. **Reports (10 s):** generate the December SME statement. "This is what the owner and Ecobank receive every month."

Backup: record a 60-second screen video of steps 2–4 and keep it on the laptop desktop in case the live demo fails.

---

## 14. Definition of done

- One command starts the app offline; all seven tests pass; the Validation panel shows 100% attribution accuracy and all totals within tolerance.
- Every screen and PDF carries the SIMULATED DATA badge; every constant shows its source.
- The Live Replay cut-grid and fault-injection moments work three times in a row without restarting.
- No placeholder text, lorem ipsum, fake customer names, fake logos or invented statistics anywhere.
