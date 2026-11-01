# 1. Image de base officielle Python légère
FROM python:3.12-slim

# 2. Définition du répertoire de travail principal dans le conteneur
WORKDIR /app

# 3. Installation des dépendances système minimales
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# 4. Copie et installation des dépendances Python
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 5. Copie du code source de l'API et des modèles sérialisés
COPY api/ ./api/

# 6. Ouverture du port réseau de l'application
EXPOSE 7860

# 7. Commande de démarrage dynamique du serveur
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]

 