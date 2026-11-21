from database import initialiser_base, recuperer_dernier_id, recuperer_derniere_page
from scraper import scraper_avito


def executer_pipeline():
    print("--- DÉMARRAGE DU PIPELINE AUTO-PRICER ---\n")

    print("[1/3] Initialisation de la base de données...")
    initialiser_base()

    print("\n[2/3] Vérification de l'historique...")
    dernier_id = recuperer_dernier_id()
    page_depart = 1

    if page_depart > 1:
        print(f"-> Reprise à la page {page_depart} (collecte massive en cours).")
    else:
        print("-> Aucun historique. Départ de la page 1.")

    print(f"\n[3/3] Lancement du Scraper (objectif : 5000 nouvelles annonces valides, à partir de la page {page_depart})...")
    df = scraper_avito(
        objectif_annonces=200,
        dernier_id_connu=dernier_id,
        page_depart=page_depart,
    )

    print(f"\n--- FIN DU PIPELINE --- ({len(df)} annonces récupérées ce run)")


if __name__ == "__main__":
    try:
        executer_pipeline()
    except Exception as e:
        print(f"\n--- ÉCHEC DU PIPELINE ---")
        print(f"Type d'erreur : {type(e).__name__}")
        print(f"Détail : {e}")