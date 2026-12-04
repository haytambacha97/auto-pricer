# 🚗 Auto-Pricer

🇬🇧 [Read in English](README.md)

**Estimer le prix du marché d'une voiture d'occasion au Maroc grâce à un pipeline data & ML entièrement automatisé.**

👉 **[Démo en ligne](https://auto-pricer.streamlit.app/)** *(l'application peut mettre quelques secondes à se réveiller)*

![Capture d'écran Auto-Pricer](docs/screenshot.png)

---

## Ce que ce projet démontre

- **Data engineering** : un scraper Playwright incrémental collecte les annonces de voitures d'occasion sur Avito.ma et les charge par lots dans PostgreSQL.
- **Nettoyage des données** : doublons, valeurs aberrantes et enregistrements incohérents sont filtrés avant l'entraînement.
- **Machine learning** : un modèle Random Forest prédit le prix à partir de la marque, du modèle, de l'année, du kilométrage, de la boîte de vitesse et du carburant.
- **Automatisation (CI/CD)** : un workflow GitHub Actions exécute tout le pipeline chaque nuit (scraping → nettoyage → réentraînement → commit du nouveau modèle).
- **Déploiement** : le modèle est servi par une API **FastAPI** (compatible Docker) et consommé par une interface **Streamlit**.

## Architecture

```
Avito.ma ──► Scraper (Playwright) ──► PostgreSQL ──► Nettoyage + Entraînement (nocturne, GitHub Actions)
                                                              │
                                                              ▼
                                     Interface Streamlit ◄──► FastAPI /predict ◄── Modèle Random Forest
```

## Stack technique

Python 3.12 · Playwright · BeautifulSoup · PostgreSQL · pandas · scikit-learn · FastAPI · Streamlit · Docker · GitHub Actions

## Structure du projet

```
auto-pricer/
├── .github/workflows/etl_ml.yml   # ETL + réentraînement nocturnes
├── data_engineering/              # Scraper, accès base de données, pipeline ETL
├── machine_learning/              # Entraînement du modèle + application Streamlit
├── api/                           # Service FastAPI, Dockerfile, modèle entraîné
└── requirements.txt
```

## Démarrage rapide

```bash
git clone https://github.com/haytambacha97/auto-pricer.git
cd auto-pricer
pip install -r requirements.txt && playwright install chromium

export DATABASE_URL=postgresql://user:password@host:5432/dbname

python data_engineering/pipeline_etl.py      # collecter les nouvelles annonces
python machine_learning/train_model.py       # nettoyer les données + entraîner le modèle
uvicorn api.main:app --reload                # lancer l'API (docs sur /docs)
streamlit run machine_learning/app.py        # lancer l'application web
```

## Exemple d'appel à l'API

```bash
curl -X POST http://127.0.0.1:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"marque": "Dacia", "modele": "Logan", "annee": 2018,
       "kilometrage": 164000, "boite_vitesse": "Manuelle", "carburant": "Diesel"}'
```

```json
{ "statut": "succès", "prix_estime_mad": 108424.0 }
```

> Projet à but éducatif. Les prix sont des estimations basées sur les prix affichés dans les annonces, et non sur les prix de vente finaux.

## Auteur

**Haytam Bacha** : [@haytambacha97](https://github.com/haytambacha97)
