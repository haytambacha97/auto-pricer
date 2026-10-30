import streamlit as st
import pandas as pd
import requests
import os

# 1. CONFIGURATION
st.set_page_config(page_title="Auto-Pricer", page_icon="🚗", layout="centered")
# Adresse locale de ton API FastAPI
API_URL = "https://auto-pricer-8wm9.onrender.com/predict"

# 2. CHARGEMENT DES DONNÉES DE RÉFÉRENCE (Pour l'entonnoir des menus)
@st.cache_data
def load_data():
    # Ajuste le chemin selon ton arborescence exacte
    # Récupère le dossier où se trouve app.py (machine_learning)
    dossier_actuel = os.path.dirname(os.path.abspath(__file__))
    # Construit le chemin complet vers le CSV
    chemin_csv = os.path.join(dossier_actuel, 'df_clean_autopricer1.csv')
    return pd.read_csv(chemin_csv)

df_data = load_data()

# 3. INTERFACE UTILISATEUR
st.title("🚗 Auto-Pricer : Interface Client")
st.write("Connecté à l'API FastAPI en arrière-plan.")

# --- ENTONNOIR STRICT ---
marques_dispos = sorted(df_data['marque'].unique())
marque = st.selectbox("Marque", marques_dispos)
df_filtre = df_data[df_data['marque'] == marque]

modeles_dispos = sorted(df_filtre['modele'].unique())
modele = st.selectbox("Modèle", modeles_dispos)
df_filtre = df_filtre[df_filtre['modele'] == modele]

col1, col2 = st.columns(2)
with col1:
    annees_dispos = sorted(df_filtre['annee'].unique(), reverse=True)
    annee = st.selectbox("Année", annees_dispos)
    df_filtre = df_filtre[df_filtre['annee'] == annee]
    
    carburants_dispos = sorted(df_filtre['carburant'].unique())
    carburant = st.selectbox("Carburant", carburants_dispos)
    df_filtre = df_filtre[df_filtre['carburant'] == carburant]

with col2:
    boites_dispos = sorted(df_filtre['boite_vitesse'].unique())
    boite_vitesse = st.selectbox("Boîte de vitesse", boites_dispos)
    df_filtre = df_filtre[df_filtre['boite_vitesse'] == boite_vitesse]
    
    # --- CRÉATION DYNAMIQUE PAR QUANTILES (DENSITÉ DE MARCHÉ) ---
    intervalles_affichage = []
    valeurs_api = []
    
    # Sécurité : L'algorithme des quantiles plante s'il n'y a pas assez de diversité
    if len(df_filtre['kilometrage'].unique()) < 4:
        med_km = int(df_filtre['kilometrage'].median())
        intervalles_affichage = [f"[ Autour de {med_km:,} ]".replace(',', ' ')]
        valeurs_api = [med_km]
    else:
        # q=4 divise en 4 paniers égaux en volume. 
        # retbins=True nous donne les bornes exactes de chaque panier.
        quantiles, bins = pd.qcut(df_filtre['kilometrage'], q=4, retbins=True, duplicates='drop')
        
        for i in range(len(bins) - 1):
            debut = int(bins[i])
            fin = int(bins[i+1])
            
            # 1. Le texte affiché à l'utilisateur
            intervalles_affichage.append(f"[ {debut:,} - {fin:,} ]".replace(',', ' '))
            
            # 2. La valeur cachée pour l'API : La VRAIE médiane des voitures de cette tranche
            voitures_tranche = df_filtre[(df_filtre['kilometrage'] >= debut) & (df_filtre['kilometrage'] <= fin)]
            mediane_reelle = int(voitures_tranche['kilometrage'].median())
            valeurs_api.append(mediane_reelle)
            
    choix_intervalle = st.selectbox("Plage kilométrique du marché", intervalles_affichage)
    
    index_choix = intervalles_affichage.index(choix_intervalle)
    kilometrage = valeurs_api[index_choix]

# 4. COMMUNICATION RÉSEAU AVEC L'API
if st.button("Estimer le prix", type="primary"):
    # A. Préparation du colis JSON selon le contrat Pydantic
    payload = {
        "marque": marque,
        "modele": modele,
        "annee": int(annee),
        "kilometrage": int(kilometrage),
        "boite_vitesse": boite_vitesse,
        "carburant": carburant
    }
    
    try:
        # B. Envoi de la requête POST
        reponse = requests.post(API_URL, json=payload)
        
        # C. Traitement de la réponse
        if reponse.status_code == 200:
            donnees_api = reponse.json()
            prix = donnees_api["prix_estime_mad"]
            st.success(f"💰 Valeur estimée par l'API : **{prix:,.0f} DH**".replace(',', ' '))
            st.balloons()
        else:
            st.error(f"Erreur de l'API : {reponse.text}")
            
    except requests.exceptions.ConnectionError:
        st.error("🚨 Impossible de joindre l'API. Vérifiez que le serveur Uvicorn est allumé dans un autre terminal.")