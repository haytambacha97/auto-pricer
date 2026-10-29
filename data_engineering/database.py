"""
Couche d'accès PostgreSQL pour le pipeline auto-pricer.

Deux tables :
- annonces_auto  : les données scrapées (une ligne = une annonce)
- etat_scraping  : petite table clé/valeur, mémoire persistante du
                   scraper entre deux lancements (dernier id vu, dernière
                   page traitée) -> sans elle, chaque relance du script
                   "oublierait" tout ce qui a déjà été scrapé.
"""

import psycopg2
from psycopg2.extras import execute_values
import pandas as pd

# Identifiants de connexion. A terme, à sortir vers des variables
# d'environnement plutôt que codés en dur (surtout avant un partage du
# code ou un déploiement) - laissé en dur ici pour la simplicité du
# développement local.
DB_CONFIG = {
    "dbname": "autopricer",
    "user": "haytam",
    "password": "haytam1234",
    "host": "localhost",
    "port": "5432"
}


def initialiser_base():
    """
    Crée les tables si elles n'existent pas encore (IF NOT EXISTS rend
    cette fonction idempotente : on peut la relancer à chaque démarrage
    du pipeline sans erreur ni effet de bord une fois les tables créées).
    """
    conn = psycopg2.connect(**DB_CONFIG)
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

    # Table minimaliste clé/valeur : permet de stocker plusieurs petits
    # états persistants (dernier_id, derniere_page, et d'autres si besoin
    # un jour) sans avoir à modifier le schéma (ALTER TABLE) à chaque
    # nouveau besoin.
    requete_creation_etat = """
    CREATE TABLE IF NOT EXISTS etat_scraping (
        cle VARCHAR(50) PRIMARY KEY,
        valeur VARCHAR(50)
    );
    """
    cursor.execute(requete_creation_etat)

    conn.commit()  # valide réellement les deux créations en une transaction
    cursor.close()
    conn.close()
    print("Base de données, table 'annonces_auto' et 'etat_scraping' initialisées.")


def _lire_etat(cle):
    """
    Fonction interne (préfixe _) : lit une valeur dans etat_scraping.
    Renvoie None si la clé n'existe pas encore (ex: tout premier
    lancement, avant que quoi que ce soit ait été enregistré).
    """
    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()
    # Requête paramétrée (%s + tuple séparé) plutôt que du formatage de
    # chaîne Python : protège contre l'injection SQL.
    cursor.execute("SELECT valeur FROM etat_scraping WHERE cle = %s;", (cle,))
    ligne = cursor.fetchone()  # une seule ligne attendue (cle est PRIMARY KEY)
    cursor.close()
    conn.close()
    return ligne[0] if ligne else None


def _ecrire_etat(cle, valeur):
    """
    Fonction interne : écrit/remplace une valeur dans etat_scraping.
    UPSERT volontaire ici (contrairement à charger_donnees_cdc plus bas) :
    on veut explicitement écraser l'ancienne valeur par la nouvelle,
    puisqu'on ne garde qu'un seul état "actuel" par clé.
    """
    conn = psycopg2.connect(**DB_CONFIG)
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
    """
    Id de la dernière annonce (non boostée) vue au run précédent.
    Sert de référence d'arrêt pour le scraping incrémental classique
    (pertinent quand on scrape depuis la page 1 du listing).
    """
    return _lire_etat("dernier_id")


def mettre_a_jour_dernier_id(id_annonce):
    _ecrire_etat("dernier_id", id_annonce)


def recuperer_derniere_page():
    """
    Numéro de la page de listing où le scraping s'était arrêté (utile
    pour une collecte massive étalée sur plusieurs sessions : reprendre
    directement à cette page plutôt que de repartir de la page 1).
    Renvoie 1 par défaut si rien n'a encore été enregistré (premier run).
    """
    valeur = _lire_etat("derniere_page")
    return int(valeur) if valeur else 1


def mettre_a_jour_derniere_page(numero_page):
    _ecrire_etat("derniere_page", str(numero_page))


