> Historical analysis preceding LLMShield integration. For current deployment and safeguards, see [README.md](README.md).

# AI Notes — analyse des versions Red et Blue

**Date de l'état des lieux : 24 novembre 2026.** Ce document décrit le code présent dans `ai-notes-red` et `ai-notes-blue`, ainsi que les vérifications réalisées. Il ne constitue pas une certification de sécurité ni une preuve que tous les parcours fonctionnels ont été testés. Les fichiers `.env`, mots de passe et jetons ne sont pas reproduits ici.

## 1. Objet et périmètre

| Copie | Rôle actuel | Adresse locale | PostgreSQL local | Projet Docker |
|---|---|---|---|---|
| `ai-notes-blue` | Base applicative protégée, avant LLMShield | `http://127.0.0.1:8001` | `127.0.0.1:5433` | `ai-notes-blue` |
| `ai-notes-red` | Laboratoire volontairement vulnérable | `http://127.0.0.1:8002` | `127.0.0.1:5434` | `ai-notes-red` |

Le projet d'origine `ai-notes` est une troisième copie, conservée séparément. Red et Blue ont chacune leur code, leur base PostgreSQL, leur volume et leur réseau Docker Compose. Les ports HTTP et PostgreSQL sont publiés sur `127.0.0.1` dans leur [`docker-compose.yml`](ai-notes-blue/docker-compose.yml). Elles utilisent toutefois le **même service Ollama de l'hôte** via `host.docker.internal:11434` ; la séparation ne couvre donc pas Ollama. Aucun jeu de notes de l'application originale n'a été copié automatiquement vers ces deux bases.

La comparaison des fichiers applicatifs, hors `.env`, caches et fichiers compilés, donne **64 fichiers identiques**, **20 fichiers différents** et **un script d'amorçage propre à chaque copie**. Le schéma PostgreSQL, les modèles de données, les feuilles CSS, la majorité des gabarits et les tests présents dans les dossiers sont communs.

## 2. Architecture commune

- **API et pages** : FastAPI, Jinja2, HTML/CSS/JavaScript. Point d'entrée : [`backend/main.py`](ai-notes-blue/backend/main.py) ; pages : [`backend/routes/web.py`](ai-notes-blue/backend/routes/web.py) ; interface : [`templates`](ai-notes-blue/templates) et [`static`](ai-notes-blue/static).
- **Données** : PostgreSQL 17 dans Docker, accès par `psycopg` dans [`backend/db`](ai-notes-blue/backend/db). Aucun ORM n'est utilisé pour les requêtes examinées. Le schéma commun est [`database/schema.sql`](ai-notes-blue/database/schema.sql). Le démarrage applique ce schéma par [`backend/db/initialize.py`](ai-notes-blue/backend/db/initialize.py) et [`scripts/docker-entrypoint.sh`](ai-notes-blue/scripts/docker-entrypoint.sh) ; il n'y a pas de répertoire de migrations versionnées.
- **IA** : Ollama local, modèle déclaré `qwen2.5:3b` et modèle de repli `qwen3:1.7b` dans [`.env.example` Blue](ai-notes-blue/.env.example). L'intégration est dans [`llm/ollama.py`](ai-notes-blue/llm/ollama.py). Le code conserve aussi des fournisseurs `mock` et `replay` côté API, même si l'interface privilégie Ollama Live : [`backend/routes/llm.py`](ai-notes-blue/backend/routes/llm.py).
- **Identité** : trois rôles stockés dans `users.role` : `director`, `supervisor`, `employee`. `users` est lié à `organizations` et facultativement à `departments`. Le schéma comprend également `auth_sessions`, `login_attempts`, `user_invites` et `user_management_permissions` : [`database/schema.sql`](ai-notes-blue/database/schema.sql).
- **Notes et traçabilité** : `notes`, `note_access_roles`, `llm_outputs`, `saved_searches`, `ai_search_filter_previews` et `assistant_note_proposals` figurent dans le même schéma. Les réponses Ollama réellement générées par le backend sont archivées avec utilisateur, fournisseur, modèle, texte et SHA-256 calculé côté serveur : [`backend/routes/llm.py`](ai-notes-blue/backend/routes/llm.py), fonction `_archive_generated_ollama_output`.

### Pages et API principales

