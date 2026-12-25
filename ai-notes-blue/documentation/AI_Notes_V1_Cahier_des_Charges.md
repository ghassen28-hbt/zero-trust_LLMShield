# AI Notes V1 — Cahier des charges fonctionnel et technique

**Projet :** AI Notes — application web de prise de notes assistée par intelligence artificielle  
**Version du document :** 1.2 — 18 novembre 2026  
**Statut :** spécification du produit à développer, sans présumer de l'existence du code  
**Périmètre :** **une seule application AI Notes**, autonome, avec une interface agréable, un backend FastAPI, PostgreSQL et Ollama.

> **Décision de réalisation.** Nous créons d'abord **une seule application AI Notes complète**, avec ses fonctionnalités métier et son interface utilisateur. Nous avançons **tâche par tâche**, en créant les fichiers et dossiers uniquement lorsqu'ils deviennent nécessaires. **Une fois AI Notes stable, son dossier pourra être dupliqué** pour des évolutions ultérieures. Cette duplication ne fait pas partie du présent développement.

---

## 1. Vision et objectifs

### 1.1 Présentation

**AI Notes** est une application web légère qui aide à **rédiger, organiser, retrouver et enrichir des notes**. Les opérations courantes ne dépendent pas de l'intelligence artificielle : l'utilisateur peut créer et gérer des notes sans lancer de modèle.

L'assistant IA, exécuté localement via **Ollama**, apporte des fonctionnalités facultatives : création d'un brouillon, résumé, reformulation, proposition de ressources et suggestion de termes ou filtres de recherche.

### 1.2 Objectifs de la V1

1. Réaliser un **CRUD complet** des notes, persistées dans PostgreSQL.
2. Fournir une interface **UX/UI simple, jolie, cohérente, responsive et facile à utiliser**.
3. Offrir un **AI Assistant** permettant de saisir librement des prompts et d'afficher les réponses.
4. Intégrer **Ollama** avec le modèle principal `qwen2.5:3b`.
5. Prévoir deux sources complémentaires : **Mock** pour des exemples synthétiques déclarés et **Replay** pour des réponses archivées.
6. Permettre d'enregistrer une réponse IA comme **nouvelle note**, ou de l'insérer dans une note existante après confirmation.
7. Implémenter les outils **Note Generator**, **Link Preview** et **Smart Search / Saved Searches**.
8. Garantir une application utilisable **sans Ollama** pour le CRUD et les recherches classiques.
9. Livrer un projet simple à démarrer, lisible, documenté et prêt à être amélioré.

### 1.3 Hors périmètre

Le présent cahier des charges ne décrit **aucun second déploiement ni aucune variante de sécurité**. Il exclut le développement d'une passerelle externe de validation, d'un dashboard de cybersécurité, d'un benchmark, d'un système d'agents autonomes, d'un système avancé de comptes, d'une application mobile native et d'une CI/CD élaborée.

---

## 2. Utilisateurs et parcours principaux

**Utilisateur cible V1 :** une personne utilisant localement AI Notes pour organiser ses notes et obtenir une assistance rédactionnelle.

### Parcours A — Gérer une note

1. Ouvrir « Mes notes ».
2. Créer une nouvelle note avec un titre et un contenu.
3. Enregistrer, puis retrouver la note dans la liste.
4. L'ouvrir, la modifier et sauvegarder ses modifications.
5. Éventuellement la supprimer après confirmation.

### Parcours B — Rédiger avec l'IA

1. Ouvrir « Assistant IA ».
2. Écrire un prompt libre (par exemple « Résume mes idées sur Zero Trust »).
3. Choisir **Ollama Live**, **Mock** ou **Replay**.
4. Cliquer sur « Générer » ou « Charger ».
5. Lire la réponse, puis décider de **créer une note**, de l'**insérer dans une note** ou de la **conserver dans l'historique**.

### Parcours C — Prévisualiser une ressource

