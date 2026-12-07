# Measured Solar · Team 404

An offline-capable demonstration platform for auditable 15-minute solar attribution at a simulated food-processing SME in Kumasi, Ghana. All dashboard and report results are labelled **SIMULATED DATA – reference site, not a real customer**.

## Requirements and start

Install Python 3.11 or newer. Before travelling to the venue, run `prepare-offline.bat` on Windows or `sh prepare-offline.sh` on macOS/Linux while connected. It downloads pinned wheels into the ignored `wheels/` folder and installs them locally. The one-command launcher then installs from that wheelhouse without internet, generates the deterministic 2027 reference dataset on first launch, initialises SQLite, and starts the dashboard. The application has no runtime network dependencies.

- Windows: double-click `run.bat` or run it from PowerShell.
- macOS/Linux: run `sh run.sh`.
- Open <http://127.0.0.1:8000>. Stop the server with Ctrl+C.

The generated database and monthly PDFs live under `data/`; the CSV reference data is `data/reference_site_2027.csv`.

## Demonstration (about 60 seconds)

1. **Overview (15 s):** “This is a simulated year for a Kumasi food processor: 88.6% of its solar is used on site, US$7,247 saved, and 13.6 tonnes of CO₂e avoided after subtracting the panels’ own footprint.” The dashboard shows computed values; compare them with the Validation panel before presenting.
2. **Live Replay (25 s):** open Live, select 4×, and press Play. “Morning: solar replaces ECG power, in green. When the grid fails, the generator starts and solar replaces diesel, capped to keep the generator at or above 7.2 kW.” Use **Cut grid** to trigger the live change.
3. **Meter fault (10 s):** press **Inject meter fault**. “A meter misreads. The energy balance fails, the interval is excluded, and no unverified savings are counted.”
4. **Reports (10 s):** open Reports and generate the December SME statement. The lender report is available alongside it.

Backup: record a 60-second screen video of the replay, fault injection, and report steps and keep it on the demonstration laptop desktop.

## Architecture

FastAPI serves JSON routes and the bundled local dashboard. SQLite stores site, interval, setting, attribution, flag, and report metadata. The deterministic simulator is isolated in `app/sim`; vectorised quality and attribution rules are in `app/engine`. Reports use ReportLab and require no browser or external service. Replay readings use a separate table because the specified `(site_id, ts)` uniqueness constraint conflicts with writing a second value at the same reference timestamp; replay data cannot alter the reference year totals.

## Checks

Run `python -m pytest -q`. The validation endpoint is `/api/validation`. APIs are documented at `/docs` while the server is running. Settings changes trigger a full recomputation. No real customer readings, credentials, external APIs, fonts, or CDN assets are included.

## Specification notes

The supplied simulator and the expected annual/monthly figures should be compared in the Validation panel and tests. The simulator is the source of data; the application does not adjust outputs to force agreement with reference expectations. Reference data covers 2027, while uploaded and replay readings are kept distinct from the seeded simulation. The simulator holds generator output at its 7.2 kW floor during some outages; the stated eight-interval rule therefore produces `STUCK_METER` warnings for those clean simulated intervals. Warnings do not exclude readings. PDF reports use A4 and include the simulation badge and method summary.