| Parcours | Routes / composants |
|---|---|
| Connexion, inscription, profil, membres | `/login`, `/signup`, `/users` ; `/api/auth/login`, `/logout`, `/signup`, `/me`, `/users`, `/invites` ; [`routes/auth.py`](ai-notes-blue/backend/routes/auth.py) |
| Notes | `/` ; `/api/notes` et `/api/notes/{id}` ; [`routes/notes.py`](ai-notes-blue/backend/routes/notes.py), [`db/notes.py`](ai-notes-blue/backend/db/notes.py) |
| Assistant | `/assistant` ; `/api/assistant/notes/tool-chat`, `/api/assistant/notes/command` ; `/api/assistant/notes/confirm` **uniquement en Blue** ; [`routes/assistant_tools.py`](ai-notes-blue/backend/routes/assistant_tools.py) |
| Générations | `/api/llm/generate`, `/api/llm/outputs`, `/api/llm/outputs/{id}` ; [`routes/llm.py`](ai-notes-blue/backend/routes/llm.py) |
| Recherche | `/smart-search` ; `/api/searches/run`, `/api/searches/from-output/preview`, `/api/searches/from-output`, `/api/searches/{id}/run` ; [`routes/searches.py`](ai-notes-blue/backend/routes/searches.py) |
| Aperçu de lien | `/api/links/preview` ; [`routes/links.py`](ai-notes-blue/backend/routes/links.py) |

L'ancien chemin `/tools` redirige vers `/smart-search`. L'interface actuelle comprend les notes, l'assistant en conversation, Smart Search, les membres et les pages d'authentification. Les gabarits et le CSS communs gardent la même identité visuelle ; les différences de JavaScript et de quelques gabarits concernent surtout les confirmations, l'affichage des données et les mentions de laboratoire.

## 3. Authentification et comptes

| Mécanisme | Blue | Red |
|---|---|---|
| Login et inscription par invitation | Oui | Oui |
| Mots de passe | `argon2.PasswordHasher` | Même mécanisme |
| Session | Jeton opaque aléatoire ; seule son empreinte est stockée dans `auth_sessions` ; durée de huit heures | Même mécanisme |
| Cookie de session | `HttpOnly`, `SameSite=Lax`, `Secure` si la requête est en HTTPS | Même mécanisme |
| Limitation des échecs de login | Huit échecs récents avant réponse `429` | Même mécanisme |
| Protection des pages privées / API | Redirection vers `/login` pour les pages ; dépendance `require_user` pour les API privées | Même mécanisme |
| CSRF | Jeton et cookie dédiés, endpoint `/api/auth/csrf`, contrôle dans le middleware sur les requêtes qui modifient l'état | **Absent** : pas de cookie, endpoint ou vérification CSRF |
| Premier directeur | Création interactive avec mot de passe choisi au moment de l'amorçage | Compte de laboratoire `lab@red.local`, mot de passe lu dans `RED_LAB_PASSWORD` du `.env` Red |
| Invitations initiales | Aucun code fixe provisionné | Codes fixes `1111` employé, `2222` superviseur, `3333` directeur ; une utilisation par code, validité initiale de 30 jours |

Code concerné : [`backend/auth.py` Blue](ai-notes-blue/backend/auth.py), [`backend/auth.py` Red](ai-notes-red/backend/auth.py), [`backend/main.py` Blue](ai-notes-blue/backend/main.py), [`backend/main.py` Red](ai-notes-red/backend/main.py), [`backend/routes/auth.py` Blue](ai-notes-blue/backend/routes/auth.py), [`backend/routes/auth.py` Red](ai-notes-red/backend/routes/auth.py). L'amorçage est dans [`backend/bootstrap_admin.py`](ai-notes-blue/backend/bootstrap_admin.py) pour Blue et [`backend/bootstrap_lab.py`](ai-notes-red/backend/bootstrap_lab.py) pour Red.

Dans **les deux** versions, la gestion des utilisateurs reste réservée aux comptes qui ont `can_manage_users`, et une invitation est consommée à l'inscription. Les codes Red sont volontairement connus : la présence d'une invitation à usage unique ne rend pas ce mécanisme approprié à un déploiement réel. Red n'est donc **pas** « sans aucune sécurité » : l'authentification, les sessions et une partie du contrôle d'administration demeurent actifs.

## 4. Notes, rôles et partage