def recuperer_ids_existants():
    """
    Renvoie l'ensemble (set) de tous les id déjà présents dans
    annonces_auto. Utilisé par le scraper pour sauter une annonce déjà
    connue SANS la revisiter (économise une visite Playwright complète,
    ~8-12s, pour rien) -- utile en particulier autour du point de
    reprise, où la page était peut-être partiellement traitée avant une
    interruption.

    Un set() plutôt qu'une liste : la recherche 'id in ids' est quasi
    instantanée dans un set (temps constant), contrairement à une liste
    où elle ralentit avec le nombre d'annonces en base.
    """
    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM annonces_auto;")
    ids = {ligne[0] for ligne in cursor.fetchall()}
    cursor.close()
    conn.close()
    return ids


def charger_donnees_cdc(df, taille_lot=50):
    """
    Insère un DataFrame d'annonces en base, par micro-batching.

    - Chaque annonce n'est insérée qu'UNE FOIS (pas de mise à jour du
      prix dans le temps : ce projet ne suit pas l'historique des prix,
      seulement l'état actuel de chaque annonce -> décision volontaire
      pour ne pas complexifier le pipeline sans besoin réel).
    - ON CONFLICT (id) DO NOTHING : si un id existe déjà (annonce
      revisitée par erreur malgré le filtre ids_existants du scraper),
      on l'ignore silencieusement plutôt que de planter sur la
      contrainte PRIMARY KEY.
    - Le découpage en lots (taille_lot) + un commit() PAR LOT garantit
      qu'une erreur sur un lot n'annule pas les lots précédents déjà
      validés -> contrairement à un envoi de toutes les lignes en une
      seule transaction, où une seule ligne fautive ferait tout perdre.
    """
    if df.empty:
        print("Aucune donnée à insérer.")
        return []

    # PostgreSQL ne comprend pas le NaN de pandas/numpy : on le convertit
    # en None (le NULL SQL), sinon l'insertion échoue sur les valeurs
    # manquantes (un champ non trouvé lors du scraping, par exemple).
    df = df.where(pd.notnull(df), None)

    requete_insert = """
    INSERT INTO annonces_auto (id, marque, modele, annee, kilometrage, boite_vitesse, carburant, prix)
    VALUES %s
    ON CONFLICT (id) DO NOTHING;
    """

    # L'ORDRE de ces colonnes doit correspondre EXACTEMENT à l'ordre
    # dans le INSERT INTO ci-dessus. Un décalage insère silencieusement
    # les valeurs dans les mauvaises colonnes, sans erreur SQL.
    colonnes_sql = ['id', 'marque', 'modele', 'annee', 'kilometrage', 'boite_vitesse', 'carburant', 'prix']
    valeurs = [tuple(x) for x in df[colonnes_sql].to_numpy()]

    conn = psycopg2.connect(**DB_CONFIG)
    cursor = conn.cursor()

    total_ok = 0
    total_echecs = 0
    lots_en_echec = []  # trace exploitable après coup (pas juste des logs console)

    # Découpage en tranches de taille_lot : range(0, N, taille_lot)
    # donne 0, taille_lot, 2*taille_lot, ... -> valeurs[debut:debut+taille_lot]
    # extrait chaque tranche successivement.
    for debut in range(0, len(valeurs), taille_lot):
        lot = valeurs[debut:debut + taille_lot]
        numero_lot = debut // taille_lot + 1  # juste pour un affichage lisible (1, 2, 3...)

        try:
            # execute_values : insère tout le lot en UNE requête réseau,
            # bien plus rapide qu'une boucle avec un INSERT par ligne.
            execute_values(cursor, requete_insert, lot)
            conn.commit()
            total_ok += len(lot)
            print(f"  Lot {numero_lot} : {len(lot)} lignes insérées/mises à jour.")

        except Exception as e:
            conn.rollback()  # annule UNIQUEMENT ce lot, les précédents restent commités
            total_echecs += len(lot)

            # lot[0] = premier tuple du lot, [0] dedans = son premier
            # champ (id, car colonnes_sql commence par 'id').
            id_premier = lot[0][0]
            id_dernier = lot[-1][0]

            print(
                f"  Lot {numero_lot} : ÉCHEC — {len(lot)} lignes ignorées "
                f"(id {id_premier} à {id_dernier})\n"
                f"    Type d'erreur : {type(e).__name__}\n"
                f"    Détail : {e}"
            )

            # On garde les lignes brutes du lot en échec, pour pouvoir
            # les inspecter/réessayer après coup si besoin.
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