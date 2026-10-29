"""
Scraper Avito - voitures d'occasion.

Architecture : navigateur Playwright RELANCÉ à chaque requête (page de
listing ou page de détail). Plus lent qu'une instance unique réutilisée,
mais c'est la version qui passe la protection Cloudflare d'Avito -
l'instance unique s'est fait bloquer en test (comportement de session
trop repérable pour un seul contexte qui enchaîne des dizaines de
navigations rapides).
"""

from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from bs4 import BeautifulSoup
import json
import pandas as pd
import random
import time

# Fonctions de database.py réutilisées ici : le scraper sauvegarde
# lui-même ses résultats au fur et à mesure (par lots), il ne se contente
# pas de renvoyer un DataFrame géant à la fin.
from database import (
    charger_donnees_cdc,
    mettre_a_jour_dernier_id,
    mettre_a_jour_derniere_page,
    recuperer_ids_existants,
)


def recuperer_html(url):
    """
    Charge une URL avec un navigateur Chromium headless et renvoie le
    HTML une fois le JavaScript exécuté (nécessaire car Avito est un
    site Next.js qui peuple une partie du contenu côté client).

    Un navigateur FRAIS est relancé à chaque appel (nouveau contexte,
    nouvelle session) : validé expérimentalement comme la version fiable
    contre la protection anti-bot d'Avito, au prix de la vitesse
    (~2-4s de lancement par appel, en plus du chargement de la page).
    """
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # playwright_stealth patche les propriétés JS détectables d'un
        # navigateur automatisé (navigator.webdriver, fingerprint
        # WebGL/canvas, etc.) pour ressembler davantage à un navigateur
        # humain normal.
        stealth = Stealth()

        context = browser.new_context(
            # User-Agent d'un vrai Chrome/Windows : sans ça, Playwright
            # envoie son propre user-agent par défaut qui contient
            # "HeadlessChrome", trivialement détectable.
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            # Cohérent avec un site marocain francophone (langue du
            # navigateur, formatage envoyé dans les headers HTTP).
            locale="fr-FR",
        )

        # Le stealth s'applique au niveau du CONTEXTE, pas de la page
        # directement -> d'où new_context() puis new_page() séparément,
        # plutôt que browser.new_page(...) en une seule étape.
        stealth.apply_stealth_sync(context)
        page = context.new_page()

        # timeout=20000 (20s) : évite un blocage infini si la page ne
        # répond pas. wait_until="domcontentloaded" : n'attend que le
        # HTML de base, pas toutes les ressources -> plus rapide, mais
        # le contenu dynamique (JS) peut ne pas être fini de charger,
        # d'où la pause juste après.
        page.goto(url, timeout=60000, wait_until="domcontentloaded")

        # Pause fixe pour laisser le JS de la page (pas celui de
        # protection, qui est déjà géré en amont) finir de peupler le
        # contenu dynamique (les annonces).
        page.wait_for_timeout(2000)

        html = page.content()
        browser.close()  # libère le processus Chromium
        return html


def extraire_json_next_data(html):
    """
    Cherche la balise <script id="__NEXT_DATA__"> injectée par Next.js
    (SSR) et renvoie son contenu JSON parsé. Cette balise contient les
    données de la page telles qu'utilisées pour générer le HTML côté
    serveur -> une source bien plus fiable que de parser des classes CSS.
    Renvoie None si la balise est absente (site bloqué, structure
    changée, etc.).
    """
    soup = BeautifulSoup(html, "html.parser")
    script_tag = soup.find("script", id="__NEXT_DATA__")
    if not script_tag:
        return None
    return json.loads(script_tag.string)


def recuperer_liste_annonces(data):
    """
    Depuis le JSON d'une page de LISTING (résultats de recherche) :
    renvoie la liste des annonces résumées (chacune avec un 'href' vers
    sa page de détail). Chemin découvert par exploration manuelle du
    JSON Avito -> fragile si Avito change sa structure interne, d'où le
    try/except qui renvoie une liste vide plutôt que de planter.
    """
    try:
        return data["props"]["pageProps"]["componentProps"]["ads"]["ads"]
    except KeyError:
        return []