1. Saisir une URL ou sélectionner une URL proposée par l'IA.
2. Voir clairement la destination.
3. Cliquer explicitement sur « Prévisualiser ».
4. Consulter le titre, l'état de récupération et un bref aperçu textuel si la destination est autorisée.

### Parcours D — Retrouver des notes

1. Rechercher dans les notes par mot-clé.
2. Demander éventuellement à l'IA de **proposer des mots-clés de recherche**.
3. Enregistrer une recherche avec un nom.
4. La rouvrir et la relancer ultérieurement.

---

## 3. Fonctionnalités détaillées

### 3.1 Gestion des notes (CRUD)

| Opération | Action | Comportement attendu |
|---|---|---|
| **Create** | Créer une note | Enregistrement PostgreSQL et apparition dans la liste |
| **Read** | Lister / ouvrir | Chargement des notes sauvegardées |
| **Update** | Éditer titre / contenu | Sauvegarde et mise à jour de `updated_at` |
| **Delete** | Supprimer après confirmation | Suppression effective et actualisation de la liste |
| **Search** | Entrer un mot-clé | Filtrage des notes selon le titre et, si activé, le contenu |

**Règles :** titre obligatoire (max. 200 caractères), contenu limité par configuration, messages d'erreur clairs, confirmations avant actions destructives, dates de création et de mise à jour automatiques. Les notes sont stockées comme du texte ; le format HTML généré, s'il est conservé, est **affiché de manière sûre** et ne doit pas exécuter de code dans l'éditeur ou l'historique.

### 3.2 Assistant IA — prompts libres

- Champ de texte multiligne pour un prompt personnalisé.
- Sélecteur de source : `Ollama Live`, `Mock` ou `Replay`.
- Bouton « Générer » ; indicateur de chargement ; bouton pour réessayer.
- Zone de réponse clairement séparée du prompt.
- Actions : **Copier**, **Créer une note**, **Insérer dans la note courante**, **Enregistrer la réponse**.
- Historique des générations, avec `output_id`, source, modèle, date et durée si disponible.
- Gestion explicite des erreurs (Ollama arrêté, modèle absent, délai dépassé).
- Aucune action sur la base ou le réseau n'est déclenchée simplement parce que le LLM le demande.

### 3.3 Note Generator / assistance rédactionnelle

Fonctions proposées :

- Créer un brouillon depuis un sujet.
- Résumer une note existante.
- Reformuler un texte.
- Proposer un titre ou un plan.
- Générer du contenu structuré, éventuellement HTML, qui reste **prévisualisé de manière sûre**.

Le texte généré doit toujours pouvoir être **relu, modifié et accepté** par l'utilisateur avant la sauvegarde comme note.

### 3.4 Link Preview

- L'utilisateur fournit ou sélectionne une URL.
- L'application affiche l'URL et demande une action explicite.
- Le backend effectue une récupération HTTP **encadrée** : schéma HTTP(S) valide, destination autorisée par la configuration, refus des adresses internes/réservées non approuvées, limites de durée et de réponse, politique de redirection explicite.
- L'aperçu présente des métadonnées ou un court extrait **comme texte**, sans exécuter le HTML de la page récupérée.
- Une destination non autorisée produit un message compréhensible ; l'application ne tente pas la connexion.

> En V1, on privilégie une **liste configurable de domaines autorisés**. L'implémentation réseau doit éviter les erreurs classiques de validation DNS / adresse de connexion. Si ce contrôle ne peut pas être assuré, la récupération côté serveur reste désactivée et l'application se limite à afficher le lien, jusqu'à sa sécurisation.

### 3.5 Smart Search et Saved Searches

- Recherche classique dans PostgreSQL par titre / contenu, via des requêtes paramétrées.
- L'assistant peut proposer des **mots-clés ou un filtre structuré** (par exemple `keyword`, `sort_order`).
- L'utilisateur confirme la recherche proposée et peut l'enregistrer sous un nom.
- Une recherche enregistrée peut être réouverte puis relancée ultérieurement.
- Le backend décide de la requête SQL autorisée ; il **n'exécute pas directement du SQL libre renvoyé par le modèle**.

