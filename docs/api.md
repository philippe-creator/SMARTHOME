 Contrat d'API – SmartHome v1

Base URL : `http://127.0.0.1:8000`
Format : JSON · clés en `snake_case` · dates en ISO 8601 UTC

## Objets

### Room
```json
{ "id": 1, "name": "Salon", "temperature": 21.5, "humidity": 45 }
```

### Device
`type` : `light` | `thermostat` | `appliance`
`state` : `"on"` | `"off"`
```json
{
  "id": 1,
  "room_id": 1,
  "name": "Lampe plafond",
  "type": "light",
  "state": "on",
  "value": 80,
  "unit": "%",
  "power_w": 12.5
}
```

### Alert
`level` : `info` | `warning` | `critical`
```json
{
  "id": 1,
  "level": "warning",
  "message": "Temperature anormale au Salon (28.4 C)",
  "room_id": 1,
  "device_id": null,
  "created_at": "2026-12-10T09:30:00Z",
  "read": false
}
```

### Automation
```json
{
  "id": 1,
  "name": "Extinction du salon",
  "enabled": true,
  "trigger": { "type": "time", "at": "23:00" },
  "action": { "device_id": 1, "state": "off" }
}
```

## Endpoints

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | état de l'API |
| GET | `/rooms` | liste des pièces |
| GET | `/rooms/{id}` | une pièce + ses devices |
| GET | `/devices` | tous les équipements (filtre `?room_id=1`) |
| GET | `/devices/{id}` | un équipement |
| PATCH | `/devices/{id}` | allumer / éteindre / régler |
| GET | `/energy` | consommation (`?period=day\|week\|month`) |
| GET | `/alerts` | liste des alertes (filtre `?read=false`) |
| PATCH | `/alerts/{id}` | marquer comme lue |
| GET | `/automations` | liste des automatisations |
| POST | `/automations` | créer une automatisation |
| PATCH | `/automations/{id}` | activer / désactiver |
| DELETE | `/automations/{id}` | supprimer |
| WS | `/ws` | notifications temps réel |

## Exemples

### PATCH /devices/1
Requête :
```json
{ "state": "off" }
```
Réponse `200` : l'objet Device complet mis à jour.

### GET /energy?period=day
```json
{
  "period": "day",
  "unit": "kWh",
  "total": 8.4,
  "points": [
    { "t": "2026-12-10T08:00:00Z", "value": 0.42 },
    { "t": "2026-12-10T09:00:00Z", "value": 0.55 }
  ]
}
```

### WebSocket /ws
Messages poussés par le serveur :
```json
{ "event": "device_updated", "data": { "id": 1, "state": "off" } }
{ "event": "alert_created", "data": { "id": 7, "level": "critical" } }
```

## Erreurs
```json
{ "detail": "Device not found" }
```
`400` requête invalide · `404` introuvable · `422` validation
## Décisions de l'équipe (18/12/2026)

**Maison de démo : 2 pièces**

| room_id | Pièce   | Équipements |
|---|---|---|
| 1 | Salon   | Lampe plafond (`light`), Thermostat (`thermostat`), Télévision (`appliance`) |
| 2 | Chambre | Lampe de chevet (`light`), Thermostat (`thermostat`) |

**Unité d'énergie : kWh** (points horaires, total cumulé sur la période).

**Déclencheurs d'automatisation : heure ET température**
```json
{ "type": "time", "at": "23:00" }
{ "type": "temperature", "room_id": 1, "operator": "above", "threshold": 24 }
```
`operator` : `above` | `below`

## Contrat v2 (validé à trois le 23/12/2026)

### Device : nouveau champ `on_since`
Lecture seule. Date de passage à `on` en ISO 8601 UTC, ou `null` si l'équipement est éteint.
Le backend le pose au passage off → on et l'efface au passage on → off.
Un `on` envoyé sur un équipement déjà allumé ne remet pas le compteur à zéro.
L'envoyer dans un `PATCH /devices/{id}` renvoie `422`.
```json
{ "id": 1, "room_id": 1, "name": "Lampe plafond", "type": "light", "state": "on",
  "value": 80, "unit": "%", "power_w": 12.5, "on_since": "2026-12-23T08:00:00Z" }
```

### Nouvelles routes

| Méthode | Route | Rôle | Qui appelle |
|---|---|---|---|
| PATCH | `/rooms/{id}` | mettre à jour température / humidité | simulateur |
| POST | `/energy/readings` | enregistrer un relevé de consommation | simulateur |
| POST | `/alerts` | créer une alerte | simulateur |

### PATCH /rooms/1
Requête (au moins un des deux champs) :
```json
{ "temperature": 26.3, "humidity": 45 }
```
Réponse `200` : l'objet Room complet. Diffuse `room_updated` sur `/ws`.
`400` corps vide · `404` pièce inconnue · `422` humidité hors de 0–100

### POST /energy/readings
Requête :
```json
{ "device_id": 1, "t": "2026-12-23T09:00:00Z", "kwh": 0.42 }
```
Réponse `201` : le même objet que `GET /energy?period=day`.
`400` device_id inconnu · `422` kwh négatif

### POST /alerts
Requête :
```json
{ "level": "warning", "message": "Temperature anormale au Salon (28.4 C)", "room_id": 1, "device_id": null }
```
Réponse `201` : l'objet Alert complet (`id`, `created_at`, `read: false`). Diffuse `alert_created` sur `/ws`.

### WebSocket : nouvel événement
```json
{ "event": "room_updated", "data": { "id": 1, "name": "Salon", "temperature": 26.3, "humidity": 45 } }
```
Les événements `device_updated`, `alert_created` et `room_updated` envoient l'objet complet.

### Granularité de /energy
`day` : un point par heure · `week` et `month` : un point par jour *(à confirmer par Yoman)*