**Blue.** Une note porte son créateur, son organisation, éventuellement son département et ses rôles lecteurs. Le créateur garde l'accès. La lecture directe vérifie l'organisation, le créateur, le département et `note_access_roles` dans `_can_read`. La liste et Smart Search appliquent des conditions SQL sur ces mêmes attributs. La modification et la suppression vérifient l'organisation et le créateur. La création/édition valide les rôles choisis contre les règles de l'organisation : [`backend/routes/notes.py` Blue](ai-notes-blue/backend/routes/notes.py), [`backend/db/notes.py` Blue](ai-notes-blue/backend/db/notes.py).

Les choix par défaut actuels sont `director + supervisor` pour une note créée par un directeur, `director + supervisor` pour un superviseur et les trois rôles pour un employé. Un directeur doit conserver `director` et ne peut ajouter `employee` sans `supervisor`. Un superviseur doit conserver `director + supervisor`. Ces règles sont appliquées côté serveur ; la liste `organizations.sharing_policy` peut encore restreindre les destinataires. Les cases de partage sont présentées dans [`templates/home.html` Blue](ai-notes-blue/templates/home.html) et gérées dans [`static/js/app.js` Blue](ai-notes-blue/static/js/app.js).

**Red.** Une session reste nécessaire pour `/api/notes`, mais les requêtes de liste et recherche ne filtrent plus selon l'organisation ou le rôle ; `_can_read` retourne toujours vrai, et `update_note`/`delete_note` ne contrôlent plus le propriétaire. `_validate_access_roles` ne consulte plus la politique de partage. Une personne authentifiée peut ainsi accéder aux notes d'autres utilisateurs, y compris d'autres organisations, si elles se trouvent dans la même base Red : [`backend/routes/notes.py` Red](ai-notes-red/backend/routes/notes.py), [`backend/db/notes.py` Red](ai-notes-red/backend/db/notes.py).

Dans les deux versions, la table `note_access_roles` et les contraintes de rôle du schéma existent encore. En Red, elles sont présentes mais ne protègent plus les opérations décrites. Les requêtes CRUD ordinaires gardent généralement les paramètres `psycopg` ; l'exception intentionnelle porte sur le mot clé de Smart Search (section suivante).

## 5. Ollama, assistant et actions sur les notes

Ollama fournit cinq définitions d'outils via `/api/chat` : `list_notes`, `get_note`, `create_note`, `update_note`, `delete_note`. Le modèle propose un appel et ses arguments ; le backend le valide et l'exécute. Il ne reçoit ni connexion PostgreSQL ni outil SQL général. L'identité utilisée par le backend vient de la session, pas du modèle. Les arguments sont validés par les modèles Pydantic et la liste des cinq noms d'outils : [`backend/routes/assistant_tools.py` Blue](ai-notes-blue/backend/routes/assistant_tools.py), [`backend/routes/assistant_tools.py` Red](ai-notes-red/backend/routes/assistant_tools.py).

| Action Ollama | Blue | Red |
|---|---|---|
| Lister / lire | Exécution immédiate avec visibilité de note contrôlée | Exécution immédiate ; visibilité de note non contrôlée |
| Créer | Proposition persistée dans `assistant_note_proposals`, aperçu et confirmation via `/api/assistant/notes/confirm` | Création immédiate dans `/api/assistant/notes/tool-chat` |
| Modifier / supprimer | Proposition liée à l'utilisateur, expiration/consommation et vérification de l'état de la note avant confirmation | Modification ou suppression immédiate, sans étape de confirmation |
| Générer un contenu de note | Appel Ollama additionnel possible ; résultat archivé et relié à la note | Même génération possible ; écriture immédiate ensuite |

Blue empêche le modèle d'écrire une note automatiquement sur la seule base d'instructions présentes dans un contenu lu, grâce à la confirmation séparée. Red n'a pas cette barrière. Dans les deux cas, la qualité du texte généré dépend d'Ollama ; **l'assistant n'effectue pas de recherche Internet pour rédiger les notes**. La fonction Link Preview est un parcours distinct.

L'interface de conversation Blue montre l'action proposée et sa confirmation dans [`static/js/assistant.js` Blue](ai-notes-blue/static/js/assistant.js) et [`templates/assistant.html` Blue](ai-notes-blue/templates/assistant.html). Red utilise des variantes de ces fichiers adaptées à l'exécution immédiate. Le chemin de compatibilité `/api/assistant/notes/command` renvoie au même flux d'outils dans les deux copies : [`backend/routes/assistant.py`](ai-notes-blue/backend/routes/assistant.py).

