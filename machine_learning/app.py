import streamlit as st
import pandas as pd
import requests
import os
from sqlalchemy import create_engine

st.set_page_config(page_title="Auto-Pricer", page_icon="🚗", layout="centered")

API_URL = "https://auto-pricer-8wm9.onrender.com/predict"

@st.cache_data(ttl=3600)
def load_data():
    
    engine = create_engine(st.secrets["DATABASE_URL"])
    query = """
        SELECT DISTINCT marque, modele, annee, kilometrage, boite_vitesse, carburant
        FROM annonces_auto_clean
        WHERE marque IS NOT NULL AND modele IS NOT NULL
    """
    return pd.read_sql(query,engine)

df_data = load_data()

st.title("Auto-Pricer : Interface Client")
st.write("Connecté à l'API FastAPI en arrière-plan.")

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

    intervalles_affichage = []
    valeurs_api = []
    
    if len(df_filtre['kilometrage'].unique()) < 4:
        med_km = int(df_filtre['kilometrage'].median())
        intervalles_affichage = [f"[ Autour de {med_km:,} ]".replace(',', ' ')]
        valeurs_api = [med_km]
    else:
        quantiles, bins = pd.qcut(df_filtre['kilometrage'], q=4, retbins=True, duplicates='drop')
        
        for i in range(len(bins) - 1):
            debut = int(bins[i])
            fin = int(bins[i+1])

            intervalles_affichage.append(f"[ {debut:,} - {fin:,} ]".replace(',', ' '))

            voitures_tranche = df_filtre[(df_filtre['kilometrage'] >= debut) & (df_filtre['kilometrage'] <= fin)]
            mediane_reelle = int(voitures_tranche['kilometrage'].median())
            valeurs_api.append(mediane_reelle)
            
    choix_intervalle = st.selectbox("Plage kilométrique du marché", intervalles_affichage)
    
    index_choix = intervalles_affichage.index(choix_intervalle)
    kilometrage = valeurs_api[index_choix]

if st.button("Estimer le prix", type="primary"):
    payload = {
        "marque": marque,
        "modele": modele,
        "annee": int(annee),
        "kilometrage": int(kilometrage),
        "boite_vitesse": boite_vitesse,
        "carburant": carburant
    }
    
    try:
        reponse = requests.post(API_URL, json=payload)

        if reponse.status_code == 200:
            donnees_api = reponse.json()
            prix = donnees_api["prix_estime_mad"]
            st.success(f"Valeur estimée par l'API : **{prix:,.0f} DH**".replace(',', ' '))
            st.balloons()
        else:
            st.error(f"Erreur de l'API : {reponse.text}")
            
    except requests.exceptions.ConnectionError:
        st.error("🚨 Impossible de joindre l'API. Vérifiez que le serveur Uvicorn est allumé dans un autre terminal.")