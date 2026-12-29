"""Réglages du simulateur SmartHome.

On règle la démo ici, sans toucher au reste du code.
Le mode accéléré peut aussi s'activer au lancement : python simulator.py --fast
"""

# --- API -------------------------------------------------------------------
API_URL = "http://127.0.0.1:8000"
HTTP_TIMEOUT_S = 5            # délai max d'une requête avant abandon


# --- Boucle ----------------------------------------------------------------
# Mode normal : un tour toutes les 5 s, le temps simulé suit l'heure réelle.
# Mode accéléré : un tour toutes les 2,5 s, chaque tour vaut 1 h simulée,
#                 donc 24 tours = une journée en une minute (soutenance).
ACCELERATED = False

LOOP_INTERVAL_S = 5           # mode normal
FAST_LOOP_INTERVAL_S = 2.5    # mode accéléré
FAST_SIM_SECONDS_PER_TICK = 3600


# --- Température -----------------------------------------------------------
OUTDOOR_TEMP_C = 10.0         # sans chauffage, la pièce tend vers cette valeur
HEAT_LOSS_PER_HOUR = 0.5      # °C perdus par heure simulée, chauffage éteint
HEAT_GAIN_PER_HOUR = 1.5      # °C gagnés par heure simulée, chauffage allumé
TEMP_NOISE_C = 0.02           # petite variation aléatoire à chaque tour

HUMIDITY_MIN = 30.0
HUMIDITY_MAX = 70.0
HUMIDITY_NOISE = 0.3          # variation aléatoire de l'humidité à chaque tour


# --- Alertes (détection d'anomalies) ---------------------------------------
ALERT_TEMP_MAX_C = 28.0       # pièce au-dessus -> alerte "critical"
ALERT_DEVICE_ON_MAX_H = 8     # équipement allumé depuis plus de 8 h -> "warning"
ALERT_ENERGY_PEAK_KWH = 2.5   # conso totale sur 1 h simulée au-dessus -> "warning"
                              # (maison entièrement allumée = 2,61 kWh/h)