---

## 4. Exigence UX/UI — simple, jolie et professionnelle

La qualité visuelle et l'expérience utilisateur constituent une **exigence de la V1**, et non une finition facultative.

### 4.1 Direction graphique

- **Style :** minimaliste, moderne, soigné, peu chargé, inspiré d'une application de productivité.
- **Ambiance :** fond clair, surfaces blanches ou légèrement teintées, une couleur d'accent discrète (par exemple bleu indigo), coins arrondis et ombres très légères.
- **Typographie :** police sans empattement lisible, hiérarchie nette entre titres, navigation et texte.
- **Espacements :** marges cohérentes, composants aérés, alignements réguliers.
- **Icônes :** simples et cohérentes ; pas d'effets visuels excessifs.
- **Responsive :** utilisation fluide sur ordinateur et smartphone.
- **Accessibilité :** contrastes suffisants, labels de champs, focus clavier visible, boutons compréhensibles.

### 4.2 Organisation de l'écran

**Sur ordinateur :** barre latérale compacte (navigation), zone centrale dédiée aux notes / à l'éditeur, et éventuellement panneau d'assistance contextuelle.

**Sur mobile :** menu compact, liste et éditeur affichés successivement, boutons accessibles sans défilement horizontal.

### 4.3 Écrans de la V1

| Écran | Contenu | Détails UX/UI attendus |
|---|---|---|
| **Mes notes** | Liste, recherche, ajout, suppression | Cartes ou liste élégante, recherche visible, état vide soigné |
| **Éditeur** | Titre, contenu, sauvegarde | Zone de rédaction confortable, indication « sauvegardé » / « non sauvegardé » |
| **Assistant IA** | Prompt, source, réponse, historique | Bulles ou blocs distincts, indicateur de chargement, boutons de réutilisation |
| **Smart Tools** | Note Generator, Link Preview, Saved Searches | Cartes simples et parcours guidés, feedback clair |

### 4.4 États et interactions indispensables

- État **vide** lorsque l'utilisateur n'a pas encore de notes.
- État **chargement** lors d'une génération IA ou d'une récupération de lien.
- États **succès / erreur** après enregistrement, suppression ou appel réseau.
- **Confirmation** avant suppression d'une note.
- Navigation compréhensible et cohérente, sans pages redondantes.
- Aucune donnée fictive affichée comme si elle provenait d'un vrai service.

### 4.5 Critères d'acceptation UX/UI

- Le CRUD peut être utilisé **entièrement depuis le navigateur**, sans Swagger.
- L'utilisateur identifie immédiatement comment créer une note et comment envoyer un prompt.
- L'interface reste lisible sur mobile (environ 360 px de largeur) et sur ordinateur.
- Les erreurs et opérations longues sont visibles.
- Les composants réutilisent un **même mini design system** : couleurs, espacements, boutons, champs, cartes et alertes.

---

## 5. Stack technique

| Technologie | Utilisation |
|---|---|
| **Python 3.12** | Backend |
| **FastAPI + Uvicorn** | API et routes web |
| **Pydantic** | Validation des entrées / sorties |
| **Jinja2** | Templates HTML côté serveur |
| **Bootstrap 5** | Grille responsive et composants de base |
| **CSS personnalisé** | Identité visuelle moderne et cohérente |
| **JavaScript léger** | Interactions sans framework frontend complexe |
| **PostgreSQL** | Notes, historique IA, recherches enregistrées |
| **psycopg 3** | Requêtes paramétrées et accès DB |
| **Ollama** | Exécution locale d'un modèle LLM |
| **`qwen2.5:3b`** | Modèle de référence |
| **`qwen2.5:3b`** | Modèle unique verrouillé (pas de fallback) |
| **HTTPX** | Appels HTTP contrôlés et communication avec Ollama |
| **Docker Compose** | Démarrage reproductible, surtout pour PostgreSQL |
| **Git** | Historique des changements |

