import os
import psycopg2
from psycopg2.extras import execute_values
import pandas as pd

DATABASE_URL = os.getenv("DATABASE_URL")

def get_connection():
    return psycopg2.connect(DATABASE_URL)

def initialiser_base():
    conn = get_connection()
    cursor = conn.cursor()

    requete_creation = """
    CREATE TABLE IF NOT EXISTS annonces_auto (
        id VARCHAR(50) PRIMARY KEY,
        marque VARCHAR(100),
        modele VARCHAR(100),
        annee INTEGER,
        kilometrage INTEGER,
        boite_vitesse VARCHAR(50),
        carburant VARCHAR(50),
        prix NUMERIC,               -- NUMERIC plutôt que FLOAT : pas d'erreur d'arrondi binaire
        date_insertion TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        date_maj TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """
    cursor.execute(requete_creation)

    requete_creation_etat = """
    CREATE TABLE IF NOT EXISTS etat_scraping (
        cle VARCHAR(50) PRIMARY KEY,
        valeur VARCHAR(50)
    );
    """
    cursor.execute(requete_creation_etat)

    conn.commit()  
    cursor.close()
    conn.close()
    print("Base de données, table 'annonces_auto' et 'etat_scraping' initialisées.")


def 
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT valeur FROM etat_scraping WHERE cle = %s;", (cle,))
    ligne = cursor.fetchone()
    cursor.close()
    conn.close()
    return ligne[0] if ligne else None


def _ecrire_etat(cle, valeur):
    
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO etat_scraping (cle, valeur) VALUES (%s, %s)
        ON CONFLICT (cle) DO UPDATE SET valeur = EXCLUDED.valeur;
        """,
        (cle, valeur)
    )
    conn.commit()
    cursor.close()
    conn.close()


def recuperer_dernier_id():
    
    return _lire_etat("dernier_id")


def mettre_a_jour_dernier_id(id_annonce):
    _ecrire_etat("dernier_id", id_annonce)


def recuperer_derniere_page():
    
    valeur = _lire_etat("derniere_page")
    return int(valeur) if valeur else 1


def mettre_a_jour_derniere_page(numero_page):
    _ecrire_etat("derniere_page", str(numero_page))


def recuperer_ids_existants():
    
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM annonces_auto;")
    ids = {ligne[0] for ligne in cursor.fetchall()}
    cursor.close()
    conn.close()
    return ids


def charger_donnees_cdc(df, taille_lot=50):
   
    if df.empty:
        print("Aucune donnée à insérer.")
        return []

    df = df.where(pd.notnull(df), None)

    requete_insert = """
    INSERT INTO annonces_auto (id, marque, modele, annee, kilometrage, boite_vitesse, carburant, prix)
    VALUES %s
    ON CONFLICT (id) DO NOTHING;
    """

    colonnes_sql = ['id', 'marque', 'modele', 'annee', 'kilometrage', 'boite_vitesse', 'carburant', 'prix']
    valeurs = [tuple(x) for x in df[colonnes_sql].to_numpy()]

    conn = get_connection()
    cursor = conn.cursor()

    total_ok = 0
    total_echecs = 0
    lots_en_echec = [] 

    for debut in range(0, len(valeurs), taille_lot):
        lot = valeurs[debut:debut + taille_lot]
        numero_lot = debut // taille_lot + 1  

        try:
           
            execute_values(cursor, requete_insert, lot)
            conn.commit()
            total_ok += len(lot)
            print(f"  Lot {numero_lot} : {len(lot)} lignes insérées/mises à jour.")

        except Exception as e:
            conn.rollback() 
            total_echecs += len(lot)
            id_premier = lot[0][0]
            id_dernier = lot[-1][0]

            print(
                f"  Lot {numero_lot} : ÉCHEC — {len(lot)} lignes ignorées "
                f"(id {id_premier} à {id_dernier})\n"
                f"    Type d'erreur : {type(e).__name__}\n"
                f"    Détail : {e}"
            )

            lots_en_echec.append({
                "numero_lot": numero_lot,
                "id_premier": id_premier,
                "id_dernier": id_dernier,
                "erreur": str(e),
                "lignes": lot,
            })

    cursor.close()
    conn.close()

    print(f"\nTerminé : {total_ok} lignes réussies, {total_echecs} en échec.")
    return lots_en_echec


if __name__ == "__main__":
    initialiser_base()