# Simulateur SmartHome

Rend la maison vivante : fait varier la température, compte la consommation,
exécute les automatisations et crée les alertes. Il tourne **à côté de l'API**
et ne dialogue qu'avec elle, en HTTP (contrat : `docs/api.md`).

## Installation (une seule fois)

```powershell
cd simulator
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Lancement

Il faut **deux terminaux**.

**Terminal 1 : l'API** (voir `backend/README.md`)
```powershell
cd backend
.venv\Scripts\Activate.ps1
python -m uvicorn main:app --reload
```

**Terminal 2 : le simulateur**
```powershell
cd simulator
.venv\Scripts\Activate.ps1
python simulator.py          # mode normal : un tour toutes les 5 s
python simulator.py --fast   # mode accéléré : une journée en une minute
```

`Ctrl+C` arrête le simulateur, qui envoie avant de s'arrêter la consommation de l'heure en cours.

## Ce que fait chaque tour

| Étape | Route utilisée |
|---|---|
| Lire l'état réel de la maison (aucune copie locale) | `GET /rooms`, `GET /devices` |
| Faire varier température et humidité | `PATCH /rooms/{id}` |
| Cumuler la conso des équipements allumés, envoyer **un relevé par heure** | `POST /energy/readings` |
| Exécuter les automatisations (heure, seuil de température) | `GET /automations`, `PATCH /devices/{id}` |
| Détecter les anomalies | `POST /alerts` |

**Température** : thermostat allumé, la pièce monte de 1,5 °C/h vers la consigne
(`value` du thermostat) sans la dépasser. Thermostat éteint, elle redescend de
0,5 °C/h vers 10 °C.

**Automatisations** :
- `time` : se déclenche quand l'heure simulée passe l'heure `at` (heure locale).
- `temperature` : se déclenche au **franchissement** du seuil, une fois, et pas à chaque tour.
- Chaque déclenchement crée une alerte `info`.

**Alertes** : une alerte par anomalie tant qu'elle dure ; elle peut repartir
après un retour à la normale.
- pièce au-dessus de 28 °C → `critical`
- équipement allumé depuis plus de 8 h (`on_since`) → `warning`
- conso totale sur une heure au-dessus de 2,5 kWh → `warning`

## Réglages : `config.py`

Adresse de l'API, intervalle de la boucle, modèle de température, seuils
d'alerte, mode accéléré (`ACCELERATED = True` équivaut à `--fast`).
Une autre adresse d'API se passe aussi en option : `python simulator.py --api http://192.168.1.10:8000`.

## Démo de la soutenance

1. `python seed.py` dans `backend/`, puis lancer l'API.
2. `python simulator.py --fast`.
3. Depuis le front (ou `/docs`), créer une automatisation :
   `{"type": "temperature", "room_id": 1, "operator": "above", "threshold": 24}` → `{"device_id": 2, "state": "off"}`.
4. Régler la consigne du thermostat du salon à 30 : `PATCH /devices/2` avec `{"value": 30}`.
5. En quelques secondes, le salon passe 24 °C, l'automatisation coupe le thermostat,
   l'alerte remonte à l'écran par le WebSocket.

Pour voir l'alerte à 28 °C, régler la consigne de la chambre à 30 (`PATCH /devices/5`)
sans automatisation sur cette pièce.

## Tests

```powershell
python -m pytest tests -q
```
Les tests portent sur la logique (horloge, température, énergie, déclencheurs,
alertes) et n'ont pas besoin de l'API.

## Fichiers

| Fichier | Rôle |
|---|---|
| `simulator.py` | boucle principale (APScheduler), point d'entrée |
| `config.py` | tous les réglages de la démo |
| `api_client.py` | toutes les requêtes HTTP vers l'API |
| `physics.py` | horloge simulée, température, consommation |
| `automations.py` | moteur d'automatisations |
| `anomalies.py` | détection d'anomalies et alertes |
| `tests/test_logic.py` | tests de la logique |

## Limites connues

- En mode accéléré, l'horloge simulée part de l'heure réelle et avance d'1 h par tour :
  les relevés sont datés dans le futur. `GET /energy?period=day` les inclut, la courbe
  s'allonge donc en direct pendant la démo.
- À chaque redémarrage, le simulateur oublie quelles anomalies il a déjà signalées :
  une anomalie toujours en cours est signalée une nouvelle fois.
