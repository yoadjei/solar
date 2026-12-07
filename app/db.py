import sqlite3
import os
from pathlib import Path
from app.settings import DEFAULTS

ROOT=Path(__file__).resolve().parent.parent
DATA_DIR=Path(os.environ.get('MEASURED_SOLAR_DATA_DIR', '/tmp/measured-solar' if os.environ.get('VERCEL') else ROOT/'data'))
DB_PATH=DATA_DIR/"measured_solar.db"
SCHEMA='''
CREATE TABLE IF NOT EXISTS sites(id INTEGER PRIMARY KEY,name TEXT,city TEXT,country TEXT,pv_kwp REAL,gen_kva REAL,load_kwh_per_year REAL,created_at TEXT);
CREATE TABLE IF NOT EXISTS readings(id INTEGER PRIMARY KEY,site_id INTEGER NOT NULL,ts TEXT NOT NULL,grid_status TEXT,e_grid_kwh REAL,e_gen_kwh REAL,e_pv_kwh REAL,e_load_kwh REAL,pv_available_kwh REAL,fuel_l REAL,source TEXT,true_tag TEXT,UNIQUE(site_id,ts));
CREATE TABLE IF NOT EXISTS replay_readings(id INTEGER PRIMARY KEY,site_id INTEGER NOT NULL,ts TEXT NOT NULL,grid_status TEXT,e_grid_kwh REAL,e_gen_kwh REAL,e_pv_kwh REAL,e_load_kwh REAL,pv_available_kwh REAL,fuel_l REAL,source TEXT DEFAULT 'replay',true_tag TEXT);
CREATE TABLE IF NOT EXISTS replay_flags(id INTEGER PRIMARY KEY,replay_reading_id INTEGER,code TEXT,severity TEXT,message TEXT);
CREATE TABLE IF NOT EXISTS attributions(reading_id INTEGER PRIMARY KEY,tag TEXT,grid_kwh_avoided REAL,diesel_kwh_avoided REAL,diesel_l_avoided REAL,savings_ghs REAL,co2_kg_gross REAL);
CREATE TABLE IF NOT EXISTS flags(id INTEGER PRIMARY KEY,reading_id INTEGER,code TEXT,severity TEXT,message TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value REAL,unit TEXT,source TEXT);
CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,site_id INTEGER,month TEXT,kind TEXT,path TEXT,created_at TEXT);
CREATE INDEX IF NOT EXISTS readings_site_ts ON readings(site_id,ts);
'''
def connect():
    DATA_DIR.mkdir(parents=True,exist_ok=True)
    con=sqlite3.connect(DB_PATH,timeout=30); con.row_factory=sqlite3.Row; con.executescript(SCHEMA); return con
def initialise():
    with connect() as c:
        if not c.execute('select 1 from sites').fetchone():
            c.execute("insert into sites values(1,?,?,?,?,?,?,datetime('now'))",("Reference SME – Kumasi (simulated)","Kumasi","Ghana",30.25,30,60000))
        for k,(v,u,s) in DEFAULTS.items(): c.execute("insert or ignore into settings values(?,?,?,?)",(k,v,u,s))
def settings():
    with connect() as c: return {r['key']:r['value'] for r in c.execute('select * from settings')}