def recuperer_annonce_detail(data):
    """
    Depuis le JSON d'une page de DÉTAIL (une seule annonce) : renvoie le
    dictionnaire complet de cette annonce, avec beaucoup plus de champs
    que la version résumée du listing (notamment marque/modèle, absents
    du résumé).
    """
    try:
        return data["props"]["pageProps"]["componentProps"]["adInfo"]["ad"]
    except KeyError:
        return None


def extraire_champs_detail(ad):
    """
    Transforme le dictionnaire brut d'une annonce détaillée en un dict
    propre et plat, prêt pour un DataFrame / la base de données.

    ad["params"] est structuré en sections (ex: 'primary', 'secondary'),
    chaque section étant une liste de {"key": ..., "value": ...}. On
    fusionne toutes les sections en un seul dict {key: value} pour un
    accès direct (params.get("brand"), etc.), sans se soucier de savoir
    dans quelle section se trouve quel champ.
    """
    params = {}
    for section in ad.get("params", {}).values():
        for p in section:
            # .get("key") plutôt que p["key"] : certains éléments n'ont
            # pas cette clé (structure différente selon le type
            # d'annonce) -> on les ignore proprement plutôt que de
            # planter toute l'extraction avec un KeyError.
            cle = p.get("key")
            if cle is None:
                continue
            params[cle] = p.get("value")

    return {
        "id": ad.get("id"),
        "marque": params.get("brand"),          # trouvé dans la section "primary"
        "modele": params.get("model"),           # idem
        "annee": params.get("regdate"),          # trouvé dans "secondary"
        "kilometrage": params.get("mileage_exact"),
        "boite_vitesse": params.get("bv"),
        "carburant": params.get("fuel"),
        "prix": ad.get("price", {}).get("value"),  # hors de "params", structure à part
    }


def annonce_valide(champs, champs_obligatoires=("marque", "modele", "annee", "kilometrage", "prix"), prix_min=10000):
    """
    Filtre les annonces inexploitables pour l'entraînement d'un modèle :
    - un champ essentiel manquant (None) -> ligne incomplète, inutile
    - un prix en dessous de prix_min -> typiquement un placeholder
      ("1 DH", "à négocier") plutôt qu'un vrai prix de vente. Le seuil
      (10000 DH) élimine ces valeurs aberrantes sans viser une valeur
      exacte précise.
    """
    for champ in champs_obligatoires:
        if champs.get(champ) is None:
            return False
    prix = champs.get("prix")
    if prix is None or prix < prix_min:
        return False
    return True


