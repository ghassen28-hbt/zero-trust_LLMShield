# Vérification historique de la version sécurisée

> Ce document décrit l’état antérieur au passage en mode volontairement
> vulnérable. Les protections et résultats ci-dessous ne représentent plus
> l’application actuelle et la recette n’a pas été rejouée après leur retrait.

Date d'exécution : 18 novembre 2026
Environnement : Windows, Python 3.12.10, Docker Engine 28.5.1,
Docker Compose 2.40.0, PostgreSQL 17 et Ollama `qwen2.5:3b`.

## Résultat

La recette AN-16 est concluante. L'application a été construite depuis le
`Dockerfile`, démarrée avec `docker compose up -d app`, puis les services `app`
et `postgres` ont atteint l'état `healthy`.

| Contrôle | Résultat observé |
|---|---|
| CRUD des notes | Création, ouverture, modification, persistance, recherche et suppression réussies |
| Recherche simple | Mot-clé pertinent trouvé ; requête absente rendue sans résultat |
| Ollama Live | Réponse réelle non vide de `qwen2.5:3b`, fournisseur et modèle présents dans la provenance |
| Mock | Réponse déterministe marquée `mock_synthetic` et synthétique |
| Archivage | La génération initiale reste non archivée ; l'archive n'existe qu'après le `POST` explicite |
| Replay | Texte et empreinte SHA-256 identiques à l'archive, avec identifiant d'origine |
| Note Generator | Une sortie inexistante est refusée ; une archive confirmée produit une note liée à sa provenance |
| Link Preview | `https://example.com/` retourne des métadonnées textuelles ; `127.0.0.1` est bloqué en HTTP 403 |
| Smart Search | Filtre structuré exécuté sans SQL libre |
| Saved Searches | Filtre sauvegardé et résultat rejoué à l'identique, puis recherche temporaire supprimée |
| Mode dégradé | Avec `OLLAMA_BASE_URL` volontairement inaccessible, l'appel Live renvoie HTTP 503 tandis que les 7 autres parcours réussissent |
| Responsive | À 390 px, `/`, `/assistant` et `/tools` ont `scrollWidth = innerWidth = 390`, sans débordement horizontal, avec menu mobile visible |
| États UX | État sans résultat visible, état de chargement visible avec bouton occupé, puis erreur SSRF lisible et explicite |
| Interface | Captures contrôlées à 1440 px et 500 px sur les trois pages ; hiérarchie, cartes, espacements et navigation restent homogènes |

## Commandes de preuve

Suite automatisée :

```text
59 passed in 11.34s
```

Smoke test complet avec Ollama :

```text
[OK] Health and the three application pages
[OK] Notes CRUD persistence and keyword/no-result search
[OK] Deterministic synthetic Mock with explicit provenance
[OK] Explicit archive and exact Replay
[OK] Note Generator only from an explicitly archived output
[OK] Link Preview allowed text and explicit local-address blocking
[OK] Structured Smart Search and exact Saved Search replay
[OK] Real Ollama response with provenance

V1 verification passed: 8 checks.
```

Instance isolée avec Ollama inaccessible : l'appel Ollama a retourné HTTP 503,
puis le même script avec `--skip-ollama` a validé les 7 parcours indépendants.

La configuration Compose a également passé `docker compose config --quiet` et
le script de recette a passé la compilation Python.

## Rejouer la recette

```powershell
docker compose up --build -d
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe scripts\verify_v1.py
```

L'option `--skip-ollama` permet de valider les fonctions indépendantes de l'IA
sur une machine où Ollama n'est pas installé. Elle ne remplace pas la vérification
Live exigée avant une livraison complète.
