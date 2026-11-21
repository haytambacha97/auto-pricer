from playwright.sync_api import sync_playwright
from playwright_stealth import Stealth
from bs4 import BeautifulSoup
import json
import pandas as pd
import random
import time

from database import (
    charger_donnees_cdc,
    mettre_a_jour_dernier_id,
    mettre_a_jour_derniere_page,
    recuperer_ids_existants,
)


def recuperer_html(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        stealth = Stealth()

        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            ),
            locale="fr-FR",
        )

        stealth.apply_stealth_sync(context)
        page = context.new_page()

        page.goto(url, timeout=60000, wait_until="domcontentloaded")

        page.wait_for_timeout(2000)

        html = page.content()
        browser.close() 
        return html


def extraire_json_next_data(html):
    soup = BeautifulSoup(html, "html.parser")
    script_tag = soup.find("script", id="__NEXT_DATA__")
    if not script_tag:
        return None
    return json.loads(script_tag.string)


def recuperer_liste_annonces(data):
    try:
        return data["props"]["pageProps"]["componentProps"]["ads"]["ads"]
    except KeyError:
        return []


def recuperer_annonce_detail(data):
    try:
        return data["props"]["pageProps"]["componentProps"]["adInfo"]["ad"]
    except KeyError:
        return None


def extraire_champs_detail(ad):
    params = {}
    for section in ad.get("params", {}).values():
        for p in section:
            cle = p.get("key")
            if cle is None:
                continue
            params[cle] = p.get("value")

    return {
        "id": ad.get("id"),
        "marque": params.get("brand"),          
        "modele": params.get("model"),          
        "annee": params.get("regdate"),
        "kilometrage": params.get("mileage_exact"),
        "boite_vitesse": params.get("bv"),
        "carburant": params.get("fuel"),
        "prix": ad.get("price", {}).get("value"),
    }


def annonce_valide(champs, champs_obligatoires=("marque", "modele", "annee", "kilometrage", "prix"), prix_min=10000):
    for champ in champs_obligatoires:
        if champs.get(champ) is None:
            return False
    prix = champs.get("prix")
    if prix is None or prix < prix_min:
        return False
    return True


def scraper_avito(
    objectif_annonces=5000,     
    dernier_id_connu=None, 
    page_depart=1, 
    pause_min=3,
    pause_max=6,
    taille_lot_db=100,
    limite_pages_securite=2000,
):
    toutes_annonces = [] 
    lot_en_attente = []  
    premier_id_du_run = None  
    arret_incremental = False
    numero_page = page_depart

    print("Chargement des id déjà en base (pour éviter de revisiter des annonces connues)...")
    ids_existants = recuperer_ids_existants()
    print(f"{len(ids_existants)} id déjà connus.")

    while len(toutes_annonces) < objectif_annonces and numero_page <= limite_pages_securite:
        print(f"\n=== Page de listing {numero_page} | {len(toutes_annonces)}/{objectif_annonces} annonces valides ===")
        url_listing = f"https://www.avito.ma/fr/maroc/voitures-%C3%A0_vendre?o={numero_page}"

        html = recuperer_html(url_listing)
        data = extraire_json_next_data(html)
        if data is None:
            print("Pas de JSON trouvé sur le listing, arrêt.")
            break

        annonces_resumees = recuperer_liste_annonces(data)
        if not annonces_resumees:
            print("Plus d'annonces, fin de la pagination.")
            break

        for resume in annonces_resumees:
            if len(toutes_annonces) >= objectif_annonces:
                break 

            id_resume = resume.get("id")
            est_boostee = resume.get("isPremium") or resume.get("isHighlighted")
            if est_boostee:
                print(f"  Annonce {id_resume} ignorée (sponsorisée/boostée).")
                continue
            if premier_id_du_run is None:
                premier_id_du_run = id_resume
            if dernier_id_connu is not None and id_resume == dernier_id_connu:
                print(f"  Annonce {id_resume} = dernière connue -> arrêt du scraping incrémental.")
                arret_incremental = True
                break
            if id_resume in ids_existants:
                print(f"  Annonce {id_resume} déjà en base -> visite évitée.")
                continue

            href = resume.get("href")
            if not href:
                continue 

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
                        ids_existants.add(id_resume)  
                        print(f"  [{len(toutes_annonces)}/{objectif_annonces}] {champs['marque']} {champs['modele']} ajoutée.")
                    else:
                        print("    -> annonce incomplète ou prix invalide, ignorée.")
                else:
                    print("    -> échec extraction, ignorée.")
            except Exception as e:
                print(f"    -> erreur : {e}, ignorée.")

            time.sleep(random.uniform(pause_min, pause_max))

            if len(lot_en_attente) >= taille_lot_db:
                df_lot = pd.DataFrame(lot_en_attente)
                charger_donnees_cdc(df_lot)
                if premier_id_du_run:
                    mettre_a_jour_dernier_id(str(premier_id_du_run))
                mettre_a_jour_derniere_page(numero_page)
                print(f"  -> lot de {len(lot_en_attente)} annonces sauvegardé en base. (page courante = {numero_page})")
                lot_en_attente = []

        if arret_incremental:
            break  
        numero_page += 1

    if lot_en_attente:
        df_lot = pd.DataFrame(lot_en_attente)
        charger_donnees_cdc(df_lot)
        if premier_id_du_run:
            mettre_a_jour_dernier_id(str(premier_id_du_run))
        mettre_a_jour_derniere_page(numero_page)
        print(f"Dernier lot de {len(lot_en_attente)} annonces sauvegardé en base. (page courante = {numero_page})")

    df = pd.DataFrame(toutes_annonces)
    df.to_csv("annonces_avito.csv", index=False, encoding="utf-8")
    print(f"\n{len(df)} annonces valides ce run, sauvegardées dans annonces_avito.csv")
    return df


if __name__ == "__main__":
    df = scraper_avito(objectif_annonces=10, taille_lot_db=5)