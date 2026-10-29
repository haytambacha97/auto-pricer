from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import pandas as pd
import joblib
import os
import warnings

#Ignore les avertissements de Sickit-Learn liés aux nom de colonnes lors de l'encodage one-hot
warnings.filterwarnings("ignore", category=UserWarning)

# --- LEÇON 1 : LE RÉCEPTIONNISTE (FastAPI) ---
# On crée l'application. C'est le serveur qui tourne 24h/24 en attendant les requêtes.
app = FastAPI(title="Auto-Pricer API", 
              description="API for estimating car prices using a pre-trained model."
              )

# --- LEÇON 2 : La gestion des chemins ---
DOSSIER_API = os.path.dirname(os.path.abspath(__file__)) #Recupere ladresse du dossier de l'API (le dossier api) fichier: main.py
CHEMIN_MODELE = os.path.join(DOSSIER_API, 'autopricer_rf_v1.pkl')
CHEMIN_COLONNES = os.path.join(DOSSIER_API, 'colonnes_entrainement.pkl')

try:
    modele_rf = joblib.load(CHEMIN_MODELE)
    colonnes_entrainement = joblib.load(CHEMIN_COLONNES)
except Exception as e:
    raise RuntimeError(f"Erreur lors du chargement du modèle ou des colonnes d'entraînement : {e}")


# --- LEÇON 3 : Le vigile (Pydantic) ---
# Le BaseModel est un contrat strict. Si un autre programme essaie d'envoyer 
# le kilométrage sous forme de texte ("80000" au lieu de 80000), le vigile rejette la requête.
class VehiculeRequete(BaseModel):
    marque: str
    modele: str
    annee: int
    kilometrage: int
    boite_vitesse: str
    carburant: str

# --- LEÇON 4 : LEndpoint ---
#Le décorateur @app.post relie une adresse web (URL) à la fonction Python qui est juste en dessous. On utilise la méthode HTTP POST car le client doit nous "poster" un colis volumineux et privé (un objet JSON contenant toutes les caractéristiques du véhicule).
@app.post("/predict")
def estimer_prix(vehicule: VehiculeRequete):
    # -- Lecon 5 : Le pipline de prediction --
    try:
        data_dict = vehicule.model_dump()  # Convertit l'objet Pydantic en dictionnaire
        df_input = pd.DataFrame([data_dict])  # Crée un DataFrame à partir du dictionnaire

        colonnes_texte = ['marque', 'modele', 'boite_vitesse', 'carburant']
        df_encoded = pd.get_dummies(df_input, columns=colonnes_texte)  # Encodage one-hot des colonnes catégorielles

        df_final = df_encoded.reindex(columns=colonnes_entrainement, fill_value=0)  # Réindexation pour correspondre aux colonnes d'entraînement

        prediction = modele_rf.predict(df_final)[0]  # Prédiction du prix

        return {
            "statut": "succès",
            "prix_estime_mad": round(prediction, 0)
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# --- LEÇON 6 : Le Healthcheck (Vérification d'etat pour le cloud) ---
@app.get("/")
def verifier_statut():
    return {
        "statut": "en ligne",
        "service": "Auto-Pricer API v1",
        "documentation": "/docs"
    }