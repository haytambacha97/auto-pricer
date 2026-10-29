"""
Point d'entrée du pipeline de collecte auto-pricer.

Orchestration minimale : le scraper (scraper.py) gère lui-même
l'insertion en base et la mise à jour de l'état persistant (dernier_id,
derniere_page) au fur et à mesure, par lots -> ce fichier n'a donc plus
qu'à lire l'état de départ et lancer le scraper, sans logique
supplémentaire après coup.
"""

from database import initialiser_base, recuperer_dernier_id, recuperer_derniere_page
from scraper import scraper_avito


def executer_pipeline():
    print("🚀 --- DÉMARRAGE DU PIPELINE AUTO-PRICER --- 🚀\n")

    # Étape 1 : s'assure que les tables existent (idempotent, sans effet
    # si elles existent déjà) avant toute autre opération.
    print("[1/3] Initialisation de la base de données...")
    initialiser_base()

    # Étape 2 : lit la mémoire persistante du scraping laissée par le
    # run précédent (ou des valeurs "vierges" au tout premier lancement :
    # dernier_id = None, derniere_page = 1).
    print("\n[2/3] Vérification de l'historique...")
    dernier_id = recuperer_dernier_id()
    page_depart = 258

    if page_depart > 1:
        # On était en cours de collecte massive -> on continue
        # exactement où on s'était arrêté, sans revenir en page 1.
        print(f"-> Reprise à la page {page_depart} (collecte massive en cours).")
    else:
        print("-> Aucun historique. Départ de la page 1.")

    # Étape 3 : lance le scraping. Toute la logique de sauvegarde
    # (insertion par lots, mise à jour de l'état) se fait DANS
    # scraper_avito au fur et à mesure -> ce n'est plus ce fichier qui
    # s'en charge après coup, contrairement aux toutes premières
    # versions du pipeline.
    print(f"\n[3/3] Lancement du Scraper (objectif : 5000 nouvelles annonces valides, à partir de la page {page_depart})...")
    df = scraper_avito(
        objectif_annonces=5000,
        dernier_id_connu=dernier_id,
        page_depart=page_depart,
    )

    print(f"\n✅ --- FIN DU PIPELINE --- ✅ ({len(df)} annonces récupérées ce run)")


if __name__ == "__main__":
    try:
        executer_pipeline()
    except Exception as e:
        # Filet de sécurité global : si quoi que ce soit plante
        # n'importe où dans le pipeline (base injoignable, erreur
        # imprévue...), on affiche un message clair plutôt qu'une trace
        # Python brute, et le programme se termine proprement (pas de
        # crash violent).
        print(f"\n❌ --- ÉCHEC DU PIPELINE --- ❌")
        print(f"Type d'erreur : {type(e).__name__}")
        print(f"Détail : {e}")