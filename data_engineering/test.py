from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import json
import pandas as pd
import random
import time


def recuperer_html(url):
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
            )
        )
        page.goto(url, timeout=20000, wait_until="domcontentloaded")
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


def extraire_champs(annonce):
    """
    Transforme une annonce brute du JSON en dict propre pour le DataFrame.
    On garde volontairement peu de colonnes : celles utiles à l'entraînement
    d'un modèle de prix (features + target), pas toutes les données dispo.
    """
    params = {p["key"]: p.get("value") for p in annonce.get("params", {}).get("secondary", [])}

    return {
        "titre": annonce.get("subject"),                  # nom de la voiture (texte brut)
        "annee": params.get("regdate"),                    # feature
        "kilometrage": params.get("mileage_exact"),         # feature
        "prix": annonce.get("price", {}).get("value"),      # target — nécessaire pour entraîner un modèle supervisé
    }


def scraper_avito(limite_pages=5):
    toutes_annonces = []

    for page in range(1, limite_pages + 1):
        print(f"--- Page {page} ---")
        url = f"https://www.avito.ma/fr/maroc/voitures-%C3%A0_vendre?o={page}"

        html = recuperer_html(url)
        data = extraire_json_next_data(html)

        if data is None:
            print("Pas de JSON trouvé, arrêt.")
            break

        annonces_brutes = recuperer_liste_annonces(data)
        if not annonces_brutes:
            print("Plus d'annonces, fin de la pagination.")
            break

        for annonce in annonces_brutes:
            toutes_annonces.append(extraire_champs(annonce))

        print(f"{len(annonces_brutes)} annonces récupérées.")

        if page < limite_pages:
            delai = random.uniform(3, 6)
            print(f"Pause de {delai:.1f}s...")
            time.sleep(delai)

    df = pd.DataFrame(toutes_annonces)
    df.to_csv("annonces_avito.csv", index=False, encoding="utf-8")
    print(f"\n{len(df)} annonces sauvegardées dans annonces_avito.csv")
    return df


if __name__ == "__main__":
    df = scraper_avito(limite_pages=2)