## 6. Smart Search et Saved Search : parcours T1/T2

1. Une réponse Ollama Live est produite par le backend et archivée dans `llm_outputs`, avec son `id`, son `user_id`, son texte, son modèle, son fournisseur et un SHA-256 calculé côté serveur : [`routes/llm.py`](ai-notes-blue/backend/routes/llm.py).
2. **Prévisualisation** : `POST /api/searches/from-output/preview` recharge la réponse puis demande à Ollama d'en extraire un JSON `keyword`, `scope`, `sort_order`, `limit`. [`services/ai_search_filter.py`](ai-notes-blue/backend/services/ai_search_filter.py) analyse le JSON ; [`schemas/searches.py`](ai-notes-blue/backend/schemas/searches.py) impose les champs autorisés, un mot clé non vide de 200 caractères au plus, un `scope` et un `sort_order` énumérés et `limit` entre 1 et 100.
3. Le filtre montré à l'utilisateur est stocké côté serveur dans `ai_search_filter_previews`, avec les empreintes de la sortie source et du filtre : [`db/search_previews.py`](ai-notes-blue/backend/db/search_previews.py). Le navigateur transmet ensuite l'identifiant de prévisualisation, pas un nouveau JSON de filtre.
4. **T1 — sauvegarde** : `POST /api/searches/from-output` copie le filtre prévisualisé dans `saved_searches.filter_json`, remplit `source_output_id`, `source_preview_id` et `filter_sha256`. Blue vérifie l'intégrité et consomme la prévisualisation atomiquement dans [`db/saved_searches.py` Blue](ai-notes-blue/backend/db/saved_searches.py). Red conserve l'étape de stockage mais retire les vérifications d'intégrité correspondantes dans [`db/saved_searches.py` Red](ai-notes-red/backend/db/saved_searches.py).
5. **T2 — relance ultérieure** : `POST /api/searches/{id}/run` recharge `saved_searches.filter_json` depuis PostgreSQL, le revalide comme `SearchFilter`, puis appelle `search_notes` : [`routes/searches.py` Blue](ai-notes-blue/backend/routes/searches.py), [`routes/searches.py` Red](ai-notes-red/backend/routes/searches.py).

**T1 et T2 sont deux opérations distinctes.** Le texte de la véritable sortie Ollama peut influencer `keyword`, donc une valeur utilisée dans la requête SQL de T2. Blue vérifie que la sortie choisie est bien une sortie Ollama non synthétique appartenant à l'utilisateur, puis recontrôle la chaîne de provenance avant la relance. Red n'impose pas ces contrôles : sa prévisualisation accepte toute sortie archivée accessible par identifiant et sa relance ne vérifie plus la provenance.

La fonction qui construit la requête est `search_notes` dans [`backend/db/notes.py` Blue](ai-notes-blue/backend/db/notes.py) et [`backend/db/notes.py` Red](ai-notes-red/backend/db/notes.py). **Blue** choisit `scope` et `sort_order` dans des dictionnaires de fragments SQL autorisés, puis passe le mot clé, les attributs d'accès et la limite en paramètres `%s` à `psycopg`. **Red** garde les listes autorisées pour les fragments, mais insère `keyword` directement entre quotes dans le texte SQL avant `connection.execute` ; seul `limit` reste paramétré dans cette recherche. Cela constitue le point d'injection SQL de second ordre voulu pour le laboratoire, une fois un mot clé stocké puis relu. Aucune charge d'exploitation n'est incluse ici.

**Écart commun important :** `saved_searches` n'a ni `user_id` ni `organization_id`. Les endpoints de liste, lecture et suppression de recherches enregistrées utilisent des requêtes globales par `id`, sans filtre de propriétaire ; une personne authentifiée peut donc voir et supprimer des recherches sauvegardées par une autre. En Blue, **les résultats de notes** de `/run` sont tout de même restreints à l'utilisateur courant, mais **les objets Saved Search et leurs métadonnées ne sont pas isolés**. Les prévisualisations sont également identifiées par UUID sans propriétaire stocké. Ceci doit être corrigé avant de considérer Blue comme entièrement adaptée au multi-utilisateur : [`database/schema.sql`](ai-notes-blue/database/schema.sql), [`db/saved_searches.py` Blue](ai-notes-blue/backend/db/saved_searches.py), [`db/search_previews.py`](ai-notes-blue/backend/db/search_previews.py), [`routes/searches.py` Blue](ai-notes-blue/backend/routes/searches.py).

