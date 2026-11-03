import pandas as pd 
import os
import joblib
from sqlalchemy import create_engine
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestRegressor

os.makedirs('api', exist_ok=True) # Sécurité pour forcer la création du dossier
joblib.dump(modele_rf, 'api/autopricer_rf_v1.pkl')
joblib.dump(X_encoded.columns.to_list(), 'api/colonnes_entrainement.pkl')
print("Modèle réentraîné et sauvegardé avec succès.")

# 1. Connexion et Extraction depuis Neon
url_cloud = os.getenv("DATABASE_URL")
moteur_cloud = create_engine(url_cloud)
df_brut = pd.read_sql("select * from annonces_auto", moteur_cloud)

# 2. Nettoyage strict
df_clean = df_brut.copy()
colonnes_vehicule = ['marque', 'modele', 'annee', 'kilometrage', 'boite_vitesse', 'carburant', 'prix']
df_clean = df_clean.drop_duplicates(subset=colonnes_vehicule, keep='last')
df_clean = df_clean[(df_clean['prix'] >= 10000) & (df_clean['prix'] <= 2000000)]
df_clean['marque'] = df_clean['marque'].replace({'soueast': 'Soueast', 'Llifan': 'Lifan'})

frequence_marques = df_clean['marque'].value_counts()
marques_rares = frequence_marques[frequence_marques < 15].index
df_clean['marque'] = df_clean['marque'].apply(lambda x: 'Autre' if x in marques_rares else x)

df_clean = df_clean[df_clean['annee'] >= 1990]
df_clean = df_clean[df_clean['kilometrage'] >= 1000]

plafonds_par_marque = df_clean.groupby('marque')['prix'].transform(lambda x: x.quantile(0.99))
df_clean = df_clean[df_clean['prix'] <= plafonds_par_marque]
df_clean = df_clean[~((df_clean['annee'] <= 2008) & (df_clean['prix'] > 400000))]
df_clean = df_clean[~df_clean['kilometrage'].astype(str).str.replace('.0', '', regex=False).apply(lambda x: len(set(x)) == 1 and len(x) >= 4)]
df_clean = df_clean[df_clean['kilometrage'] <= 600000]
df_clean = df_clean[~((df_clean['annee'] >= 2025) & (df_clean['kilometrage'] > 50000))]
df_clean = df_clean[~((df_clean['annee'] >= 2020) & (df_clean['prix'] < 40000))]

df_clean.to_sql('annonces_auto_clean', moteur_cloud, if_exists='replace', index=False)

# 3. Préparation et Entraînement
y = df_clean['prix']
X = df_clean.drop(['prix', 'id', 'date_insertion', 'date_maj'], axis=1)
X_encoded = pd.get_dummies(X, columns=['marque', 'modele', 'boite_vitesse', 'carburant'], drop_first=True, dtype=int)

modele_rf = RandomForestRegressor(n_estimators=100, random_state=42, n_jobs=-1)
modele_rf.fit(X_encoded, y)

# 4. Écrasement des anciens modèles pour l'API (CORRIGÉ)
chemin_dossier_api = os.path.join(os.path.dirname(__file__), '..', 'api')
os.makedirs(chemin_dossier_api, exist_ok=True)

import os
os.makedirs('api', exist_ok=True) # Sécurité pour forcer la création du dossier

joblib.dump(modele_rf, 'api/autopricer_rf_v1.pkl')
joblib.dump(X_encoded.columns.to_list(), 'api/colonnes_entrainement.pkl')
print("Modèle réentraîné et sauvegardé avec succès.")