def scraper_avito(
    objectif_annonces=5000,     # on s'arrête après ce nombre de NOUVELLES annonces valides ce run
    dernier_id_connu=None,       # id de la dernière annonce vue au run précédent (scraping incrémental classique)
    page_depart=1,                # numéro de page où commencer (reprise après interruption)
    pause_min=3,                  # pause aléatoire mini entre deux requêtes (anti-détection)
    pause_max=6,                  # pause aléatoire maxi
    taille_lot_db=100,            # nombre d'annonces accumulées avant un flush en base
    limite_pages_securite=2000,   # garde-fou : arrête même si l'objectif n'est jamais atteint
):
    """
    Scrape des annonces de voitures sur Avito jusqu'à obtenir
    'objectif_annonces' NOUVELLES annonces valides (pas un nombre de
    pages fixe, pas un total cumulé en base : uniquement les annonces
    ajoutées PENDANT ce run précis).

    Deux mécanismes de reprise après interruption, complémentaires :

    1) page_depart : reprend directement à la page de listing où le run
       précédent s'était arrêté, au lieu de toujours repartir de la
       page 1. Utile pour une collecte massive étalée sur plusieurs
       sessions (ex: interruption après un crash machine) : on ne
       revérifie pas tout le début du listing, et on ne cherche pas les
       nouvelles annonces publiées entre-temps (choix assumé : priorité
       à avancer dans la collecte plutôt qu'à rester à jour en continu).

    2) recuperer_ids_existants() : charge l'ensemble des id déjà en base
       et saute directement (sans visite Playwright) toute annonce déjà
       connue -> évite de re-scraper inutilement les annonces d'une page
       partiellement traitée avant une interruption.

    dernier_id_connu (le mécanisme "classique" du scraping incrémental)
    reste vérifié si fourni, mais n'a d'effet réellement utile que
    lorsque page_depart=1 : la comparaison n'a de sens qu'en tête de
    listing (les annonces les plus récentes), pas au milieu d'une
    reprise à la page 247.

    Résilience : toutes les taille_lot_db annonces valides, le lot est
    inséré en base ET l'état (dernier_id, derniere_page) est mis à jour
    -> si le script plante en cours de route (coupure réseau, crash
    machine...), le travail déjà fait est réellement sauvegardé, pas
    juste accumulé en mémoire jusqu'à la fin.
    """
    toutes_annonces = []      # tout ce qui a été scrapé avec succès ce run (utilisé pour le CSV final)
    lot_en_attente = []       # buffer pas encore envoyé en base (vidé à chaque flush)
    premier_id_du_run = None  # la toute première annonce (non boostée) croisée -> nouvelle référence "dernier_id"
    arret_incremental = False
    numero_page = page_depart

    print("Chargement des id déjà en base (pour éviter de revisiter des annonces connues)...")
    ids_existants = recuperer_ids_existants()  # un set() : recherche "in" quasi instantanée, même avec des milliers d'entrées
    print(f"{len(ids_existants)} id déjà connus.")

    # Boucle de pagination : continue tant qu'on n'a pas atteint le
    # quota ET qu'on n'a pas dépassé la limite de sécurité.
    while len(toutes_annonces) < objectif_annonces and numero_page <= limite_pages_securite:
        print(f"\n=== Page de listing {numero_page} | {len(toutes_annonces)}/{objectif_annonces} annonces valides ===")
        url_listing = f"https://www.avito.ma/fr/maroc/voitures-%C3%A0_vendre?o={numero_page}"

        html = recuperer_html(url_listing)
        data = extraire_json_next_data(html)
        if data is None:
            # Le plus souvent : blocage anti-bot (page de challenge
            # Cloudflare à la place du vrai contenu).
            print("Pas de JSON trouvé sur le listing, arrêt.")
            break

        annonces_resumees = recuperer_liste_annonces(data)
        if not annonces_resumees:
            # Liste vide = on a dépassé la dernière page réelle de résultats.
            print("Plus d'annonces, fin de la pagination.")
            break

        # --- Boucle sur les annonces de CETTE page de listing ---
        for resume in annonces_resumees:
            if len(toutes_annonces) >= objectif_annonces:
                break  # quota atteint en cours de page, on sort immédiatement

            id_resume = resume.get("id")
            est_boostee = resume.get("isPremium") or resume.get("isHighlighted")

            # Annonces sponsorisées/boostées : entièrement exclues. Elles
            # ne sont ni scrapées, ni utilisées comme référence d'arrêt
            # (choix explicite : elles peuvent être d'anciennes annonces
            # réinjectées en tête de liste, donc peu fiables comme
            # marqueur de fraîcheur ou comme donnée "organique").
            if est_boostee:
                print(f"  Annonce {id_resume} ignorée (sponsorisée/boostée).")
                continue

            # On retient la toute première annonce NON boostée croisée
            # ce run -> ce sera la nouvelle référence "dernier_id" pour
            # le prochain run en mode page_depart=1.
            if premier_id_du_run is None:
                premier_id_du_run = id_resume

            # Scraping incrémental classique : n'a d'effet que si
            # dernier_id_connu a été fourni ET qu'on le recroise
            # (pertinent seulement quand on part de la page 1).
            if dernier_id_connu is not None and id_resume == dernier_id_connu:
                print(f"  Annonce {id_resume} = dernière connue -> arrêt du scraping incrémental.")
                arret_incremental = True
                break

            # Déjà en base (vu lors d'un run précédent, potentiellement
            # interrompu au milieu de cette page) -> on saute SANS
            # visiter la page de détail, économie de temps précieuse.
            if id_resume in ids_existants:
                print(f"  Annonce {id_resume} déjà en base -> visite évitée.")
                continue

            href = resume.get("href")
            if not href:
                continue  # sécurité : structure inattendue, pas de lien exploitable

            # Filtre précoce sur le prix APERÇU (déjà présent dans le
            # résumé du listing) : évite de visiter la page de détail
            # pour une annonce au prix manifestement invalide.
            prix_apercu = resume.get("price", {}).get("value")
            if prix_apercu is None or prix_apercu < 10000:
                continue

            try:
                html_detail = recuperer_html(href)
                data_detail = extraire_json_next_data(html_detail)
                ad = recuperer_annonce_detail(data_detail) if data_detail else None

                if ad:
                    champs = extraire_champs_detail(ad)
                    if annonce_valide(champs):
                        toutes_annonces.append(champs)
                        lot_en_attente.append(champs)
                        ids_existants.add(id_resume)  # évite un doublon si recroisé plus tard dans le même run
                        print(f"  [{len(toutes_annonces)}/{objectif_annonces}] {champs['marque']} {champs['modele']} ajoutée.")
                    else:
                        print("    -> annonce incomplète ou prix invalide, ignorée.")
                else:
                    print("    -> échec extraction, ignorée.")
            except Exception as e:
                # Filet de sécurité : une erreur sur UNE annonce (page
                # supprimée entre-temps, timeout ponctuel, structure
                # JSON inattendue...) ne doit pas interrompre tout le run.
                print(f"    -> erreur : {e}, ignorée.")

            # Pause anti-détection après CHAQUE visite de page de détail
            # (aléatoire, pas fixe : un délai parfaitement régulier est
            # lui-même un signal détectable).
            time.sleep(random.uniform(pause_min, pause_max))

            # --- Sauvegarde périodique : la vraie résilience ---
            # Dès que le buffer atteint taille_lot_db, on envoie en base
            # ET on met à jour l'état (dernier_id, derniere_page)
            # immédiatement, plutôt que d'attendre la toute fin du run.
            if len(lot_en_attente) >= taille_lot_db:
                df_lot = pd.DataFrame(lot_en_attente)
                charger_donnees_cdc(df_lot)
                if premier_id_du_run:
                    mettre_a_jour_dernier_id(str(premier_id_du_run))
                mettre_a_jour_derniere_page(numero_page)
                print(f"  -> lot de {len(lot_en_attente)} annonces sauvegardé en base. (page courante = {numero_page})")
                lot_en_attente = []

        if arret_incremental:
            break  # sort aussi de la boucle de pagination, pas seulement de la page courante

        numero_page += 1

    # --- Dernier lot restant (moins de taille_lot_db annonces) ---
    # Sans ce bloc, les dernières annonces accumulées mais pas encore
    # flushées seraient perdues (jamais insérées en base).
    if lot_en_attente:
        df_lot = pd.DataFrame(lot_en_attente)
        charger_donnees_cdc(df_lot)
        if premier_id_du_run:
            mettre_a_jour_dernier_id(str(premier_id_du_run))
        mettre_a_jour_derniere_page(numero_page)
        print(f"Dernier lot de {len(lot_en_attente)} annonces sauvegardé en base. (page courante = {numero_page})")

    # Le CSV est un export de confort (inspection rapide, backup local),
    # la vraie source de vérité est déjà en base à ce stade.
    df = pd.DataFrame(toutes_annonces)
    df.to_csv("annonces_avito.csv", index=False, encoding="utf-8")
    print(f"\n{len(df)} annonces valides ce run, sauvegardées dans annonces_avito.csv")
    return df


if __name__ == "__main__":
    # Petit run de test par défaut : ne pas lancer directement
    # objectif_annonces=5000 sans avoir validé sur un petit volume d'abord.
    df = scraper_avito(objectif_annonces=10, taille_lot_db=5)