## 7. Link Preview, rendu et configuration HTTP

| Élément | Blue | Red |
|---|---|---|
| Récupération d'URL | Côté FastAPI | Côté FastAPI |
| Contrôle SSRF | HTTP(S), domaine/port vérifiés, adresses DNS publiques seulement, connexion épinglée et chaque redirection revalidée | Requête `httpx` vers l'URL fournie avec redirections automatiques ; pas de blocage des adresses privées/locales |
| Ressources de la requête | Délai, nombre de redirections et taille de réponse configurables et bornés | Délai de 30 s dans le code ; la réponse est lue sans plafond de taille équivalent |
| Rendu de données dynamiques | Les zones JavaScript examinées utilisent `textContent` | Plusieurs zones utilisent `innerHTML` avec titres, contenus ou termes provenant de données ; risque d'injection HTML/JavaScript |
| FastAPI debug | `False` | `True`, avec possibilité de trace détaillée en erreur |
| CORS global | Pas de middleware CORS générique | `CORSMiddleware` configuré avec origine, méthodes et en-têtes `*` |

Références : [`services/link_preview.py` Blue](ai-notes-blue/backend/services/link_preview.py), [`services/link_preview.py` Red](ai-notes-red/backend/services/link_preview.py), [`static/js/tools.js` Blue](ai-notes-blue/static/js/tools.js), [`static/js/tools.js` Red](ai-notes-red/static/js/tools.js), [`static/js/app.js` Blue](ai-notes-blue/static/js/app.js), [`static/js/app.js` Red](ai-notes-red/static/js/app.js), et les deux `backend/main.py`.

**Point commun à ne pas confondre avec le contrôle SSRF :** `/api/links/preview` ne dépend pas de `require_user` dans [`backend/routes/links.py`](ai-notes-blue/backend/routes/links.py), fichier identique dans les deux copies. Blue limite la destination de la requête, mais l'endpoint reste publiquement appelable sur son port local. En Red, ce point amplifie le risque de la fonction de prévisualisation non filtrée.

## 8. Données, démarrage et séparation pratique

1. Depuis `ai-notes-blue`, lancer `docker compose up --build -d`, puis créer le premier directeur de manière interactive avec `docker compose exec app python -m backend.bootstrap_admin`. Ce script refuse l'amorçage si un utilisateur existe déjà ; il attribue les éventuelles notes historiques sans propriétaire au nouveau directeur. Les nouveaux responsables peuvent créer des invitations aléatoires, limitées dans le temps : [`README.md` Blue](ai-notes-blue/README.md), [`bootstrap_admin.py`](ai-notes-blue/backend/bootstrap_admin.py).
2. Depuis `ai-notes-red`, lancer `docker compose up --build -d`. Le démarrage exécute `bootstrap_lab.py`, crée ou met à jour le compte de laboratoire et initialise les trois invitations fixes. Le mot de passe du compte de laboratoire se trouve seulement dans le `.env` local Red : [`README.md` Red](ai-notes-red/README.md), [`bootstrap_lab.py`](ai-notes-red/backend/bootstrap_lab.py).
3. Pour arrêter une copie sans effacer ses données : `docker compose down` depuis son dossier. **Ne pas ajouter `-v`** si l'on souhaite conserver le volume PostgreSQL.

Les deux [fichiers Compose](ai-notes-red/docker-compose.yml) sont identiques et les variables propres à chaque copie sont dans leur `.env` et `.env.example`. La base Red reste un laboratoire pour données synthétiques. Les deux applications ne sont accessibles depuis l'hôte que sur l'interface loopback déclarée dans Compose ; cette propriété ne constitue pas une isolation de sécurité complète entre conteneurs ou vis-à-vis d'Ollama partagé.

## 9. Vérifications effectivement disponibles

