# Measured Solar · Team 404

A rule-based solar attribution demo for a simulated food-processing SME in Kumasi, Ghana. Every dashboard and report labels its figures as **SIMULATED DATA – reference site, not a real customer**.

## Run locally

Requires Python 3.11 or newer. For the offline competition demo, run `prepare-offline.bat` (Windows) or `sh prepare-offline.sh` (macOS/Linux) once while online. Then start with `run.bat` or `sh run.sh`, and open <http://127.0.0.1:8000>.

For development, install `requirements-dev.txt` and run `python -m pytest -q`. The seeded year and generated PDFs are stored in `data/` locally.

The Data Quality screen accepts CSVs up to 5,000 rows; use the downloadable sample as a column guide. Do not upload timestamps that overlap the seeded 2027 reference year. Imported intervals are quality-checked and reported separately from the reference dashboard totals.

## Deploy to Vercel

The repository is configured for Vercel's Python FastAPI runtime. Import `yoadjei/solar` from GitHub in Vercel, keep the project root at the repository root, and deploy. Vercel detects the FastAPI app at `app/main.py`; `vercel.json` sets a 60-second function limit for replay streaming and bundles the local dashboard assets.

Vercel Functions have read-only project filesystems; this demo places its SQLite database and generated PDFs under `/tmp`. They work during a warm function instance but are temporary and instance-local: settings, uploaded readings, and generated report history can reset after a cold start or differ across instances. The seeded reference year is rebuilt automatically. Use a hosted database before relying on durable customer data or writes.

## Demo flow

1. **Overview:** show the annual simulated results and the reference checks.
2. **Live:** play 10 December at 4×, cut the grid, and inject a meter fault. Faulty intervals are excluded from attributed savings.
3. **Reports:** generate the December SME statement or lender report.

## Design

FastAPI serves the dashboard and JSON API. SQLite stores readings, settings, and attribution locally. The deterministic simulator is in `app/sim`; vectorised quality checks and attribution are in `app/engine`; ReportLab creates A4 PDFs. Noto Sans is bundled locally under its SIL Open Font License. Replay readings have their own table so they cannot change the reference-year totals.

The local API reference is available at `/docs`; interactive API documentation is disabled on Vercel. The dashboard's validation panel uses `/api/validation`. GitHub Actions runs the pytest suite on pushes and pull requests.
