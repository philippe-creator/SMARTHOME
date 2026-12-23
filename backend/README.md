# Backend SmartHome

API REST + WebSocket de la maison connectée simulée.
Implémente le contrat [`../docs/api.md`](../docs/api.md) (v1 + décisions d'équipe du 18/12/2026).

Responsable : **Ibrahima** · branche `feat/backend`

---

## 1. Prérequis

- **Python 3.11 ou plus** (`python --version`)
- Rien d'autre : la base est un fichier SQLite créé automatiquement.

## 2. Installation

Depuis la racine du dépôt :

```bash
cd backend
```

### Créer l'environnement virtuel

Windows (PowerShell) :
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

macOS / Linux :
```bash
python3 -m venv .venv
source .venv/bin/activate
```

> Si PowerShell refuse le script d'activation :
> `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`

**Vérifie que `(.venv)` apparaît au début de ta ligne de terminal.**
S'il n'apparaît pas, l'activation a échoué : `pip install` installerait
alors les paquets dans le Python global au lieu de l'environnement du projet.
Contrôle avec `pip -V`, le chemin affiché doit contenir `.venv`.

### Installer les dépendances

```bash
pip install -r requirements.txt
```

## 3. Initialiser la base

```bash
python seed.py
```

Crée `smarthome.db` et insère le jeu de démonstration :

| Contenu | Détail |
|---|---|
| 2 pièces | Salon (`room_id` 1), Chambre (`room_id` 2) |
| 5 équipements | Lampe plafond, Thermostat, Télévision (salon) · Lampe de chevet, Thermostat (chambre) |
| 31 jours de relevés | consommation horaire, ~6,7 kWh/jour |
| 4 alertes | 2 non lues, 2 lues |
| `on_since` | posé sur les appareils allumés ; la lampe du salon dépasse 8 h, pour que la règle d'alerte ait un cas vivant |
| 2 automatisations | une par heure, une par température |

Le script est **relançable sans créer de doublon**. Pour repartir de zéro :

```bash
python seed.py --reset
```

## 4. Lancer le serveur

```bash
python -m uvicorn main:app --reload
```

> `python -m uvicorn` plutôt que `uvicorn` tout court : si l'environnement
> virtuel n'est pas activé, l'exécutable `uvicorn` n'est pas dans le `PATH`
> et Windows répond `le terme 'uvicorn' n'est pas reconnu`. La forme
> `python -m` fonctionne dans les deux cas.

Si le port 8000 est déjà pris (voir Dépannage), ajouter `--port 8001`.

| | |
|---|---|
| API | http://127.0.0.1:8000 |
| **Swagger (doc interactive)** | **http://127.0.0.1:8000/docs** |
| Schéma OpenAPI | http://127.0.0.1:8000/openapi.json |

`--reload` redémarre automatiquement à chaque sauvegarde de fichier.

## 5. Lancer les tests

```bash
python -m pytest tests -q
```

44 tests, base jetable (ne touche pas à `smarthome.db`).
Même remarque que ci-dessus sur `python -m`.

---

## 6. Configuration

| Réglage | Valeur | Où |
|---|---|---|
| Base de données | `backend/smarthome.db` | `database.py` |
| Surcharge de la base | variable `SMARTHOME_DB_URL` | utilisée par les tests |
| Origines CORS | `http://localhost:5173` et `http://127.0.0.1:5173` | `ALLOWED_ORIGINS` dans `main.py` |
| Port | 8000 | argument `uvicorn --port` |

Si Yoman sert le front sur un autre port, ajouter l'origine dans `ALLOWED_ORIGINS`.

## 7. Organisation du code

| Fichier | Rôle |
|---|---|
| `main.py` | application FastAPI, CORS, toutes les routes |
| `database.py` | moteur SQLite, session, dépendance `get_db` |
| `models.py` | les 5 tables SQLAlchemy |
| `schemas.py` | validation Pydantic + forme exacte des réponses |
| `ws.py` | gestion des connexions WebSocket et diffusion |
| `seed.py` | jeu de démonstration |
| `tests/` | suite pytest |

## 8. Endpoints

### Santé
| Méthode | Route | Réponse |
|---|---|---|
| GET | `/health` | `{"status":"ok","rooms":2,"devices":5}` |

### Pièces
| Méthode | Route | Notes |
|---|---|---|
| GET | `/rooms` | liste des pièces |
| GET | `/rooms/{id}` | la pièce **et ses équipements** · `404` si inconnue |
| PATCH | `/rooms/{id}` | corps `{"temperature":26.3}` et/ou `{"humidity":45}` |

`PATCH /rooms/{id}` renvoie la **Room complète** et pousse `room_updated` sur le
WebSocket. C'est par là que le simulateur fait varier l'ambiance ; sans elle, les
déclencheurs `temperature` et les alertes de seuil ne peuvent jamais se produire.

Bornes : température −50 à 100 °C, humidité 0 à 100 %. Un champ hors bornes ou
inconnu renvoie `422`, un corps vide `400`, une pièce inexistante `404`.

### Équipements
| Méthode | Route | Notes |
|---|---|---|
| GET | `/devices` | filtre optionnel `?room_id=1` |
| GET | `/devices/{id}` | `404` si inconnu |
| PATCH | `/devices/{id}` | corps `{"state":"on"}` et/ou `{"value":42}` |

Le PATCH renvoie **l'objet Device complet mis à jour** et pousse
`device_updated` sur le WebSocket.

**`on_since`** — instant du dernier allumage, `null` quand l'appareil est éteint.
Le champ est en **lecture seule** : le backend le pose au passage `off` → `on`,
l'efface au passage `on` → `off`, et l'envoyer dans un PATCH renvoie `422`. Un
`on` sur un appareil déjà allumé **ne remet pas le compteur à zéro**, sans quoi
une règle du type « allumé depuis plus de 8 h » ne se déclencherait jamais.
C'est le backend qui le calcule parce que lui seul voit toutes les transitions
d'état, y compris après un redémarrage.

Erreurs : `400` corps vide ou valeur hors bornes (0–100 pour un appareil
en `%`) · `404` équipement inconnu · `422` `state` invalide.

### Énergie
| Méthode | Route | Notes |
|---|---|---|
| GET | `/energy` | `?period=day\|week\|month` (défaut `day`) |

Granularité : **horaire** sur `day`, **journalière** sur `week` et `month`
(sinon un mois représenterait 720 points, inexploitable dans un graphique).
Total en kWh cumulé sur la période.

### Alertes
| Méthode | Route | Notes |
|---|---|---|
| GET | `/alerts` | filtre optionnel `?read=false` · triées de la plus récente à la plus ancienne |
| PATCH | `/alerts/{id}` | corps `{"read":true}` |

### Automatisations
| Méthode | Route | Notes |
|---|---|---|
| GET | `/automations` | liste |
| POST | `/automations` | `201` · refuse un `device_id` ou `room_id` inexistant (`400`) |
| PATCH | `/automations/{id}` | activer / désactiver, ou modifier |
| DELETE | `/automations/{id}` | `204` |

Déclencheurs acceptés :
```json
{ "type": "time", "at": "23:00" }
{ "type": "temperature", "room_id": 1, "operator": "above", "threshold": 24 }
```
L'**exécution** des automatisations relève du simulateur (Philippe) ;
le backend ne fait que les stocker et les servir.

### WebSocket
```
ws://127.0.0.1:8000/ws
```
Canal **descendant** : le serveur pousse, le client n'envoie rien.

```json
{ "event": "device_updated", "data": { ...Device complet... } }
{ "event": "room_updated",   "data": { ...Room complète... } }
{ "event": "alert_created",  "data": { ...Alert complète... } }
```

Exemple côté front :
```js
const ws = new WebSocket("ws://127.0.0.1:8000/ws");
ws.onmessage = (e) => {
  const { event, data } = JSON.parse(e.data);
  if (event === "device_updated") majEquipement(data);
  if (event === "room_updated")   majPiece(data);
  if (event === "alert_created")  ajouterAlerte(data);
};
```

---

## 9. Écarts avec `docs/api.md`

Tout ce qui suit est implémenté et testé, mais pas encore inscrit dans
`docs/api.md`. Philippe met le contrat à jour une fois la PR relue.

| Ajout | Demandé par | État |
|---|---|---|
| `POST /energy/readings` | besoin du simulateur | validé par Philippe le 23/12 |
| `POST /alerts` | besoin du simulateur | validé par Philippe le 23/12 |
| `PATCH /rooms/{id}` + `room_updated` | Philippe, 23/12 | implémenté le 23/12 |
| champ `on_since` sur `Device` | Philippe, 23/12 | implémenté le 23/12 |

Formats :

```json
POST /energy/readings
{ "device_id": 1, "t": "2026-12-21T09:00:00Z", "kwh": 0.42 }

POST /alerts
{ "level": "warning", "message": "...", "room_id": 1, "device_id": null }

PATCH /rooms/1
{ "temperature": 26.3, "humidity": 45 }
```

`POST /alerts` renvoie `201` + l'alerte complète et diffuse `alert_created`.
`PATCH /rooms/{id}` renvoie `200` + la Room complète et diffuse `room_updated`.

Les deux `POST` restent marqués `[A VALIDER]` dans Swagger tant que
`docs/api.md` n'est pas à jour.

---

## 10. Dépannage

| Symptôme | Cause probable |
|---|---|
| `ModuleNotFoundError: fastapi` | environnement virtuel non activé |
| `no such table: rooms` | `python seed.py` pas encore lancé |
| `no such column: devices.on_since` | base créée avant l'ajout du champ → supprimer `smarthome.db` et relancer `python seed.py` |
| Front bloqué par CORS | origine absente de `ALLOWED_ORIGINS` dans `main.py` |
| `/energy` renvoie `total: 0` | base vide → relancer `python seed.py` |
| `Address already in use` | un serveur tourne déjà sur le port 8000 |
| `le terme 'pytest' n'est pas reconnu` | environnement virtuel non activé → utiliser `python -m pytest` |
| `le terme 'uvicorn' n'est pas reconnu` | idem → utiliser `python -m uvicorn` |
| `[WinError 10013] socket ... forbidden` | le port 8000 est déjà pris par un autre programme |

### Port 8000 déjà occupé (Windows)

Identifier le programme qui le tient :

```powershell
netstat -ano | findstr :8000
tasklist /FI "PID eq <le PID affiché>"
```

Puis l'arrêter (`Ctrl` + `C` dans son terminal, ou `Stop-Process -Id <PID>`),
ou lancer SmartHome ailleurs :

```powershell
python -m uvicorn main:app --reload --port 8001
```

Dans ce cas l'API n'est plus à l'adresse du contrat : **prévenir le front**,
qui pointe sur `127.0.0.1:8000` par défaut. Le CORS n'est pas concerné, il
dépend de l'origine du front (`5173`), pas du port du backend.
