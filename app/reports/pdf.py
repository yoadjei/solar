from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from reportlab.lib.colors import HexColor, Color

ROOT=Path(__file__).resolve().parents[2]
def generate(month,kind,data):
    folder=ROOT/'data'/'reports';folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'{month}-{kind}.pdf'; c=canvas.Canvas(str(path),pagesize=A4)
    w,h=A4
    c.setFillColor(HexColor('#1A6B2E'));c.rect(0,h-82,w,82,fill=1,stroke=0)
    c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',20);c.drawString(42,h-49,'Measured Solar')
    c.setFont('Helvetica',10);c.drawRightString(w-40,h-48,'SIMULATED DATA – reference site, not a real customer')
    c.setFillColor(HexColor('#183321'));c.setFont('Helvetica-Bold',16);c.drawString(42,h-120,'Your solar this month' if kind=='sme' else 'Ecobank ASAP programme report')
    c.setFont('Helvetica',11);c.drawString(42,h-142,f'Reference SME – Kumasi (simulated)  ·  {month}')
    lines=[('Solar used',f"{data['solar_used_kwh']:,.1f} kWh ({data['solar_pct_load']:.1f}% of load)"),('Grid avoided',f"{data['grid_displaced_kwh']:,.1f} kWh"),('Diesel avoided',f"{data['diesel_l_avoided']:,.1f} L"),('Grid bill savings',f"GH¢ {data['grid_savings_ghs']:,.2f}"),('Diesel savings',f"GH¢ {data['diesel_savings_ghs']:,.2f}"),('Total savings',f"GH¢ {data['savings_ghs']:,.2f}  /  US$ {data['savings_usd']:,.2f}"),('Net CO₂e avoided',f"{data['co2_net_t']:.3f} tCO₂e"),('Outage / solar during outage',f"{data['outage_hours']:.2f} h  /  {data['solar_during_outages_kwh']:,.1f} kWh"),('Curtailed solar',f"{data['curtailed_kwh']:,.1f} kWh"),('Data completeness',f"{data['completeness_pct']:.1f}%")]
    y=h-185
    for label,value in lines:
        c.setFillColor(HexColor('#617066'));c.setFont('Helvetica',10);c.drawString(48,y,label)
        c.setFillColor(HexColor('#183321'));c.setFont('Helvetica-Bold',11);c.drawRightString(w-48,y,value);y-=27
    c.setFont('Helvetica',9);c.setFillColor(HexColor('#617066'))
    c.drawString(42,y-12,f"Tip: run flexible loads such as milling or water pumping between 10:00 and 15:00 to use about {data.get('tip_kwh',0):,.1f} kWh more solar.")
    if kind=='lender':
        y-=46;c.setFont('Helvetica-Bold',11);c.setFillColor(HexColor('#1A6B2E'));c.drawString(42,y,'Audit and emissions method')
        c.setFont('Helvetica',9);c.setFillColor(HexColor('#183321'))
        c.drawString(42,y-18,f"Energy-balance pass rate: {data.get('balance_pass_pct',100):.2f}% · Excluded intervals: {data['excluded_intervals']}")
        c.drawString(42,y-34,f"Flag summary: {data.get('flag_summary','No flags')}")
        c.drawString(42,y-50,f"CO₂e: {data['co2_gross_kg']:.1f} kg gross − {data['pv_lca_kg']:.1f} kg PV LCA − {data['monitoring_kg']:.1f} kg monitoring = {data['co2_net_kg']:.1f} kg net")
        factors=data.get('settings',{})
        c.drawString(42,y-66,f"Factors used: grid {factors.get('grid_ef_kg_per_kwh',.413)} kg/kWh · diesel {factors.get('diesel_ef_kg_per_l',2.6765)} kg/L · PV {factors.get('pv_lca_g_per_kwh',41)} g/kWh.")
        c.drawString(42,y-80,'Figures follow the rule-based method in Settings; every interval is independently attributed.')
    c.saveState();c.translate(w/2,h/2);c.rotate(35);c.setFillColor(Color(.91,.46,.12,alpha=.12));c.setFont('Helvetica-Bold',42);c.drawCentredString(0,0,'SIMULATED DATA');c.restoreState()
    c.setFillColor(HexColor('#617066'));c.setFont('Helvetica',8);c.drawString(42,28,'Method: 15-minute meter balance; sources: PURC Q4 2026, JICA Climate-FIT, IPCC AR5 and IPCC 2006.')
    c.save();return path
