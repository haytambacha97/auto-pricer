# 🚗 Auto-Pricer

🇫🇷 [Lire en français](README.fr.md)

**Estimate the market price of a used car in Morocco, powered by a fully automated data & ML pipeline.**

👉 **[Live demo](https://auto-pricer.streamlit.app/)** *(the app may take a few seconds to wake up)*

![Auto-Pricer screenshot](docs/screenshot.png)

---

## What this project demonstrates

- **Data engineering**: an incremental Playwright scraper collects used-car listings from Avito.ma and loads them into PostgreSQL in batches.
- **Data cleaning**: duplicates, outliers and inconsistent records are filtered out before training.
- **Machine learning**: a Random Forest model predicts the price from brand, model, year, mileage, gearbox and fuel type.
- **Automation (CI/CD)**: a GitHub Actions workflow runs the whole pipeline every night (scrape → clean → retrain → commit the new model).
- **Deployment**: the model is served through a **FastAPI** service (Docker-ready) and consumed by a **Streamlit** interface.

## Architecture

```
Avito.ma ──► Scraper (Playwright) ──► PostgreSQL ──► Cleaning + Training (nightly, GitHub Actions)
                                                              │
                                                              ▼
                                       Streamlit UI ◄──► FastAPI /predict ◄── Random Forest model
```

## Tech stack

Python 3.12 · Playwright · BeautifulSoup · PostgreSQL · pandas · scikit-learn · FastAPI · Streamlit · Docker · GitHub Actions

## Project structure

```
auto-pricer/
├── .github/workflows/etl_ml.yml   # Nightly ETL + retraining
├── data_engineering/              # Scraper, database helpers, ETL pipeline
├── machine_learning/              # Model training + Streamlit app
├── api/                           # FastAPI service, Dockerfile, trained model
└── requirements.txt
```

## Quick start

```bash
git clone https://github.com/haytambacha97/auto-pricer.git
cd auto-pricer
pip install -r requirements.txt && playwright install chromium

export DATABASE_URL=postgresql://user:password@host:5432/dbname

python data_engineering/pipeline_etl.py      # scrape new listings
python machine_learning/train_model.py       # clean data + train the model
uvicorn api.main:app --reload                # start the API (docs at /docs)
streamlit run machine_learning/app.py        # start the web app
```

## API example

```bash
curl -X POST http://127.0.0.1:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"marque": "Dacia", "modele": "Logan", "annee": 2018,
       "kilometrage": 164000, "boite_vitesse": "Manuelle", "carburant": "Diesel"}'
```

```json
{ "statut": "succès", "prix_estime_mad": 108424.0 }
```

> Educational project. Prices are estimates based on advertised prices, not final sale prices.

## Author

**Haytam Bacha**: [@haytambacha97](https://github.com/haytambacha97)