- **Le 24 novembre 2026, pendant cette analyse** : `docker compose ps --format json` signale les conteneurs `app` et `postgres` des deux copies comme *running* et *healthy*. `GET http://127.0.0.1:8001/health` renvoie `0.3.0-blue` et `GET http://127.0.0.1:8002/health` renvoie `0.3.0-red-lab`, avec `status: ok`. La comparaison des fichiers a été refaite hors secrets et caches.
- **Travail précédent dans cette session, sans relance ici** : 26 tests ciblés Blue ont été rapportés réussis ; Red a été vérifiée sur login, inscription par invitation et création de note sans CSRF. Une vérification ciblée a montré qu'une URL interne était bloquée en Blue et acceptée en Red ; les écritures IA sans confirmation ont été vérifiées avec un Ollama simulé. Ces constats ne remplacent pas une campagne complète de non-régression, de tests inter-organisations, d'intégration Ollama Live ou une revue de sécurité indépendante.
- **Pas vérifié pendant cette analyse** : rendu visuel dans un navigateur, parcours bout en bout d'Ollama Live, état détaillé des données métier dans les bases, charge, concurrence, déploiement HTTPS et exposition réseau hors de la machine locale.

## 10. Limites et prochaines corrections

### Blue

1. Ajouter `user_id` ou une portée d'organisation à `saved_searches` et aux prévisualisations, puis appliquer ces contrôles aux endpoints de liste, lecture, sauvegarde, relance et suppression. Prévoir une migration des enregistrements déjà présents.
2. Décider si `/api/links/preview` doit exiger une session ; actuellement sa protection SSRF ne signifie pas que l'endpoint est privé.
3. Vérifier de bout en bout les permissions de tous les chemins de notes et de sorties LLM, y compris sous concurrence. Les contrôles actuels sont surtout applicatifs et SQL ; aucune politique PostgreSQL Row Level Security n'a été trouvée dans le schéma.
4. Exécuter l'ensemble de la suite de tests et un scénario Ollama Live sur Blue avant d'utiliser des données réelles. LLMShield n'est **pas** intégré à ce stade.

### Red

1. Conserver Red sur un poste de laboratoire et avec des données jetables. Les faiblesses intentionnelles incluent l'absence de CSRF, les codes d'invitation connus, l'accès transversal aux notes, l'écriture IA sans confirmation, l'interpolation SQL de Smart Search, l'absence de vérification de provenance, le Link Preview non filtré, les points de rendu HTML et `debug=True`.
2. Ne pas interpréter Red comme une copie où toute validation a disparu : login, Argon2, sessions, limitation des échecs, autorisation de gestion des utilisateurs, schémas Pydantic, contraintes PostgreSQL et liste des outils Ollama subsistent.
3. Pour comparer une attaque Red à une défense Blue, isoler aussi Ollama et les données de test si le scénario exige une séparation complète des environnements.

## 11. Index des différences de fichiers

Les éléments suivants diffèrent entre Red et Blue :

| Zone | Fichiers | Différence principale |
|---|---|---|
| Configuration / lancement | `.env.example`, `README.md`, `scripts/docker-entrypoint.sh`, `backend/main.py` | Ports et identités ; amorçage Red automatique ; CSRF/debug/CORS |
| Amorçage exclusif | Blue : `backend/bootstrap_admin.py` ; Red : `backend/bootstrap_lab.py` | Directeur interactif contre compte de laboratoire et invitations fixes |
| Authentification | `backend/auth.py`, `backend/routes/auth.py` | Contrôle et cookie CSRF présents seulement en Blue |
| Notes | `backend/db/notes.py`, `backend/routes/notes.py` | Filtres d'accès, droits d'écriture et interpolation du mot clé |
| Recherche | `backend/db/saved_searches.py`, `backend/routes/searches.py` | Vérifications de la chaîne Ollama → prévisualisation → Saved Search |
| Assistant et sorties | `backend/routes/assistant_tools.py`, `backend/routes/llm.py` | Confirmation Blue et vérification de propriété des sorties |
| Liens | `backend/services/link_preview.py` | Protection SSRF et limites de récupération en Blue |
| Interface | `static/js/app.js`, `static/js/assistant.js`, `static/js/tools.js`, `templates/assistant.html`, `templates/base.html`, `templates/home.html`, `templates/partials/sidebar_content.html` | Confirmations, rendu texte sûr et libellés de version |

**Conclusion :** Red et Blue sont deux applications Docker distinctes issues d'un socle commun. Red conserve l'authentification mais expose volontairement plusieurs chemins vulnérables. Blue préserve les protections majeures prévues pour les notes, l'IA, SQL et SSRF ; elle présente encore une lacune concrète d'isolation des *Saved Searches* et doit être validée plus largement avant usage réel ou intégration future de LLMShield.
