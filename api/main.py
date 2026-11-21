from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import pandas as pd
import joblib
import os
import warnings

warnings.filterwarnings("ignore", category=UserWarning)

app = FastAPI(title="Auto-Pricer API", 
              description="API for estimating car prices using a pre-trained model."
              )
DOSSIER_API = os.path.dirname(os.path.abspath(__file__))
CHEMIN_MODELE = os.path.join(DOSSIER_API, 'autopricer_rf_v1.pkl')
CHEMIN_COLONNES = os.path.join(DOSSIER_API, 'colonnes_entrainement.pkl')

try:
    modele_rf = joblib.load(CHEMIN_MODELE)
    colonnes_entrainement = joblib.load(CHEMIN_COLONNES)
except Exception as e:
    raise RuntimeError(f"Erreur lors du chargement du modèle ou des colonnes d'entraînement : {e}")


class VehiculeRequete(BaseModel):
    marque: str
    modele: str
    annee: int
    kilometrage: int
    boite_vitesse: str
    carburant: str

@app.post("/predict")
def estimer_prix(vehicule: VehiculeRequete):
    
    try:
        data_dict = vehicule.model_dump()  
        df_input = pd.DataFrame([data_dict])  

        colonnes_texte = ['marque', 'modele', 'boite_vitesse', 'carburant']
        df_encoded = pd.get_dummies(df_input, columns=colonnes_texte)  

        df_final = df_encoded.reindex(columns=colonnes_entrainement, fill_value=0)  

        prediction = modele_rf.predict(df_final)[0]  
        return {
            "statut": "succès",
            "prix_estime_mad": round(prediction, 0)
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/")
def verifier_statut():
    return {
        "statut": "en ligne",
        "service": "Auto-Pricer API v1",
        "documentation": "/docs"
    }