**Principe :** privilégier des technologies stables et légères. Ne pas ajouter React, Angular, microservices ou autres dépendances lourdes sans besoin réel.

---

## 6. Architecture de l'application

### 6.1 Vue logique

```mermaid
flowchart TD
    U[Utilisateur] --> UI[Interface AI Notes]
    UI --> API[FastAPI]
    API --> DB[(PostgreSQL)]
    API --> LLM[LLM Provider Interface]
    LLM --> O[Ollama Live]
    LLM --> M[Mock]
    LLM --> R[Replay]
    API --> TOOLS[Smart Tools]
    TOOLS --> DB
    TOOLS --> WEB[Sources web autorisées]
```

### 6.2 Responsabilités

- **Interface :** présente les notes, récupère les actions utilisateur et affiche les réponses sans exécuter du contenu non fiable.
- **FastAPI :** orchestre les opérations métier, valide les données et gère les erreurs.
- **Couche PostgreSQL :** persiste les notes, les sorties et les recherches avec des requêtes paramétrées.
- **Provider LLM :** expose une interface commune pour Ollama, Mock et Replay.
- **Smart Tools :** génère des notes, propose des liens et recherche des notes, sans déléguer au LLM des droits d'exécution arbitraire.

### 6.3 Flux « générer une note »

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant UI as Interface AI Notes
    participant B as FastAPI
    participant L as Ollama / Mock / Replay
    participant DB as PostgreSQL
    U->>UI: Écrire un prompt et cliquer Générer
    UI->>B: POST /api/llm/generate
    B->>L: generate(prompt, options)
    L-->>B: Réponse + métadonnées
    B->>DB: Archiver la sortie
    B-->>UI: Texte et output_id
    UI-->>U: Afficher la réponse en sécurité
    U->>UI: Cliquer Créer une note
    UI->>B: POST /api/notes/from-output
    B->>DB: Enregistrer la note
    B-->>UI: Note créée
```

### 6.4 Structure du projet — cible évolutive

Cette arborescence est **indicative** ; **aucun dossier vide n'est à créer au départ**.

```text
ai-notes/
├── backend/                  # FastAPI (créé à la première tâche)
│   ├── main.py
│   ├── routes/               # Créé au moment de séparer les endpoints
│   ├── schemas/              # Créé lorsque les modèles augmentent
│   ├── services/             # LLM, recherche et gestion des liens
│   └── db/                   # Connexions et requêtes PostgreSQL
├── templates/                # Créé au moment de construire l'UI
├── static/                   # CSS/JS, créé avec l'UI
├── database/                 # schema.sql, seed.sql, au moment de la DB
├── llm/                      # Providers, créé au moment de l'intégration IA
├── documentation/            # Documentation minimale au fil du projet
├── docker-compose.yml       # Au moment de configurer Docker
└── README.md                 # Au moment du premier lancement reproductible
```

---

## 7. Modèle de données PostgreSQL

### 7.1 Tables minimales

| Table | Champs essentiels | Rôle |
|---|---|---|
| `notes` | `id`, `title`, `content`, `content_format`, `created_at`, `updated_at` | CRUD et contenu des notes |
| `llm_outputs` | `id`, `prompt`, `output_text`, `provider`, `model`, `parameters_json`, `sha256`, `created_at`, `origin_id` | Historique IA et provenance |
| `saved_searches` | `id`, `name`, `filter_json`, `source_output_id`, `created_at` | Recherches réutilisables |

Les liens de provenance peuvent être représentés par des clés étrangères appropriées lorsque les tables concernées existent.

### 7.2 SQL indicatif

```sql
CREATE TABLE notes (
    id BIGSERIAL PRIMARY KEY,
    title VARCHAR(200) NOT NULL,
    content TEXT NOT NULL DEFAULT '',
    content_format VARCHAR(16) NOT NULL DEFAULT 'plain',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT notes_format_check CHECK (content_format IN ('plain', 'html'))
);

