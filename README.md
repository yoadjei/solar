# Measured Solar

Measured Solar is a demonstration dashboard that shows how rooftop solar can offset grid electricity and diesel generation at a small business in Kumasi, Ghana.

> **Demonstration only:** all readings, savings, and emissions results are simulated. They do not represent a real customer or a verified installation.

## What you can do

- Review annual and monthly energy, savings, emissions, and data-quality results.
- Replay a simulated day, cut or restore the grid, and inject a meter fault.
- Upload a CSV of 15-minute readings and review quality findings.
- Generate monthly SME and lender PDF reports.
- Compare calculated results with the reference checks in Settings & Method.

## Run locally

Requires Python 3.11 or newer.

1. (Optional) To prepare for an offline presentation, run `prepare-offline.bat` on Windows or `sh prepare-offline.sh` on macOS/Linux while connected to the internet.
2. Start the app with `run.bat` on Windows or `sh run.sh` on macOS/Linux.
3. Open <http://127.0.0.1:8000>.

Stop the server with Ctrl+C.

## Import readings

Use the sample CSV available from the Data Quality screen as a format guide. Uploads support up to 5,000 rows per file. Imported readings are checked separately and do not change the simulated reference totals. Avoid timestamps that overlap the reference year, 2027.

Do not upload customer, confidential, or production meter data to the public demonstration.

## Run checks

Install the development dependencies and run the test suite:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

## Deploy on Vercel

Import the `yoadjei/solar` GitHub repository into Vercel and deploy from the repository root. The project includes the Vercel configuration and Python version settings.

The hosted version is for demonstration use. Settings, uploads, and generated reports may reset over time. Use persistent storage and appropriate access controls before adapting the project for real customer data.