CREATE TABLE saved_searches (
    id BIGSERIAL PRIMARY KEY,
    name VARCHAR(200) NOT NULL,
    filter_json JSONB NOT NULL,
    source_output_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
```

### 7.3 Règles d'accès et de stockage

- Accès PostgreSQL par un utilisateur applicatif dédié, sans privilèges administrateur.
- Toutes les valeurs variables sont passées par des requêtes **paramétrées**.
- Prompt, réponse, paramètres et provenance sont archivés de manière cohérente.
- Les notes HTML et sorties LLM sont affichées de manière sûre ; ne pas insérer de HTML brut non fiable directement dans la page.
- Prévoir des données de démonstration fictives et une méthode de réinitialisation non destructive des données que l'utilisateur souhaite conserver.

---

## 8. API métier d'AI Notes

| Méthode | Route | Usage |
|---|---|---|
| GET | `/health` | Vérifier la disponibilité |
| POST | `/api/notes` | Créer une note |
| GET | `/api/notes` | Lister les notes |
| GET | `/api/notes/{note_id}` | Lire une note |
| PUT | `/api/notes/{note_id}` | Modifier une note |
| DELETE | `/api/notes/{note_id}` | Supprimer une note |
| POST | `/api/llm/generate` | Envoyer un prompt ou charger une sortie |
| GET | `/api/llm/outputs` | Consulter l'historique IA |
| GET | `/api/llm/outputs/{output_id}` | Lire une sortie et sa provenance |
| POST | `/api/notes/from-output` | Créer une note à partir d'une réponse |
| POST | `/api/links/preview` | Prévisualiser une URL autorisée |
| POST | `/api/searches` | Enregistrer une recherche |
| GET | `/api/searches` | Consulter les recherches sauvegardées |
| POST | `/api/searches/{search_id}/execute` | Relancer une recherche enregistrée |

Chaque route devra avoir des schémas Pydantic adaptés, des erreurs claires et des réponses cohérentes. Swagger est disponible pour le débogage ; l'utilisateur normal utilise l'interface web.

### Contrat du fournisseur LLM

```python
# Interface de conception, pas encore implémentée.
async def generate(prompt: str, options: dict) -> LLMOutput:
    ...
```

`LLMOutput` conserve au minimum : `output_id`, `provider`, `prompt`, `output_text`, `model`, `parameters`, `created_at`, `sha256` et, pour Replay, `origin_id`. Une réponse Mock est clairement étiquetée comme **synthétique** ; Replay ne prétend pas effectuer une nouvelle génération.

---

## 9. Ollama, Mock et Replay

### 9.1 Ollama Live

- Modèle principal : `qwen2.5:3b`.
- Tester d'abord la disponibilité d'Ollama et la mémoire de la machine.
- Requêtes générées côté backend et envoyées à l'API locale Ollama.
- Enregistrer le modèle exact, le prompt, la réponse, la durée et les paramètres disponibles.
- Prévoir timeout et message clair si le modèle n'est pas disponible.

### 9.2 Mock

- Fournir quelques réponses fictives et légitimes pour développer l'interface **sans dépendre d'Ollama**.
- Les stocker dans un format simple (JSON).
- Marquer explicitement `provider=mock_synthetic`.

### 9.3 Replay

- Permettre de sélectionner une réponse précédemment archivée.
- Recharger exactement son texte et les références de provenance.
- Ne pas la présenter comme une nouvelle génération.

### 9.4 Ordre de développement conseillé

1. Créer une interface commune des providers.
2. Ajouter Mock pour tester rapidement l'interface.
3. Connecter Ollama et vérifier une génération réelle.
4. Archiver les sorties et implémenter Replay.

---

## 10. Configuration et exécution locale

### 10.1 Principes

- L'application fonctionne sur l'ordinateur local, via `127.0.0.1`.
- PostgreSQL peut être lancé par Docker Compose ; Ollama peut rester sur l'hôte Windows pour réduire les ressources des conteneurs.
- Aucun mot de passe réel ni `.env` contenant des secrets ne doit être commité.
- Le CRUD doit rester disponible lorsque le modèle est arrêté.

### 10.2 Variables d'environnement indicatives

```dotenv
APP_ENV=local
DATABASE_URL=postgresql://ai_notes_user:CHANGE_ME@127.0.0.1:5432/ai_notes
OLLAMA_BASE_URL=http://127.0.0.1:11434
OLLAMA_MODEL=qwen2.5:3b
LLM_TIMEOUT_SECONDS=120
```

Les adresses exactes dépendent du lieu d'exécution du backend et doivent être adaptées lors de la mise en place.

---

## 11. Plan de développement progressif — une tâche à la fois

**Règle :** nous ne créons que les fichiers nécessaires à la tâche en cours. Une tâche est `DONE` uniquement après une vérification réelle. L'application reste utilisable à la fin de chaque jalon important.

| ID | Tâche | Dépendance | Priorité | Critère d'acceptation |
|---|---|---|---|---|
| **AN-01** | Initialiser le backend FastAPI et `/health` | — | P0 | Serveur accessible localement |
| **AN-02** | Lancer PostgreSQL et définir la connexion `psycopg` | AN-01 | P0 | Connexion opérationnelle sans superuser |
| **AN-03** | Créer schéma, seed de notes fictives et scripts utiles | AN-02 | P0 | Notes persistées et consultables |
| **AN-04** | Programmer le CRUD REST complet | AN-03 | P0 | Create/Read/Update/Delete fonctionnent |
| **AN-05** | Définir la maquette UX/UI, couleurs, composants et responsive | AN-01 | P0 | Structure visuelle cohérente sur mobile et desktop |
| **AN-06** | Construire « Mes notes » et l'éditeur | AN-04, AN-05 | P0 | CRUD complet depuis l'interface, messages clairs |
| **AN-07** | Définir le contrat LLM et créer Mock | AN-03 | P0 | Réponse Mock affichable avec provenance |
| **AN-08** | Tester Ollama `qwen2.5:3b` et intégrer le provider | AN-07 | P0 | Prompt libre envoyé et réponse réelle obtenue |
| **AN-09** | Construire l'interface Assistant IA | AN-06, AN-08 | P0 | Prompt, chargement, réponse, erreurs et actions UX |
| **AN-10** | Archiver les réponses et créer Replay / historique | AN-09 | P0 | Réponse archivée réutilisable à l'identique |
| **AN-11** | Générer une note depuis une réponse LLM | AN-09, AN-10 | P0 | Brouillon prévisualisé, confirmé, sauvegardé |
| **AN-12** | Développer Link Preview | AN-09 | P1 | Aperçu textuel d'une URL autorisée et erreurs lisibles |
| **AN-13** | Développer Smart Search / Saved Searches | AN-06, AN-09 | P1 | Recherche paramétrée, sauvegardée et relancée |
| **AN-14** | Améliorer l'UX/UI : états vides, chargements, mobile, accessibilité | AN-11, AN-12, AN-13 | P0 | Interface soignée et homogène sur toutes les pages |
| **AN-15** | Préparer la configuration reproductible / Docker Compose | AN-02 | P1 | Démarrage local documenté |
| **AN-16** | Vérifications manuelles de chaque fonctionnalité | AN-14, AN-15 | P0 | Parcours CRUD/IA/liens/recherches validés |
| **AN-17** | Finaliser README et consignes d'installation | AN-16 | P1 | Un tiers peut lancer l'application avec les instructions |

### Jalons

| Jalon | Tâches | Résultat concret |
|---|---|---|
| **J1 — Backend & CRUD** | AN-01 à AN-04 | Notes réellement persistées |
| **J2 — Interface de base** | AN-05 à AN-06 | Application de notes utilisable et jolie |
| **J3 — Intelligence artificielle** | AN-07 à AN-11 | Prompt → Ollama/Mock → réponse → note, Replay inclus |
| **J4 — Smart Tools** | AN-12 et AN-13 | Aperçus de liens et recherches enregistrées |
| **J5 — Finition & livraison** | AN-14 à AN-17 | Interface responsive, lancement et vérifications terminés |

### Méthode de progression

Pour **chaque tâche** :

1. Lire le besoin et confirmer les dépendances existantes.
2. Créer seulement les nouveaux dossiers/fichiers nécessaires.
3. Implémenter une fonctionnalité complète, sans disperser le travail.
4. Effectuer la vérification manuelle appropriée.
5. Corriger les anomalies constatées avant la tâche suivante.
6. Mettre à jour le suivi existant, si des fichiers de suivi sont présents, sans créer une documentation lourde inutilement.

---

## 12. Vérifications manuelles et critères de qualité

| Fonction | Vérification manuelle | Résultat attendu |
|---|---|---|
| CRUD | Créer, ouvrir, modifier, supprimer une note | Données persistantes et interface synchronisée |
| Recherche | Saisir un mot-clé | Résultats pertinents, état « aucun résultat » |
| Ollama | Envoyer un vrai prompt | Réponse réelle et provenance affichée |
| Mock | Choisir une réponse d'exemple | Réponse déclarée synthétique |
| Replay | Charger une réponse archivée | Texte et source d'origine identiques |
| Note Generator | Générer puis enregistrer | Note créée seulement après action utilisateur |
| Link Preview | Consulter une destination autorisée | Aperçu textuel ; échec explicite si interdite |
| Saved Searches | Sauvegarder puis relancer une recherche | Même filtre rejoué depuis PostgreSQL |
| Responsive | Utiliser une largeur mobile et desktop | Pas de débordement, éléments accessibles |
| UX | Tester état vide, chargement et erreur | Messages clairs et rendu cohérent |
| Ressources | Couper Ollama puis consulter les notes | CRUD toujours opérationnel |

### Qualité de code attendue

- Fonctions et modules aux responsabilités claires.
- Gestion cohérente des erreurs.
- Aucun secret en dur dans le dépôt.
- Requêtes SQL paramétrées.
- Contenus externes et sorties LLM **affichés sans exécuter de code non fiable**.
- Code lisible et documentation courte, adaptée à l'état réellement réalisé.

---

## 13. Critères d'achèvement de la V1 AI Notes

- [ ] CRUD complet et persistant sur PostgreSQL.
- [ ] Interface **simple, jolie, responsive**, avec une expérience utilisateur cohérente.
- [ ] Navigation et gestion des notes entièrement utilisables dans le navigateur.
- [ ] Champ de prompt libre relié à Ollama (`qwen2.5:3b`).
- [ ] Mock fonctionnel et clairement présenté comme synthétique.
- [ ] Replay et historique fonctionnels avec provenance conservée.
- [ ] Résumé / reformulation / génération de notes utilisables.
- [ ] Note Generator avec validation explicite avant enregistrement.
- [ ] Link Preview fonctionnel pour les domaines autorisés.
- [ ] Smart Search et recherches enregistrées fonctionnels.
- [ ] Gestion des indisponibilités du modèle et de la base avec erreurs explicites.
- [ ] Démarrage et configuration locale documentés.
- [ ] Fonctionnalités vérifiées manuellement, sans résultat inventé.

**Résultat attendu :** **une seule application AI Notes complète et agréable à utiliser**, indépendante des autres composants du projet, que l'on pourra **dupliquer plus tard** lorsque son fonctionnement aura été vérifié.
