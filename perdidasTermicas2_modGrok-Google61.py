# -*- coding: utf-8 -*-
"""
SIMULADOR HIGROTERMICO SIMPLIFICADO DE VIVIENDA
Compatible con Python 3.8. Interfaz Tkinter; gráficos Matplotlib opcionales.
CoolProp HumidAirProp se utiliza si está instalado; existe alternativa psicrométrica.

Modelo:
- Un nodo térmico y uno de humedad por estancia.
- Al simular la vivienda completa, cada estancia conserva su propio nodo térmico y de humedad.
 Las estancias intercambian energía y humedad a través de las conexiones configuradas..
- Paso temporal configurable (por defecto 1 hora).
- Transmisión, ventilación, ganancias internas/solares, calefacción,
  deshumidificación y riesgo de condensación superficial.

IMPORTANTE:
Los valores geométricos iniciales son ejemplos heredados/adaptados, no una
caracterización validada de una vivienda real. Deben revisarse antes de usar
los resultados para tomar decisiones constructivas o energéticas.
"""

import os
import json
import math
import copy
import calendar
import hashlib
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

APP_TITLE = "Simulador higrotérmico simplificado"
CONFIG_FILE = "vivienda_config.json"
P_ATM = 101325.0
RHO_AIR = 1.20
CP_AIR = 1006.0
H_FG = 2450000.0
SECONDS_PER_HOUR = 3600.0
# W por cada m³/h de ventilación y cada K. Igual a rho·cp/3600.
VENT_HEAT_W_PER_M3H_K = RHO_AIR * CP_AIR / SECONDS_PER_HOUR

DEFAULT_WEATHER = [
    # Hora, temperatura exterior (°C), humedad relativa exterior (%), radiación (W/m²), velocidad viento, dirección viento
    [0, 8.2, 88, 0, 2.5, 270], [1, 7.3, 93, 0, 2.5, 270], [2, 6.6, 99, 0, 2.5, 270],
    [3, 6.2, 100, 0, 2.5, 270], [4, 6.0, 100, 0, 2.5, 270], [5, 6.2, 100, 0, 2.5, 270],
    [6, 6.6, 100, 0, 2.5, 270], [7, 7.3, 100, 0, 2.5, 270], [8, 8.2, 100, 10, 2.5, 270],
    [9, 9.3, 100, 40, 2.5, 270], [10, 10.5, 98, 100, 2.5, 270], [11, 11.7, 95, 180, 2.5, 270],
    [12, 12.7, 93, 250, 2.5, 270], [13, 13.7, 74, 350, 2.5, 270], [14, 14.4, 67, 450, 2.5, 270],
    [15, 14.8, 62, 500, 2.5, 270], [16, 15.0, 57, 450, 2.5, 270], [17, 14.8, 74, 250, 2.5, 270],
    [18, 14.4, 68, 100, 2.5, 270], [19, 13.7, 74, 20, 2.5, 270], [20, 12.8, 70, 0, 2.5, 270],
    [21, 11.7, 68, 0, 2.5, 270], [22, 10.5, 69, 0, 2.5, 270], [23, 9.3, 72, 0, 2.5, 270]
]
DEFAULT_CONFIG = {
    "pressure_pa": 101325.0,
    "target_temperature": 20.0,
    "target_rh": 60.0,
    "initial_temperature": 18.0,
    "initial_rh": 85.0,
    "people": 1,
    "occupancy_start": 8,
    "occupancy_end": 23,
    "moisture_per_person_g_h": 55.0,
    "sensible_gain_per_person_w": 70.0,
    "internal_gain_w": 0.0,
    "thermal_mass_j_m2k": 100000.0,
    "air_changes_h": 0.35,
    "ventilation_max_ach": 2.0,
    "ventilation_control": True,
    "dehumidifier_l_day": 12.0,
    "dehumidifier_power_kw": 0.22,
    "dehumidifier_heat_factor": 1.0,
    "heater_kw": 3.8,
    "heating_type": "butane",  # butane / electric / heat_pump
    "heat_pump_cop": 3.0,
    # "combustion_moisture_g_kwh": 75.0, # esta infravalorado...
    "combustion_moisture_g_kwh": 121.1,
    "exterior_absorptance": 0.55,
    "ground_temperature": 14.0,
    # Parámetros del modelo extendido (2N + Buffering + Condensación en vidrios)
    "hygroscopic_buffer_factor": 2.5,      # Multiplicador de capacidad higroscópica (1.0 = solo aire, 2.5 = típico amueblado/yeso)
    "internal_coupling_w_m2k": 8.0,        # Coeficiente convectivo-radiativo aire <-> masa térmica (W/m²K)
    "solar_mass_fraction": 0.60,           # Fracción de ganancia solar que absorbe directamente la masa (suelo/muros)
    "solar_factor": 0.55,
    "solar_enabled": True,
    "weather": DEFAULT_WEATHER,
    "connections": [
        {
            "room_a": "SALON",
            "room_b": "COCINA",
            "type": "open",
            "ventilation_transfer_factor": 0.5
        },
        {
            "room_a": "COCINA",
            "room_b": "PASILLO",
            "type": "ajar",
            "ventilation_transfer_factor": 0.3
        }
    ],
    "rooms": [
        {
            "name": "SALON", "height": 2.6, "floor_area": 40.0,
            "window_area": 7.5, "window_u": 2.4,
            "wall_area": 35.0, "wall_u": 1.1,
            "roof_area": 0.0, "roof_u": 0.85,
            "floor_exposed_area": 0.0, "floor_u": 1.6,
            "floor_against_ground": True,
            "air_changes_h": 0.35, "thermal_mass_j_m2k": 100000.0,
            "people": 1,
            "internal_gain_w": 0.0,
            "dehumidifier_enabled": False,
            "dehumidifier_l_day": 12.0,
            "dehumidifier_power_kw": 0.22,
            "heater_enabled": True,
            "heater_kw": 3.8,
            "heating_type": "butane",
            "butane_flued": False,
            "windows_open": False,
            "window_open_ratio": 0.5,
            "window_open_height": 1.2,
            "window_ventilation_mode": "single_sided",
            "window_airflow_m3_h": None,
            "window_discharge_coefficient": 0.60,
            "hygroscopic_buffer_factor": 2.5,
            "internal_coupling_w_m2k": 7.8,
            "solar_mass_fraction": 0.60
        },
        {
            "name": "COCINA", "height": 2.6, "floor_area": 20.0,
            "window_area": 5.0, "window_u": 2.4,
            "wall_area": 22.0, "wall_u": 1.1,
            "roof_area": 0.0, "roof_u": 0.85,
            "floor_exposed_area": 0.0, "floor_u": 1.6,
            "floor_against_ground": True,
            "air_changes_h": 0.50, "thermal_mass_j_m2k": 100000.0,
            "people": 0, "internal_gain_w": 0.0,
            "dehumidifier_enabled": True,
            "dehumidifier_l_day": 12.0,
            "dehumidifier_power_kw": 0.22,
            "heater_enabled": False,
            "heater_kw": 3.8,
            "heating_type": "butane",
            "butane_flued": False,
            "windows_open": False,
            "window_open_ratio": 0.5,
            "window_open_height": 1.2,
            "window_ventilation_mode": "single_sided",
            "window_airflow_m3_h": None,
            "window_discharge_coefficient": 0.60,
            "hygroscopic_buffer_factor": 1.3,
            "internal_coupling_w_m2k": 8.5,
            "solar_mass_fraction": 0.65
        },
        {
            "name": "PASILLO", "height": 2.5, "floor_area": 15.0,
            "window_area": 0.0, "window_u": 2.4,
            "wall_area": 18.0, "wall_u": 1.1,
            "roof_area": 0.0, "roof_u": 0.85,
            "floor_exposed_area": 0.0, "floor_u": 1.6,
            "floor_against_ground": True,
            "air_changes_h": 0.35, "thermal_mass_j_m2k": 100000.0,
            "people": 0,
            "internal_gain_w": 0.0,
            "dehumidifier_enabled": False,
            "dehumidifier_l_day": 12.0,
            "dehumidifier_power_kw": 0.22,
            "heater_enabled": False,
            "heater_kw": 3.8,
            "heating_type": "butane",
            "butane_flued": False,
            "windows_open": False,
            "window_open_ratio": 0.5,
            "window_open_height": 1.2,
            "window_ventilation_mode": "single_sided",
            "window_airflow_m3_h": None,
            "window_discharge_coefficient": 0.60,
            "hygroscopic_buffer_factor": 2.0,
            "internal_coupling_w_m2k": 8.0,
            "solar_mass_fraction": 0.50
        }
    ],
    "latitude_deg": 42.5,
    "longitude_deg": -8.0,
    "altitude_m": None,
    "solar_date": date.today().isoformat(),
    "solar_utc_offset_hours": None,
    "solar_glazing_area_factor": 0.90,
    "solar_ground_reflectance": 0.20,
    "solar_shading_factor": 1.0,
    "solar_hour_reference": "interval_end",

    # Metadatos del perfil meteorológico descargado.
    "weather_times": [],
    "weather_timezone": None,
    "weather_utc_offset_seconds": None,
    "weather_source": "manual"
}

# CONEXIONES ENTRE ESTANCIAS
DOOR_DEFAULTS = {
    "open": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 1.0,
        "discharge_coefficient": 0.62
    },
    "ajar": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 0.12,
        "discharge_coefficient": 0.62
    },
    "closed_gap": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 0.015,
        "discharge_coefficient": 0.62
    },
    "custom": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 1.0,
        "discharge_coefficient": 0.62
    }
}

SOLAR_ORIENTATIONS = {
    "N": 0.0,
    "NE": 45.0,
    "E": 90.0,
    "SE": 135.0,
    "S": 180.0,
    "SO": 225.0,
    "O": 270.0,
    "NO": 315.0,

    # Alias por compatibilidad.
    "NW": 315.0,
    "W": 270.0,
    "SW": 225.0
}

THERMAL_MASS_PRESETS = {
    "Ligera": 30000.0,
    "Media": 60000.0,
    "Pesada": 120000.0,
    "Muy pesada": 200000.0
}

U_VALUE_PRESETS = {
    "window_u": {
        "Vidrio simple + marco convencional": 5.7,
        "Doble vidrio convencional": 2.7,
        "Doble vidrio bajo emisivo": 1.6,
        "Triple vidrio aislante": 0.9
    },

    "wall_u": {
        "Mampostería de piedra maciza gruesa": 1.6,
        "Fábrica de ladrillo sin cámara": 1.8,
        "Doble hoja con cámara sin aislamiento": 1.3,
        "Doble hoja con cámara aislada": 0.65,
        "Muro con aislamiento continuo 8-10 cm": 0.35
    },

    "roof_u": {
        "Cubierta sin aislamiento": 1.8,
        "Cubierta con aislamiento 5 cm": 0.65,
        "Cubierta con aislamiento 8 cm": 0.45,
        "Cubierta con aislamiento 12 cm": 0.30
    },

    "floor_u": {
        "Suelo sin aislamiento": 1.5,
        "Suelo con aislamiento 5 cm": 0.55,
        "Suelo con aislamiento 8 cm": 0.40,
        "Suelo con aislamiento 10 cm": 0.32
    }
}

ROOM_FINISH_PRESETS = {
    "Superficies impermeables / alicatado (Baño, Cocina)": {
        "hygroscopic_buffer_factor": 1.15,
        "internal_coupling_w_m2k": 8.5,
        "solar_mass_fraction": 0.65
    },
    "Yeso pintado estándar sin mobiliario": {
        "hygroscopic_buffer_factor": 1.60,
        "internal_coupling_w_m2k": 8.0,
        "solar_mass_fraction": 0.60
    },
    "Yeso pintado + mobiliario estándar (Salón, Pasillo)": {
        "hygroscopic_buffer_factor": 2.40,
        "internal_coupling_w_m2k": 7.8,
        "solar_mass_fraction": 0.60
    },
    "Madera, textiles abundantes o revoco de arcilla/cal (Dormitorio)": {
        "hygroscopic_buffer_factor": 3.20,
        "internal_coupling_w_m2k": 7.2,
        "solar_mass_fraction": 0.55
    }
}

GRAVITY = 9.80665

PARAMETER_TIPS = {
    "pressure_pa":
        "Presión absoluta del aire en Pa. Determina las relaciones "
        "psicrométricas entre temperatura, humedad y presión de vapor.",

    "initial_temperature":
        "Temperatura seca inicial de la estancia al comenzar la simulación.",

    "initial_rh":
        "Humedad relativa inicial. Junto con la temperatura inicial "
        "determina la humedad específica inicial.",

    "target_temperature":
        "Temperatura de consigna. Activa o limita el funcionamiento "
        "de la calefacción.",

    "target_rh":
        "Humedad relativa de consigna a la temperatura objetivo. "
        "Se transforma en una humedad específica de referencia "
        "que permanece constante durante la simulación.",

    "thermal_mass_j_m2k":
        "Inercia térmica de la estancia. Capacidad térmica efectiva "
        "de la masa constructiva acoplada al aire por m² de suelo. "
        "Cuanto mayor es, más energía se necesita para cambiar la temperatura.",

    "internal_gain_w":
        "Aporte térmico medio de equipos y aparatos. Potencia térmica "
        "sensible que aportan aparatos, iluminación y otras fuentes "
        "internas no modelizadas individualmente.",

    "moisture_per_person_g_h":
        "Generación de vapor de agua por persona y hora, expresada en g/h.",

    "sensible_gain_per_person_w":
        "Potencia térmica sensible aportada por cada persona presente.",

    "air_changes_h":
        "Renovaciones de aire por hora permanentes de la estancia. "
        "Representa infiltración o ventilación base, no la apertura "
        "controlada de ventanas.",

    "ventilation_max_ach":
        "Límite máximo de renovaciones totales por hora, incluyendo "
        "la ventilación base. El caudal adicional también está limitado "
        "por la apertura de las ventanas.",

    "dehumidifier_l_day":
        "Capacidad nominal de extracción de agua del deshumidificador, "
        "expresada en litros por día. La capacidad efectiva depende "
        "de la temperatura y la humedad del aire.",

    "dehumidifier_power_kw":
        "Potencia eléctrica nominal del deshumidificador en kW.",

    "dehumidifier_heat_factor":
        "Factor aplicado a la aportación térmica asociada al consumo "
        "eléctrico del deshumidificador. El calor latente recuperado "
        "por la condensación se contabiliza separadamente.",

    "heater_kw":
        "Potencia térmica suministrada cuando la calefacción está "
        "encendida. No es una potencia modulada por el simulador.",

    "solar_factor":
        "Factor solar g del acristalamiento. Representa la fracción "
        "de radiación solar que acaba entrando en el recinto.",

    "solar_glazing_area_factor":
        "Coeficiente para transformar la superficie total del hueco "
        "en una superficie acristalada efectiva. Un valor 0,90 "
        "supone un 10 % de superficie ocupada por marco.",

    "solar_shading_factor":
        "Factor de reducción solar por persianas, cortinas, aleros, "
        "vegetación u obstáculos. 1 significa sin reducción; "
        "0,5 significa que solo se considera el 50 % de la ganancia.",

    "solar_ground_reflectance":
        "Reflectancia solar del terreno. 0,20 representa un suelo "
        "de reflectancia moderada.",

    "latitude_deg":
        "Latitud geográfica decimal. Positiva al norte del ecuador.",

    "longitude_deg":
        "Longitud geográfica decimal. Positiva al este de Greenwich "
        "y negativa al oeste.",

    "altitude_m":
        "Altitud de la vivienda sobre el nivel del mar, en metros. "
        "Puede dejarse vacía para utilizar la elevación del modelo meteorológico."
}

# ---------------------------------------------------------------------------
# PSICROMETRIA
# ---------------------------------------------------------------------------

class Psychrometrics:
    """Funciones psicrométricas. SI: Pa, kg/kg de aire seco, °C y kJ/kg."""

    def __init__(self):
        self.coolprop = False
        try:
            from CoolProp.HumidAirProp import HAPropsSI
            self._ha = HAPropsSI
            self.coolprop = True
        except Exception:
            self._ha = None

    @staticmethod
    def saturation_pressure_pa(t_c):
        # Buck simplificada, válida para el rango habitual de edificios.
        return 611.21 * math.exp((18.678 - t_c / 234.5) *
                                 (t_c / (257.14 + t_c)))

    def humidity_ratio(self, t_c, rh, pressure=P_ATM):
        rh = max(0.0, min(100.0, float(rh))) / 100.0
        if self.coolprop:
            try:
                return float(self._ha("W", "T", t_c + 273.15,
                                      "P", pressure, "R", rh))
            except Exception:
                pass
        pws = self.saturation_pressure_pa(t_c)
        pv = min(rh * pws, pressure * 0.99)
        return 0.621945 * pv / (pressure - pv)

    def relative_humidity(self, t_c, w, pressure=P_ATM):
        w = max(0.0, float(w))
        if self.coolprop:
            try:
                return max(0.0, min(100.0, 100.0 * float(
                    self._ha("R", "T", t_c + 273.15, "P", pressure, "W", w))))
            except Exception:
                pass
        pv = pressure * w / (0.621945 + w)
        return max(0.0, min(100.0, 100.0 * pv /
                            self.saturation_pressure_pa(t_c)))

    def dew_point(self, t_c, w, pressure=P_ATM):
        if w <= 0:
            return -80.0
        if self.coolprop:
            try:
                rh = self.relative_humidity(t_c, w, pressure) / 100.0
                return float(self._ha("D", "T", t_c + 273.15,
                                      "P", pressure, "R", rh)) - 273.15
            except Exception:
                pass
        pv = pressure * w / (0.621945 + w)
        # Inversión numérica robusta de la presión de saturación.
        lo, hi = -80.0, 80.0
        for _ in range(60):
            mid = (lo + hi) / 2.0
            if self.saturation_pressure_pa(mid) < pv:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    def enthalpy_kj_kg(self, t_c, w):
        return 1.006 * t_c + w * (2501.0 + 1.86 * t_c)


# ---------------------------------------------------------------------------
# MODELO FISICO MULTIESTANCIA
# ---------------------------------------------------------------------------
def clamp(value, low, high):
    return max(low, min(high, value))

def room_geometry(room):
    """Volumen de una estancia en m³."""
    return max(0.1, float(room["height"]) * float(room["floor_area"]))

def room_envelope_ua(room):
    """
    Calcula la conductancia térmica de la envolvente,
    sin incluir la ventilación, en W/K.
    """

    return (
        room_window_area_total(room)
        * float(room.get("window_u", 0.0)) +

        float(room.get("wall_area", 0.0))
        * float(room.get("wall_u", 0.0)) +

        float(room.get("roof_area", 0.0))
        * float(room.get("roof_u", 0.0)) +

        float(room.get("floor_exposed_area", 0.0))
        * float(room.get("floor_u", 0.0))
    )

def room_ua(room, ach_override=None, temperature=None,
            humidity_ratio=0.0, pressure=P_ATM):
    """
    Calcula la conductancia térmica total de una estancia.

    Si se proporcionan temperatura, humedad específica y presión,
    calcula el UA de ventilación a partir de la masa de aire seco.

    Sin esos parámetros utiliza la aproximación convencional
    basada en RHO_AIR y CP_AIR.
    """

    ach = (
        float(room.get("air_changes_h", 0.0))
        if ach_override is None
        else max(0.0, float(ach_override))
    )

    volume = room_geometry(room)

    if temperature is None:

        ua_vent = (
            VENT_HEAT_W_PER_M3H_K
            * ach
            * volume
        )

    else:

        dry_mass = dry_air_mass(
            volume,
            float(temperature),
            max(0.0, float(humidity_ratio)),
            pressure
        )

        cp_moist = (
            CP_AIR
            + 1860.0 * max(0.0, float(humidity_ratio))
        )

        mass_flow_kg_s = (
            dry_mass * ach / 3600.0
        )

        ua_vent = (
            mass_flow_kg_s * cp_moist
        )

    return max(
        0.0,
        room_envelope_ua(room) + ua_vent
    )

def room_capacity(room, thermal_mass_override=None):
    """Capacidad térmica efectiva de la estancia, J/K."""
    volume = room_geometry(room)

    mass_area = (
        float(room.get("thermal_mass_j_m2k", 100000.0))
        if thermal_mass_override is None
        else float(thermal_mass_override)
    )

    return (
        RHO_AIR * CP_AIR * volume +
        max(0.0, mass_area) * float(room["floor_area"])
    )

def exact_thermal_step(t0, tout, ua, capacity, gains_w, dt_s):
    """
    Solución exacta de:
        C*dT/dt = UA*(Text-T) + ganancias

    Se supone que UA, Text y las ganancias permanecen constantes
    durante el subpaso.
    """
    if capacity <= 0:
        return t0

    if ua <= 1e-12:
        return t0 + gains_w * dt_s / capacity

    decay = math.exp(-ua * dt_s / capacity)

    return (
        tout +
        (t0 - tout) * decay +
        (gains_w / ua) * (1.0 - decay)
    )

def room_window_area_total(room):
    """
    Devuelve la superficie total de los huecos acristalados.

    Si existen grupos de ventanas, suma sus superficies.
    Para configuraciones antiguas utiliza window_area.
    """

    groups = room.get("window_groups")

    if isinstance(groups, list) and groups:
        return sum(
            max(0.0, float(group.get("area_m2", 0.0)))
            for group in groups
        )

    return max(
        0.0,
        float(room.get("window_area", 0.0))
    )

def fetch_open_meteo_weather(config, forecast_hours=24):
    """
    Descarga un perfil meteorológico horario de Open-Meteo.

    Utiliza las coordenadas GPS y, opcionalmente, la altitud
    configuradas para la vivienda.

    Obtiene:
        - Temperatura exterior.
        - Humedad relativa exterior.
        - Radiación global horizontal GHI.
        - Radiación directa normal DNI.
        - Radiación difusa horizontal DHI.
        - Velocidad y dirección del viento.

    Devuelve un diccionario preparado para incorporarse
    directamente a la configuración JSON.

    El horizonte se inicia en la hora de predicción disponible
    más próxima y cubre forecast_hours horas.
    """

    latitude = float(config["latitude_deg"])
    longitude = float(config["longitude_deg"])

    if not -90.0 <= latitude <= 90.0:
        raise ValueError(
            "La latitud debe estar entre -90 y 90 grados."
        )

    if not -180.0 <= longitude <= 180.0:
        raise ValueError(
            "La longitud debe estar entre -180 y 180 grados."
        )

    forecast_hours = int(forecast_hours)

    if not 1 <= forecast_hours <= 384:
        raise ValueError(
            "El horizonte debe estar entre 1 y 384 horas."
        )

    hourly_variables = (
        "temperature_2m,"
        "relative_humidity_2m,"
        "shortwave_radiation,"
        "direct_normal_irradiance,"
        "diffuse_radiation,"
        "wind_speed_10m,"
        "wind_direction_10m"
    )

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": hourly_variables,
        "forecast_hours": forecast_hours,
        "timezone": "auto",
        "wind_speed_unit": "ms",
        "timeformat": "iso8601"
    }

    altitude = config.get("altitude_m")

    if altitude is not None and str(altitude).strip():
        params["elevation"] = float(altitude)

    url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urlencode(params)
    )

    request = Request(
        url,
        headers={
            "User-Agent": "perdTerm-Grok/1.0"
        }
    )

    try:
        with urlopen(request, timeout=25) as response:
            payload = json.loads(
                response.read().decode("utf-8")
            )

    except Exception as exc:
        raise RuntimeError(
            "No se pudo obtener el perfil meteorológico "
            "de Open-Meteo: %s" % exc
        )

    if "error" in payload and payload["error"]:
        raise RuntimeError(
            payload.get(
                "reason",
                "Open-Meteo ha devuelto un error."
            )
        )

    hourly = payload.get("hourly", {})

    times = hourly.get("time", [])

    if len(times) < forecast_hours:
        raise RuntimeError(
            "Open-Meteo ha devuelto menos horas de las solicitadas."
        )

    def get_series(key):
        values = hourly.get(key)

        if values is None:
            return [None] * len(times)

        return values

    series = {
        "temperature": get_series("temperature_2m"),
        "rh": get_series("relative_humidity_2m"),
        "ghi": get_series("shortwave_radiation"),
        "dni": get_series("direct_normal_irradiance"),
        "dhi": get_series("diffuse_radiation"),
        "wind": get_series("wind_speed_10m"),
        "direction": get_series("wind_direction_10m")
    }

    rows = []
    timestamps = []

    for i in range(forecast_hours):

        timestamp = str(times[i])

        try:
            dt = datetime.fromisoformat(
                timestamp
            )
        except ValueError:
            raise RuntimeError(
                "Fecha meteorológica no válida: %s"
                % timestamp
            )

        def numeric(key, default=None):
            value = series[key][i]

            if value is None:
                return default

            try:
                return float(value)
            except (TypeError, ValueError):
                return default

        temperature = numeric("temperature")
        rh = numeric("rh")

        if temperature is None or rh is None:
            raise RuntimeError(
                "Temperatura o humedad exterior no disponibles "
                "para %s." % timestamp
            )

        ghi = numeric("ghi", 0.0)
        wind = numeric("wind", 0.0)
        direction = numeric("direction", 0.0)

        dni = numeric("dni")
        dhi = numeric("dhi")

        # Estructura:
        # [hora local, T, HR, GHI, viento, dirección, DNI, DHI]
        rows.append([
            dt.hour,
            temperature,
            rh,
            max(0.0, ghi),
            max(0.0, wind),
            direction,
            None if dni is None else max(0.0, dni),
            None if dhi is None else max(0.0, dhi)
        ])

        timestamps.append(timestamp)

    return {
        "weather": rows,
        "weather_times": timestamps,
        "weather_timezone": payload.get("timezone"),
        "weather_utc_offset_seconds": payload.get(
            "utc_offset_seconds"
        ),
        "weather_source": "Open-Meteo",
        "weather_fetched_at": datetime.now().isoformat(
            timespec="seconds"
        )
    }

def last_sunday_of_month(year, month):
    """
    Obtiene la fecha del último domingo de un mes.
    """

    last_day = calendar.monthrange(year, month)[1]

    last_date = date(
        year,
        month,
        last_day
    )

    return (
        last_date
        - timedelta(days=(last_date.weekday() + 1) % 7)
    )

def solar_utc_offset(day, config):
    """
    Obtiene el desfase horario respecto a UTC.

    Por defecto utiliza el horario de España peninsular:
    UTC+1 en invierno y UTC+2 en verano.

    Puede sobrescribirse mediante solar_utc_offset_hours.
    """

    configured = config.get("solar_utc_offset_hours")

    if configured is not None:
        return float(configured)

    dst_start = last_sunday_of_month(
        day.year, 3
    )

    dst_end = last_sunday_of_month(
        day.year, 10
    )

    if dst_start <= day < dst_end:
        return 2.0

    return 1.0

def solar_position(hour, config, day_offset=0,
                   timestamp=None):
    """
    Calcula la posición solar.

    Prioridad:
        1. pvlib, algoritmo NREL SPA.
        2. Aproximación NOAA como alternativa sin dependencias.

    Devuelve:
        elevación solar (grados),
        azimut solar (grados desde el norte, sentido horario),
        coseno del ángulo cenital.
    """

    # --------------------------------------------------------------
    # 1. OBTENCIÓN DE LA FECHA Y HORA
    # --------------------------------------------------------------

    if timestamp:

        try:
            solar_dt = datetime.fromisoformat(
                str(timestamp)
            )

        except ValueError:
            raise ValueError(
                "Timestamp solar no válido: %s" % timestamp
            )

        if solar_dt.tzinfo is None:

            offset_seconds = config.get(
                "weather_utc_offset_seconds"
            )

            if offset_seconds is None:
                offset_hours = solar_utc_offset(
                    solar_dt.date(),
                    config
                )
                offset_seconds = offset_hours * 3600.0

            tz = timezone(
                timedelta(seconds=float(offset_seconds))
            )

            solar_dt = solar_dt.replace(
                tzinfo=tz
            )

    else:

        solar_date = str(
            config.get(
                "solar_date",
                date.today().isoformat()
            )
        )

        base_date = date.fromisoformat(
            solar_date[:10]
        )

        current_date = (
            base_date + timedelta(days=int(day_offset))
        )

        offset_hours = solar_utc_offset(
            current_date,
            config
        )

        tz = timezone(
            timedelta(hours=offset_hours)
        )

        solar_dt = (
            datetime.combine(
                current_date,
                time.min
            ).replace(tzinfo=tz)
            + timedelta(hours=float(hour))
        )

    # La radiación Open-Meteo es un promedio de la hora anterior.
    # Por tanto, se utiliza su instante central.
    reference = config.get(
        "solar_hour_reference",
        "interval_end"
    )

    if reference == "interval_end":

        solar_dt -= timedelta(
            minutes=30
        )

    elif reference not in ("instant", "interval_start"):

        raise ValueError(
            "solar_hour_reference debe ser "
            "interval_end, interval_start o instant."
        )

    elif reference == "interval_start":

        solar_dt += timedelta(
            minutes=30
        )

    latitude = float(
        config.get("latitude_deg", 42.5)
    )

    longitude = float(
        config.get("longitude_deg", -8.0)
    )

    altitude = config.get("altitude_m")

    # --------------------------------------------------------------
    # 2. PVLIB: NREL SPA
    # --------------------------------------------------------------

    try:
        import pandas as pd
        from pvlib.solarposition import get_solarposition

        times = pd.DatetimeIndex([
            solar_dt
        ])

        position = get_solarposition(
            times,
            latitude=latitude,
            longitude=longitude,
            altitude=(
                None if altitude is None
                else float(altitude)
            ),
            method="nrel_numpy"
        )

        elevation = float(
            position["elevation"].iloc[0]
        )

        azimuth = float(
            position["azimuth"].iloc[0]
        ) % 360.0

        cos_zenith = math.sin(
            math.radians(elevation)
        )

        return (
            elevation,
            azimuth,
            clamp(cos_zenith, -1.0, 1.0)
        )

    except Exception:
        # Si pvlib no está instalado o no puede calcular,
        # se utiliza la alternativa NOAA.
        pass

    # --------------------------------------------------------------
    # 3. ALTERNATIVA NOAA
    # --------------------------------------------------------------

    day_of_year = solar_dt.timetuple().tm_yday

    days_in_year = (
        366 if calendar.isleap(solar_dt.year)
        else 365
    )

    decimal_hour = (
        solar_dt.hour
        + solar_dt.minute / 60.0
        + solar_dt.second / 3600.0
    )

    gamma = (
        2.0 * math.pi / days_in_year
        * (
            day_of_year - 1
            + (decimal_hour - 12.0) / 24.0
        )
    )

    equation_time = 229.18 * (
        0.000075
        + 0.001868 * math.cos(gamma)
        - 0.032077 * math.sin(gamma)
        - 0.014615 * math.cos(2.0 * gamma)
        - 0.040849 * math.sin(2.0 * gamma)
    )

    declination = (
        0.006918
        - 0.399912 * math.cos(gamma)
        + 0.070257 * math.sin(gamma)
        - 0.006758 * math.cos(2.0 * gamma)
        + 0.000907 * math.sin(2.0 * gamma)
        - 0.002697 * math.cos(3.0 * gamma)
        + 0.00148 * math.sin(3.0 * gamma)
    )

    utc_offset_hours = (
        solar_dt.utcoffset().total_seconds() / 3600.0
    )

    time_offset = (
        equation_time
        + 4.0 * longitude
        - 60.0 * utc_offset_hours
    )

    true_solar_minutes = (
        decimal_hour * 60.0
        + time_offset
    )

    hour_angle = math.radians(
        true_solar_minutes / 4.0 - 180.0
    )

    lat_rad = math.radians(latitude)

    cos_zenith = (
        math.sin(lat_rad) * math.sin(declination)
        + math.cos(lat_rad)
        * math.cos(declination)
        * math.cos(hour_angle)
    )

    cos_zenith = clamp(
        cos_zenith,
        -1.0,
        1.0
    )

    elevation = math.degrees(
        math.asin(cos_zenith)
    )

    azimuth = (
        math.degrees(
            math.atan2(
                math.sin(hour_angle),
                (
                    math.cos(hour_angle)
                    * math.sin(lat_rad)
                    - math.tan(declination)
                    * math.cos(lat_rad)
                )
            )
        )
        + 180.0
    ) % 360.0

    return (
        elevation,
        azimuth,
        cos_zenith
    )

def solar_irradiance_on_vertical_facade(
        ghi, hour, orientation, config, day_offset=0,
        dni=None, dhi=None, timestamp=None):
    """
    Estima la irradiancia sobre una fachada vertical.

    Utiliza DNI y DHI directamente cuando están disponibles.
    Si no están disponibles, descompone GHI mediante Erbs.

    Entrada:
        ghi: irradiancia global horizontal, W/m².
        orientation: N, NE, E, SE, S, SO, O, NO o azimut numérico.

    El azimut se mide desde el norte, en sentido horario.

    Se utiliza una descomposición aproximada de Erbs para estimar
    radiación difusa y directa a partir de GHI.

    La componente difusa se distribuye mediante el modelo isotrópico
    de cielo. La reflexión del suelo utiliza solar_ground_reflectance.
    """

    ghi = max(0.0, float(ghi))

    if ghi <= 0.0:
        return 0.0

    elevation, sun_azimuth, cos_zenith = solar_position(
        hour,
        config,
        day_offset,
        timestamp
    )

    if elevation <= 0.0 or cos_zenith <= 0.0:
        return 0.0

    # --------------------------------------------------------------
    # ORIENTACIÓN
    # --------------------------------------------------------------
    # Orientaciones no especificadas: promedio de las ocho fachadas.
    if isinstance(orientation, str):

        orientation = orientation.strip().upper()

        if orientation in (
            "AVERAGE",
            "MEDIA",
            "DESCONOCIDA"
        ):

            orientations = (
                "N", "NE", "E", "SE",
                "S", "SO", "O", "NO"
            )

            return sum(
                solar_irradiance_on_vertical_facade(
                    ghi,
                    hour,
                    key,
                    config,
                    day_offset,
                    dni,
                    dhi,
                    timestamp
                )
                for key in orientations
            ) / len(orientations)

        if orientation not in SOLAR_ORIENTATIONS:
            raise ValueError(
                "Orientación solar no válida: %s"
                % orientation
            )

        facade_azimuth = SOLAR_ORIENTATIONS[orientation]

    else:

        facade_azimuth = float(orientation) % 360.0

    # --------------------------------------------------------------
    # 1. RADIACIÓN DIRECTA Y DIFUSA
    # --------------------------------------------------------------

    if dni is not None and dhi is not None:

        # Datos directos del pronóstico meteorológico.
        dni = max(0.0, float(dni))
        dhi = max(0.0, float(dhi))

    else:

        # Respaldo para perfiles meteorológicos antiguos.
        # Descomposición empírica de Erbs a partir de GHI.

        if timestamp:
            dt = datetime.fromisoformat(str(timestamp))
            day_number = dt.timetuple().tm_yday
        else:
            base_date = date.fromisoformat(
                str(config.get(
                    "solar_date",
                    date.today().isoformat()
                ))[:10]
            )

            day_number = (
                base_date + timedelta(days=int(day_offset))
            ).timetuple().tm_yday

        i0_normal = (
            1367.0
            * (
                1.0
                + 0.033
                * math.cos(
                    2.0 * math.pi * day_number / 365.0
                )
            )
        )

        i0_horizontal = (
            i0_normal * cos_zenith
        )

        # Índice de claridad atmosférica.
        kt = clamp(
            ghi / max(1.0, i0_horizontal),
            0.0,
            1.2
        )

        # Fracción difusa de Erbs.
        if kt <= 0.22:

            diffuse_fraction = (
                1.0 - 0.09 * kt
            )

        elif kt <= 0.80:

            diffuse_fraction = (
                0.9511
                - 0.1604 * kt
                + 4.388 * kt ** 2
                - 16.638 * kt ** 3
                + 12.336 * kt ** 4
            )

        else:

            diffuse_fraction = 0.165

        dhi = (
            ghi * clamp(diffuse_fraction, 0.0, 1.0)
        )

        # Cerca del horizonte la descomposición directa resulta inestable.
        dni = (
            max(0.0, ghi - dhi)
            / max(0.065, cos_zenith)
        )

        dni = min(
            dni,
            i0_normal
        )

    # --------------------------------------------------------------
    # 2. COMPONENTE DIRECTA SOBRE EL PLANO VERTICAL
    # --------------------------------------------------------------

    cos_elevation = math.sqrt(
        max(0.0, 1.0 - cos_zenith ** 2)
    )

    incidence_cos = (
        cos_elevation
        * math.cos(
            math.radians(
                sun_azimuth - facade_azimuth
            )
        )
    )

    direct_plane = (
        dni * max(0.0, incidence_cos)
    )

    # --------------------------------------------------------------
    # 3. COMPONENTE DIFUSA DEL CIELO
    # --------------------------------------------------------------

    # Modelo isotrópico de cielo para un plano vertical.
    diffuse_plane = (
        dhi * 0.5
    )

    # --------------------------------------------------------------
    # 4. COMPONENTE REFLEJADA POR EL TERRENO
    # --------------------------------------------------------------

    albedo = clamp(
        float(
            config.get(
                "solar_ground_reflectance",
                0.20
            )
        ),
        0.0,
        1.0
    )

    ground_reflected = (
        ghi * albedo * 0.5
    )

    return max(
        0.0,
        direct_plane
        + diffuse_plane
        + ground_reflected
    )

def room_solar_gain_w(room, weather, config,
                      hour=None, day_offset=0):
    """
    Calcula la ganancia solar transmitida al interior de una estancia.

    Cada grupo de ventanas define:
        orientation: orientación de la fachada.
        area_m2: superficie total del hueco.
        g_factor: factor solar del acristalamiento.
        shade_factor: reducción por sombreamiento.

    La superficie acristalada efectiva se obtiene multiplicando
    la superficie del hueco por solar_glazing_area_factor.

    La irradiancia global, directa y difusa procede del perfil
    meteorológico exterior.
    """

    if not config.get("solar_enabled", True):
        return 0.0

    if isinstance(weather, dict):

        ghi = max(
            0.0,
            float(weather.get("solar", 0.0))
        )

        dni = weather.get("dni")
        dhi = weather.get("dhi")

        timestamp = weather.get("timestamp")

        solar_hour = int(
            weather.get(
                "hour",
                0 if hour is None else hour
            )
        )

    else:

        # Compatibilidad con llamadas antiguas.
        ghi = max(0.0, float(weather))
        dni = None
        dhi = None
        timestamp = None
        solar_hour = 0 if hour is None else int(hour)

    groups = room.get("window_groups")

    if not isinstance(groups, list) or not groups:

        # Compatibilidad con estancias configuradas anteriormente.
        groups = [
            {
                "orientation": "AVERAGE",
                "area_m2": room.get("window_area", 0.0),
                "g_factor": config.get("solar_factor", 0.55),
                "shade_factor": config.get(
                    "solar_shading_factor",
                    1.0
                )
            }
        ]

    glazing_factor = clamp(
        float(
            config.get(
                "solar_glazing_area_factor",
                0.90
            )
        ),
        0.0,
        1.0
    )

    total_solar_w = 0.0

    for group in groups:

        area = max(
            0.0,
            float(group.get("area_m2", 0.0))
        )

        g_factor = clamp(
            float(
                group.get(
                    "g_factor",
                    config.get("solar_factor", 0.55)
                )
            ),
            0.0,
            1.0
        )

        shade_factor = clamp(
            float(
                group.get(
                    "shade_factor",
                    config.get(
                        "solar_shading_factor",
                        1.0
                    )
                )
            ),
            0.0,
            1.0
        )

        orientation = group.get(
            "orientation",
            "AVERAGE"
        )

        facade_irradiance = (
            solar_irradiance_on_vertical_facade(
                ghi,
                solar_hour,
                orientation,
                config,
                day_offset,
                dni,
                dhi,
                timestamp
            )
        )

        effective_glazing_area = (
            area * glazing_factor
        )

        total_solar_w += (
            effective_glazing_area
            * g_factor
            * shade_factor
            * facade_irradiance
        )

    return max(0.0, total_solar_w)

# ---------------------------------------------------------------------------
# PSICROMETRIA AUXILIAR
# ---------------------------------------------------------------------------

def saturation_humidity_ratio(psych, temperature, pressure):
    """Humedad específica de saturación, kg/kg aire seco."""
    return psych.humidity_ratio(temperature, 100.0, pressure)

def dry_air_mass(volume, temperature, humidity_ratio, pressure):
    """
    Masa aproximada de aire seco de una estancia.

    Se obtiene a partir de la ecuación de gas ideal para el aire seco.
    La aproximación es suficiente para el balance de humedad del modelo.
    """
    t_k = temperature + 273.15

    pv = pressure * humidity_ratio / (0.621945 + humidity_ratio)
    p_dry = max(100.0, pressure - pv)

    r_dry = 287.055

    return max(0.01, p_dry * volume / (r_dry * t_k))

def air_density(temperature, humidity_ratio, pressure):
    """Densidad aproximada del aire húmedo, kg/m³."""
    t_k = temperature + 273.15

    pv = pressure * humidity_ratio / (0.621945 + humidity_ratio)
    p_dry = max(100.0, pressure - pv)

    r_dry = 287.055
    r_vapour = 461.495

    return (
        p_dry / (r_dry * t_k) +
        pv / (r_vapour * t_k)
    )

def wet_bulb_temperature_c(psych, temperature,
                          humidity_ratio, pressure):
    """
    Calcula la temperatura de bulbo húmedo termodinámica.

    Utiliza CoolProp cuando está disponible.
    En su ausencia, resuelve el balance de entalpía de saturación
    mediante bisección.

    No constituye un cálculo PMV ni un índice normalizado de confort.
    """

    t = float(temperature)
    w = max(0.0, float(humidity_ratio))

    w_sat = psych.humidity_ratio(
        t,
        100.0,
        pressure
    )

    if w >= w_sat:
        return t

    # CoolProp: B representa la temperatura de bulbo húmedo.
    if getattr(psych, "coolprop", False):

        try:
            return float(
                psych._ha(
                    "B",
                    "T", t + 273.15,
                    "P", pressure,
                    "W", w
                )
            ) - 273.15

        except Exception:
            pass

    # --------------------------------------------------------------
    # Alternativa psicrométrica por balance de entalpía.
    # Unidades de entalpía: kJ/kg de aire seco.
    # --------------------------------------------------------------

    h_air = (
        1.006 * t
        + w * (2501.0 + 1.86 * t)
    )

    def residual(t_wb):

        w_sat_wb = psych.humidity_ratio(
            t_wb,
            100.0,
            pressure
        )

        h_sat = (
            1.006 * t_wb
            + w_sat_wb
            * (2501.0 + 1.86 * t_wb)
        )

        h_liquid = (
            4.186 * t_wb
        )

        return (
            h_sat
            - h_air
            - (w_sat_wb - w) * h_liquid
        )

    low = -80.0
    high = t

    for _ in range(70):

        middle = (
            low + high
        ) / 2.0

        if residual(middle) > 0.0:
            high = middle
        else:
            low = middle

    return (
        low + high
    ) / 2.0

def latent_heat_vaporization_j_kg(temperature_c):
    """Calor latente de vaporización del agua en función de T (J/kg)."""
    return max(2200000.0, (2501.0 - 2.326 * float(temperature_c)) * 1000.0)


def atmospheric_pressure_from_altitude(altitude_m):
    """Presión atmosférica estándar (Pa) según altitud sobre el nivel del mar (m)."""
    h = clamp(float(altitude_m), -500.0, 9000.0)
    return 101325.0 * ((1.0 - 2.25577e-5 * h) ** 5.25588)


def resolve_pressure_pa(config):
    """Devuelve pressure_pa, calculándola desde altitude_m si no se fijó manualmente."""
    alt = config.get("altitude_m")
    p_cfg = float(config.get("pressure_pa", 101325.0))
    if alt is not None and abs(p_cfg - 101325.0) < 1.0:
        return atmospheric_pressure_from_altitude(alt)
    return p_cfg

# ---------------------------------------------------------------------------
# CONEXIONES ENTRE ESTANCIAS
# ---------------------------------------------------------------------------


def door_buoyancy_exchange(room_a, room_b, state_a, state_b,
                           connection, pressure):
    """
    Caudal bidireccional a través de una abertura interior (m³/h):
    - Convección natural por diferencia de densidad (flotabilidad).
    - Mezcla mínima turbulenta cuando la puerta está abierta aunque Δρ ≈ 0.

    MODELO OBSOLETO?: Fórmula simplificada para una abertura vertical:

        Q = Cd * A / 3 * sqrt(g * H * abs(rho_a-rho_b)/rho_mean)

    Q se expresa en m³/s por sentido.

    No representa un caudal neto: modela aire que sale por una zona
    de la abertura y entra por otra debido a la diferencia de densidad.
    """
    conn_type = connection.get("type", "open")
    if conn_type in ("closed", "closed_gap"):
        if conn_type == "closed":
            return 0.0
        open_fraction = 0.015
    elif conn_type == "ajar":
        open_fraction = 0.15
    else:
        open_fraction = 1.0

    defaults = DOOR_DEFAULTS.get(conn_type, DOOR_DEFAULTS["open"])
    width = max(0.0, float(connection.get("width_m", defaults["width_m"])))
    height = max(0.0, float(connection.get("height_m", defaults["height_m"])))
    cd = clamp(
        float(connection.get("discharge_coefficient", defaults["discharge_coefficient"])),
        0.05, 1.0
    )
    area = width * height * open_fraction

    if area <= 0.0:
        return 0.0

    rho_a = air_density(state_a["temperature"], state_a["w"], pressure)
    rho_b = air_density(state_b["temperature"], state_b["w"], pressure)
    rho_mean = max(0.2, 0.5 * (rho_a + rho_b))
    delta_rho = abs(rho_a - rho_b)

    q_buoyancy = (
        (cd * area / 3.0)
        * math.sqrt(GRAVITY * height * delta_rho / rho_mean)
        * 3600.0
    )

    # Mezcla turbulenta mínima con puerta abierta aunque Δρ = 0 (≈ 60 m³/h para hueco estándar de 1.6 m²)
    q_min_mixing = 38.0 * area

    return q_buoyancy + q_min_mixing

def connection_ventilation_exchange(connection, q_window):
    """
    Intercambio adicional inducido por la ventilación de una estancia.

    El factor representa la fracción del caudal de ventilación que
    contribuye a la mezcla entre las estancias comunicadas.

    No se interpreta como un flujo neto a través de la puerta.
    """
    factor = clamp(
        float(connection.get("ventilation_transfer_factor", 0.0)),
        0.0, 1.0
    )

    return max(0.0, q_window * factor)

# 1. CONEXIONES: Integrar el intercambio inducido por ventilación exterior
def connection_exchange_m3_h(connection, state_a, state_b,
                             room_a, room_b, pressure):
    """
    Calcula el intercambio bidireccional total entre dos estancias (m³/h):
    - Convección por flotabilidad (diferencia de densidad) o caudal fijo.
    - Mezcla adicional inducida por apertura de ventanas en cualquiera de las dos estancias.
    """
    if connection.get("type", "open") == "custom":
        custom = connection.get("airflow_m3_h", connection.get("flow_m3_h"))
        q_base = max(0.0, float(custom)) if custom is not None else 0.0
    else:
        q_base = door_buoyancy_exchange(
            room_a, room_b, state_a, state_b, connection, pressure
        )

    # Caudal de ventana activo en ambas estancias conectadas
    q_win_a = max(0.0, float(state_a.get("_window_airflow", 0.0)))
    q_win_b = max(0.0, float(state_b.get("_window_airflow", 0.0)))
    
    # Se usa el máximo flujo de ventana que empuja aire a través de la conexión
    q_induced = connection_ventilation_exchange(
        connection, max(q_win_a, q_win_b)
    )

    return q_base + q_induced

# ---------------------------------------------------------------------------
# VENTILACION EXTERIOR
# ---------------------------------------------------------------------------

def window_airflow(room, weather, t_indoor=None):
    """
    Caudal de ventilación natural por ventanas (m³/h) usando las claves nativas
    de la estancia (windows_open, window_area / grupos windows,
    window_discharge_coefficient) y el modelo de hueco único de Phaff y De Gids.

    Si existe un caudal personalizado, tiene prioridad.

    En caso contrario:
        Q = Cd * A * v * wind_factor

    Es una aproximación simplificada. No resuelve presiones de fachada,
    ventilación cruzada ni diferencias de presión por altura.

    - Modo 'single_sided' (defecto): fórmula empírica de Phaff y De Gids
      combinando viento y tiro térmico en cuadratura.
    - Modo 'cross': ventilación cruzada si hay huecos en fachadas opuestas.
    """
    if not room.get("windows_open", False):
        return 0.0

    custom_flow = room.get("window_airflow_m3_h")
    if custom_flow is not None:
        return max(0.0, float(custom_flow))

    total_win_area = room_window_area_total(room)
    open_ratio = clamp(float(room.get("window_open_ratio", 0.5)), 0.0, 1.0)
    area = total_win_area * open_ratio
    if area <= 0.0:
        return 0.0

    wind_speed = max(0.0, float(weather.get("wind_speed", 0.0)))
    tout = float(weather.get("temperature", 15.0))
    tin = float(t_indoor) if t_indoor is not None else tout
    delta_t = abs(tin - tout)

    open_height = max(0.2, float(room.get("window_open_height", 1.2)))
    vent_mode = room.get("window_ventilation_mode", "single_sided")

    if vent_mode == "cross":
        cd = clamp(float(room.get("window_discharge_coefficient", 0.60)), 0.05, 1.0)
        q_m3_s = cd * area * wind_speed * 0.5
    else:
        # Phaff & De Gids: viento y tiro térmico en cuadratura
        c1, c2, c3 = 0.001, 0.0035, 0.01
        v_eff = math.sqrt(c1 * (wind_speed ** 2) + c2 * open_height * delta_t + c3)
        q_m3_s = 0.5 * area * v_eff

    return max(0.0, q_m3_s * 3600.0)


def compute_surface_condensation(room, state, config, weather, psych, pressure, dt_s):
    """
    Evalúa T_si = T_in - U * R_si * (T_in - T_ext_superficie) para cada cerramiento
    de la estancia (vidrios, muros, cubierta, suelo) con R_si = 0.13 m²K/W.
    Extrae vapor por difusión (relación de Lewis, beta = 0.003 kg/m²s) en todas
    las superficies bajo punto de rocío y devuelve:
      - condensed_kg: masa total condensada en el subpaso (kg)
      - glass_condensed_kg: masa condensada específicamente en vidrios (kg)
      - latent_heat_w: potencia térmica latente liberada al interior (W)
      - min_surface_temp: temperatura superficial interior más fría (°C)
    """
    t_air = float(state["temperature"])
    w = max(0.0, float(state["w"]))
    tout = float(weather["temperature"])

    _, _, t_wall_ext, t_roof_ext, t_floor_ext = envelope_conductance_and_equivalent_temp(
        room, config, weather
    )

    r_si = 0.13
    beta_lewis = 0.0030  # kg / (m² · s)

    surfaces = [
        ("glass", room_window_area_total(room), max(0.0, float(room.get("window_u", 0.0))), tout),
        ("wall", max(0.0, float(room.get("wall_area", 0.0))), max(0.0, float(room.get("wall_u", 0.0))), t_wall_ext),
        ("roof", max(0.0, float(room.get("roof_area", 0.0))), max(0.0, float(room.get("roof_u", 0.0))), t_roof_ext),
        ("floor", max(0.0, float(room.get("floor_area", 0.0))), max(0.0, float(room.get("floor_u", 0.0))), t_floor_ext)
    ]

    min_t_si = t_air
    total_cond_rate_kg_s = 0.0
    glass_cond_rate_kg_s = 0.0

    for surf_type, area, u_val, t_ext_s in surfaces:
        if area <= 0.0 or u_val <= 0.0:
            continue

        # Resistencia total mínima >= R_si para evitar T_si < T_ext en U muy altos
        u_eff = min(u_val, 1.0 / r_si)
        t_si = t_air - u_eff * r_si * (t_air - t_ext_s)

        if t_si < min_t_si:
            min_t_si = t_si

        if surf_type == "glass":
            state["glass_temperature"] = t_si

        w_sat_si = saturation_humidity_ratio(psych, t_si, pressure)
        if w > w_sat_si:
            rate = beta_lewis * area * (w - w_sat_si)
            total_cond_rate_kg_s += rate
            if surf_type == "glass":
                glass_cond_rate_kg_s += rate

    state["min_surface_temperature"] = min_t_si

    if total_cond_rate_kg_s <= 0.0:
        return 0.0, 0.0, 0.0, min_t_si

    buffer_factor = max(
        1.0,
        float(
            resolve_room_param(
                room, config, "hygroscopic_buffer_factor",
                config.get("hygroscopic_buffer_factor", 2.5)
            )
        )
    )
    effective_mass = max(0.01, float(state["dry_air_kg"]) * buffer_factor)

    # Limitar extracción para no caer por debajo de la saturación de la superficie más fría
    w_sat_min = saturation_humidity_ratio(psych, min_t_si, pressure)
    max_extractable = max(0.0, (w - w_sat_min) * effective_mass)

    condensed_kg = min(max_extractable, total_cond_rate_kg_s * dt_s)
    ratio_glass = glass_cond_rate_kg_s / total_cond_rate_kg_s
    glass_condensed_kg = condensed_kg * ratio_glass

    h_fg_local = latent_heat_vaporization_j_kg(t_air)
    latent_heat_w = (condensed_kg * h_fg_local) / max(1e-6, dt_s)

    return condensed_kg, glass_condensed_kg, latent_heat_w, min_t_si

def exact_2node_thermal_step(t_air0, t_mass0, tout, ua_env_vent, ua_int,
                             c_air, c_mass, q_air, q_mass, dt_s):
    """
    Solución analítica exacta del sistema acoplado de 2 nodos (Aire + Masa):
        C_air  * dT_air/dt  = UA_ev * (Tout - T_air) + UA_int * (T_mass - T_air) + Q_air
        C_mass * dT_mass/dt = UA_int * (T_air - T_mass) + Q_mass
    Resuelto mediante descomposición espectral (autovalores y autovectores 2x2).
    """
    if dt_s <= 0.0:
        return t_air0, t_mass0

    # Matriz del sistema dX/dt = A*X + B
    a11 = -(ua_env_vent + ua_int) / c_air
    a12 = ua_int / c_air
    a21 = ua_int / c_mass
    a22 = -ua_int / c_mass

    b1 = (ua_env_vent * tout + q_air) / c_air
    b2 = q_mass / c_mass

    # Estado estacionario de equilibrio (A * X_eq + B = 0)
    det = a11 * a22 - a12 * a21
    if abs(det) < 1e-18:
        return t_air0, t_mass0

    t_air_eq = (-b1 * a22 + b2 * a12) / det
    t_mass_eq = (-a11 * b2 + a21 * b1) / det

    # Desviación inicial respecto al equilibrio
    dx1 = t_air0 - t_air_eq
    dx2 = t_mass0 - t_mass_eq

    # Autovalores de la matriz 2x2 simetrizable
    trace = a11 + a22
    disc = math.sqrt(max(0.0, (a11 - a22) ** 2 + 4.0 * a12 * a21))
    lam1 = 0.5 * (trace + disc)
    lam2 = 0.5 * (trace - disc)

    e1 = math.exp(lam1 * dt_s)
    e2 = math.exp(lam2 * dt_s)

    if abs(lam1 - lam2) < 1e-12:
        t_air_new = t_air_eq + dx1 * e1
        t_mass_new = t_mass_eq + dx2 * e1
    else:
        # Proyección modal exacta
        c1_x1 = ((a11 - lam2) * dx1 + a12 * dx2) / (lam1 - lam2)
        c2_x1 = dx1 - c1_x1
        t_air_new = t_air_eq + c1_x1 * e1 + c2_x1 * e2

        c1_x2 = (a21 * dx1 + (a22 - lam2) * dx2) / (lam1 - lam2)
        c2_x2 = dx2 - c1_x2
        t_mass_new = t_mass_eq + c1_x2 * e1 + c2_x2 * e2

    return t_air_new, t_mass_new

def ventilation_control_ach(w_inside, w_outside, w_target,
                            ach_base, ach_max, enabled):
    """
    Calcula ACH adicional de ventilación controlada.

    Solo ventila cuando el aire exterior tiene menor humedad específica
    y el aire interior supera la consigna.

    El control se limita al ACH máximo configurado.
    """
    if not enabled:
        return 0.0

    if w_inside <= w_target or w_outside >= w_inside:
        return 0.0

    if ach_max <= ach_base:
        return 0.0

    return max(0.0, ach_max - ach_base)

# ---------------------------------------------------------------------------
# CLIMA Y ENVOLVENTE
# ---------------------------------------------------------------------------

def align_weather_midpoint(weather_rows):
    """
    En Open-Meteo, GHI/DNI/DHI son promedios de la hora que termina en el sello
    (interval_end), mientras que T, HR y viento son valores instantáneos en ese sello.
    Interpola T, HR y viento al centro del intervalo [h-1, h] para alinearlos
    con la radiación solar.
    """
    if not weather_rows or len(weather_rows) < 2:
        return weather_rows

    aligned = []
    for i, row in enumerate(weather_rows):
        curr = list(row)
        if i == 0:
            aligned.append(curr)
            continue

        prev = weather_rows[i - 1]
        # Índice 1: T (°C), Índice 2: HR (%), Índice 4: viento (m/s)
        curr[1] = 0.5 * (float(prev[1]) + float(curr[1]))
        curr[2] = 0.5 * (float(prev[2]) + float(curr[2]))
        if len(curr) > 4 and len(prev) > 4:
            curr[4] = 0.5 * (float(prev[4]) + float(curr[4]))
        aligned.append(curr)

    return aligned


def effective_base_ach(room, t_indoor, tout, wind_speed):
    """
    Infiltración base variable con el tiro térmico (|ΔT|) y la velocidad del viento,
    anclada al ACH nominal en condiciones de referencia (ΔT = 10 K, v = 2.5 m/s).
    """
    ach_nom = max(0.0, float(room.get("air_changes_h", 0.0)))
    if ach_nom <= 0.0:
        return 0.0

    delta_t = abs(float(t_indoor) - float(tout))
    v = max(0.0, float(wind_speed))

    # Modelo de cuadratura Sherman-Grimsrud normalizado
    ref_term = math.sqrt(0.015 * 10.0 + 0.025 * (2.5 ** 2))
    curr_term = math.sqrt(0.015 * delta_t + 0.025 * (v ** 2))
    factor = clamp(curr_term / max(1e-6, ref_term), 0.35, 2.5)

    return ach_nom * factor


def envelope_conductance_and_equivalent_temp(room, config, weather):
    """
    Calcula UA de la envolvente (W/K) y la temperatura exterior efectiva
    ponderada por conductancia, incorporando:
    - Temperatura sol-aire en cubiertas y muros exteriores.
    - Temperatura estable del terreno en soleras (floor_against_ground = True).
    - Temperatura del aire exterior en vidrios y forjados ventilados.
    """
    tout = float(weather["temperature"])
    solar_ghi = max(0.0, float(weather.get("solar", 0.0)))

    # Temperatura sol-aire: T_sa = T_out + (alpha * GHI) / h_e - ΔT_cielo
    # h_e ≈ 25 W/m²K; absorción solar media alpha ≈ 0.55; enfriamiento nocturno ~ 2 K
    alpha_ext = clamp(float(config.get("exterior_absorptance", 0.55)), 0.1, 0.95)
    h_ext = 25.0
    sky_loss_k = 2.0 if solar_ghi < 5.0 else 0.5
    t_sol_air_roof = tout + (alpha_ext * solar_ghi) / h_ext - sky_loss_k
    t_sol_air_wall = tout + (alpha_ext * 0.45 * solar_ghi) / h_ext

    # Temperatura del terreno (amortiguada respecto al aire exterior)
    t_ground = float(
        config.get("ground_temperature", 0.65 * 14.0 + 0.35 * tout)
    )
    floor_on_ground = bool(room.get("floor_against_ground", True))
    t_floor_ext = t_ground if floor_on_ground else tout

    ua_wall = max(0.0, float(room.get("wall_area", 0.0))) * max(0.0, float(room.get("wall_u", 0.0)))
    ua_roof = max(0.0, float(room.get("roof_area", 0.0))) * max(0.0, float(room.get("roof_u", 0.0)))
    ua_floor = max(0.0, float(room.get("floor_area", 0.0))) * max(0.0, float(room.get("floor_u", 0.0)))
    ua_win = room_window_area_total(room) * max(0.0, float(room.get("window_u", 0.0)))

    ua_env = ua_wall + ua_roof + ua_floor + ua_win
    if ua_env <= 1e-9:
        return 0.0, tout, t_sol_air_wall, t_sol_air_roof, t_floor_ext

    t_env_eq = (
        ua_wall * t_sol_air_wall
        + ua_roof * t_sol_air_roof
        + ua_floor * t_floor_ext
        + ua_win * tout
    ) / ua_env

    return ua_env, t_env_eq, t_sol_air_wall, t_sol_air_roof, t_floor_ext

# ---------------------------------------------------------------------------
# EQUIPOS
# ---------------------------------------------------------------------------
def resolve_room_param(room, config, key, default=None):
    """Valor propio de la estancia o, si no existe, el global."""
    value = room.get(key)
    if value is not None and value != "":
        return value
    return config.get(key, default)

def dehumidifier_capacity_kg_h(dehumidifier_l_day, temperature_c, rh_pct):
    """
    Capacidad real de extracción (kg/h) ajustada por temperatura y HR,
    con corte por desescarche/congelación por debajo de 5 °C.
    """
    nominal = max(0.0, float(dehumidifier_l_day))
    t = float(temperature_c)
    rh = float(rh_pct)

    if nominal <= 0.0 or t < 5.0 or rh <= 35.0:
        return 0.0

    # Anclado a condiciones estándar de catálogo (~27-30 °C, 80 % HR)
    f_t = clamp((t - 2.0) / 25.0, 0.15, 1.15)
    f_rh = clamp((rh - 35.0) / 45.0, 0.0, 1.15)
    return (nominal / 24.0) * f_t * f_rh

def heater_efficiency(heating_type, cop=3.0):
    if heating_type == "heat_pump":
        return max(1.0, float(cop))
    if heating_type == "electric":
        return 1.0
    return 0.90


def heater_energy_kwh(thermal_kwh, heating_type, cop=3.0):
    if heating_type == "heat_pump":
        return thermal_kwh / max(1.0, float(cop))
    if heating_type == "electric":
        return thermal_kwh
    return thermal_kwh / max(0.1, heater_efficiency(heating_type, cop))


def heater_butane_kg(thermal_kwh, heating_type):
    if heating_type != "butane":
        return 0.0
    fuel_kwh = heater_energy_kwh(thermal_kwh, heating_type)
    return fuel_kwh / 12.8

# ---------------------------------------------------------------------------
# ESTADO DE LAS ESTANCIAS
# ---------------------------------------------------------------------------

# 2. ESTADO INICIAL: Sincronizar capacidad térmica con propiedades reales del aire húmedo

def room_air_capacity(temperature, humidity_ratio, volume, pressure):
    """Capacidad térmica exclusivamente del aire húmedo de la estancia (J/K)."""
    dry_mass = dry_air_mass(volume, temperature, humidity_ratio, pressure)
    cp_moist = CP_AIR + 1860.0 * max(0.0, float(humidity_ratio))
    return max(100.0, dry_mass * cp_moist)


def room_mass_capacity(room, thermal_mass_override=None):
    """Capacidad térmica de la masa constructiva (muros/forjados) de la estancia (J/K)."""
    mass_area = (
        float(room.get("thermal_mass_j_m2k", 100000.0))
        if thermal_mass_override is None
        else float(thermal_mass_override)
    )
    return max(1000.0, max(0.0, mass_area) * float(room["floor_area"]))


def room_internal_coupling_ua(room, config):
    """
    Conductancia de acoplamiento convectivo-radiativo entre el aire interior
    y la masa térmica envolvente (W/K). Se estima el área interna efectiva
    como ~3.5 veces la superficie en planta (suelo + techo + tabiques).
    """
    h_int = max(
        0.5,
        float(
            resolve_room_param(
                room,
                config,
                "internal_coupling_w_m2k",
                config.get("internal_coupling_w_m2k", 8.0)
            )
        )
    )
    internal_area = 3.5 * float(room["floor_area"])
    return h_int * internal_area


def update_room_thermal_properties(room, state, pressure):
    """Actualiza masa de aire seco y capacidades térmicas separadas (aire y masa)."""
    t = float(state["temperature"])
    w = max(0.0, float(state["w"]))
    vol = float(state["volume"])

    dry_mass = dry_air_mass(vol, t, w, pressure)
    c_air = room_air_capacity(t, w, vol, pressure)
    c_mass = room_mass_capacity(room)

    state["dry_air_kg"] = dry_mass
    state["air_capacity"] = c_air
    state["mass_capacity"] = c_mass
    state["capacity"] = c_air + c_mass


def create_room_state(room, config, psych):
    """Inicializa el estado térmico (2 nodos: aire + masa) e higrométrico."""
    temperature = float(config["initial_temperature"])
    # pressure = float(config["pressure_pa"])
    pressure = resolve_pressure_pa(config)

    w = psych.humidity_ratio(temperature, config["initial_rh"], pressure)
    volume = room_geometry(room)

    state = {
        "temperature": temperature,          # Nodo 1: Temperatura del aire (°C)
        "mass_temperature": temperature,     # Nodo 2: Temperatura de la masa térmica (°C)
        "min_surface_temperature": temperature,
        "glass_temperature": temperature,
        "w": w,
        "volume": volume,
        "air_capacity": 1.0,
        "mass_capacity": 1.0,
        "capacity": 1.0,
        "ua_envelope": room_envelope_ua(room),
        "ua_internal": room_internal_coupling_ua(room, config),
        "dry_air_kg": 1.0,
        "condensate_kg": 0.0,
        "condensate_hour_kg": 0.0,
        "glass_condensate_kg": 0.0,
        "glass_condensate_hour_kg": 0.0,
        "dehumidified_kg": 0.0,
        "heater_kwh": 0.0,
        "heater_kwh_th": 0.0,
        "heater_butane_kg": 0.0,
        "dehumidifier_kwh": 0.0,
        "ventilation_m3": 0.0,
        "ventilation_minutes": 0.0,
        "dehumidifier_minutes": 0.0,
        "heater_minutes": 0.0,
        "condensation": False
    }
    update_room_thermal_properties(room, state, pressure)
    return state

def room_occupancy(room, config, hour):
    """Número de personas presentes en la estancia.

    Si la hora de inicio es mayor que la de fin, el horario cruza
    la medianoche (por ejemplo, de 22 h a 7 h).
    """
    start = int(config.get("occupancy_start", 8))
    end = int(config.get("occupancy_end", 23))
    hour = int(hour) % 24

    if start == end:
        present = False
    elif start < end:
        present = start <= hour < end
    else:
        present = hour >= start or hour < end

    if not present:
        return 0

    return max(0, int(room.get("people", 0)))

# ---------------------------------------------------------------------------
# BALANCES DE MASA Y ENERGIA
# ---------------------------------------------------------------------------

def exchange_air_between_rooms(room_map, states, connections, pressure, dt_s):
    """
    Calcula los intercambios bidireccionales de aire entre estancias.

    Cada estancia es un volumen de control homogéneo.
      - Cada estancia tiene una temperatura y humedad homogéneas.
      - El intercambio es bidireccional: igual masa de aire seco
        entra y sale de cada estancia conectada.
      - La transferencia de humedad se calcula mediante la diferencia
        de humedad específica.
      - La transferencia energética se calcula mediante la diferencia
        de entalpía del aire húmedo.

    Se conservan:
      - El balance de masa de aire seco.
      - El balance de humedad específica.
      - El transporte de energía sensible.

    Todas las transferencias se calculan utilizando los estados
    iniciales del subpaso y se acumulan antes de actualizar las
    estancias. De este modo, el resultado no depende del orden
    en que estén definidas las conexiones.

    Se limita el intercambio acumulado de cada estancia al 45 %
    de su masa de aire seco durante un subpaso, para evitar
    inestabilidades numéricas.

    La energía intercambiada se incorpora a la capacidad térmica
    efectiva de cada estancia, que representa conjuntamente
    el aire y la masa térmica equivalente del recinto.

    Resuelve analíticamente (solución exponencial exacta de dos zonas)
    el intercambio de masa de vapor, calor sensible por aire y conducción
    a través de tabiques interiores, sin necesidad de topes artificiales.
    """

    dt_s = max(0.0, float(dt_s))
    if dt_s <= 0.0 or not states or not connections:
        return

    for conn in connections:
        a_name = conn.get("room_a")
        b_name = conn.get("room_b")
        if a_name not in states or b_name not in states or a_name == b_name:
            continue

        st_a = states[a_name]
        st_b = states[b_name]
        r_a = room_map[a_name]
        r_b = room_map[b_name]

        q_m3_h = connection_exchange_m3_h(
            conn, st_a, st_b, r_a, r_b, pressure
        )

        # 1. Intercambio convectivo de aire (solución analítica exacta 2 zonas)
        if q_m3_h > 0.0:
            q_m3_s = q_m3_h / 3600.0
            rho_dry_a = st_a["dry_air_kg"] / max(0.1, float(st_a["volume"]))
            rho_dry_b = st_b["dry_air_kg"] / max(0.1, float(st_b["volume"]))
            m_dot = q_m3_s * 0.5 * (rho_dry_a + rho_dry_b)  # kg aire seco / s

            m_a = max(0.01, float(st_a["dry_air_kg"]))
            m_b = max(0.01, float(st_b["dry_air_kg"]))

            # Humedad específica (con amortiguamiento higroscópico de cada estancia)
            buf_a = max(1.0, float(r_a.get("hygroscopic_buffer_factor") or 1.0))
            buf_b = max(1.0, float(r_b.get("hygroscopic_buffer_factor") or 1.0))
            meff_a = m_a * buf_a
            meff_b = m_b * buf_b

            k_wa = m_dot / meff_a
            k_wb = m_dot / meff_b
            w_eq = (meff_a * st_a["w"] + meff_b * st_b["w"]) / (meff_a + meff_b)
            decay_w = math.exp(-(k_wa + k_wb) * dt_s)

            st_a["w"] = max(0.0, w_eq + (st_a["w"] - w_eq) * decay_w)
            st_b["w"] = max(0.0, w_eq + (st_b["w"] - w_eq) * decay_w)

            # Temperatura del nodo de aire (solución exacta 2 zonas)
            w_mean = 0.5 * (st_a["w"] + st_b["w"])
            cp_moist = CP_AIR + 1860.0 * w_mean
            c_dot = m_dot * cp_moist

            ca = max(100.0, float(st_a["air_capacity"]))
            cb = max(100.0, float(st_b["air_capacity"]))

            k_ta = c_dot / ca
            k_tb = c_dot / cb
            t_eq = (ca * st_a["temperature"] + cb * st_b["temperature"]) / (ca + cb)
            decay_t = math.exp(-(k_ta + k_tb) * dt_s)

            st_a["temperature"] = t_eq + (st_a["temperature"] - t_eq) * decay_t
            st_b["temperature"] = t_eq + (st_b["temperature"] - t_eq) * decay_t

        # 2. Conducción térmica a través del tabique interior compartido (opcional)
        ua_part = max(0.0, float(conn.get("partition_ua_w_k", 0.0)))
        if ua_part > 0.0:
            ca = max(100.0, float(st_a["air_capacity"]))
            cb = max(100.0, float(st_b["air_capacity"]))
            k_pa = ua_part / ca
            k_pb = ua_part / cb
            t_eq_p = (ca * st_a["temperature"] + cb * st_b["temperature"]) / (ca + cb)
            decay_p = math.exp(-(k_pa + k_pb) * dt_s)

            st_a["temperature"] = t_eq_p + (st_a["temperature"] - t_eq_p) * decay_p
            st_b["temperature"] = t_eq_p + (st_b["temperature"] - t_eq_p) * decay_p

        update_room_thermal_properties(r_a, st_a, pressure)
        update_room_thermal_properties(r_b, st_b, pressure)

def apply_condensation(state, psych, pressure):
    """Condensación del exceso sobre saturación. Devuelve la masa condensada."""
    w_sat = saturation_humidity_ratio(psych, state["temperature"], pressure)
    if state["w"] <= w_sat:
        state["condensation"] = False
        return 0.0
    excess = state["w"] - w_sat
    condensate = excess * state["dry_air_kg"]
    state["w"] = w_sat
    state["condensate_kg"] += condensate
    state["condensate_hour_kg"] += condensate
    state["condensation"] = True
    return condensate

def update_dry_air_mass(state, pressure):
    """Actualiza la masa de aire seco tras el cambio de temperatura."""
    state["dry_air_kg"] = dry_air_mass(
        state["volume"],
        state["temperature"],
        state["w"],
        pressure
    )

def apply_window_condensation(room, state, tout, psych, pressure,
                              buffer_factor, dt_s):
    """
    Calcula la temperatura superficial real del acristalamiento a partir de su U
    y extrae humedad del aire cuando T_vidrio < T_rocío, transfiriendo el calor
    latente de condensación al vidrio/ambiente.
    """
    window_area = room_window_area_total(room)
    window_u = max(0.0, float(room.get("window_u", 0.0)))

    if window_area <= 0.0 or window_u <= 0.0:
        return 0.0

    t_air = float(state["temperature"])
    w = max(0.0, float(state["w"]))
    dew = psych.dew_point(t_air, w, pressure)

    # Resistencia superficial interior estándar (UNE-EN ISO 6946): R_si = 0.13 m²K/W
    r_si = 0.13
    t_glass = t_air - window_u * r_si * (t_air - tout)
    state["glass_temperature"] = t_glass

    if t_glass >= dew or t_air <= tout:
        return 0.0

    # Humedad de saturación en la capa límite fría del vidrio
    w_sat_glass = saturation_humidity_ratio(psych, t_glass, pressure)
    if w <= w_sat_glass:
        return 0.0

    # Coeficiente de transferencia de masa por analogía de Lewis (h_m ≈ h_c / cp)
    # h_c convectivo interior en vidrio ≈ 3.0 W/m²K -> h_m ≈ 0.003 kg/(m²·s)
    h_mass = 0.0030
    cond_rate_kg_s = h_mass * window_area * (w - w_sat_glass)

    effective_mass = max(0.01, float(state["dry_air_kg"]) * buffer_factor)
    max_extractable = max(0.0, (w - w_sat_glass) * effective_mass)

    condensed_kg = min(max_extractable, cond_rate_kg_s * dt_s)

    if condensed_kg > 0.0:
        state["w"] = max(0.0, w - condensed_kg / effective_mass)
        state["condensate_kg"] += condensed_kg
        state["condensate_hour_kg"] += condensed_kg
        state["glass_condensate_kg"] += condensed_kg
        state["glass_condensate_hour_kg"] += condensed_kg
        state["condensation"] = True

    return condensed_kg

def simulate_room_substep(room, state, config, weather, psych, hour, dt_s):
    pressure = resolve_pressure_pa(config)
    t_air = float(state["temperature"])
    t_mass = float(state.get("mass_temperature", t_air))
    w = max(0.0, float(state["w"]))
    w_initial = w

    tout = float(weather["temperature"])
    rhout = float(weather["rh"])
    wind_speed = max(0.0, float(weather.get("wind_speed", 0.0)))
    solar_ghi = max(0.0, float(weather["solar"]))
    wout = psych.humidity_ratio(tout, rhout, pressure)

    volume = float(state["volume"])
    dry_mass = max(0.01, float(state["dry_air_kg"]))
    buffer_factor = max(
        1.0,
        float(
            resolve_room_param(
                room, config, "hygroscopic_buffer_factor",
                config.get("hygroscopic_buffer_factor", 2.5)
            )
        )
    )
    effective_moisture_mass = dry_mass * buffer_factor

    dt_s = float(dt_s)
    if dt_s <= 0.0:
        raise ValueError("El intervalo de integración debe ser positivo.")
    dt_h = dt_s / 3600.0

    c_air = max(100.0, float(state["air_capacity"]))
    c_mass = max(1000.0, float(state["mass_capacity"]))
    ua_int = max(
        1.0,
        float(state.get("ua_internal", room_internal_coupling_ua(room, config)))
    )

    target_temperature = float(config["target_temperature"])
    target_rh = float(config["target_rh"])
    target_w = psych.humidity_ratio(t_air, target_rh, pressure)

    # 1. Equipos de la estancia
    heater_enabled = bool(
        resolve_room_param(room, config, "heater_enabled", False)
    )
    dehumidifier_enabled = bool(
        resolve_room_param(room, config, "dehumidifier_enabled", False)
    )
    heater_kw = max(
        0.0, float(resolve_room_param(room, config, "heater_kw", 0.0))
    )
    heating_type = resolve_room_param(room, config, "heating_type", "butane")
    dehumidifier_l_day = max(
        0.0, float(resolve_room_param(room, config, "dehumidifier_l_day", 0.0))
    )
    dehumidifier_power_kw = max(
        0.0, float(resolve_room_param(room, config, "dehumidifier_power_kw", 0.0))
    )
    dehumidifier_heat_factor = clamp(
        float(
            resolve_room_param(
                room, config, "dehumidifier_heat_factor",
                config.get("dehumidifier_heat_factor", 1.0)
            )
        ),
        0.0,
        1.0
    )
    cop_nominal = max(1.0, float(config.get("heat_pump_cop", 3.0)))
    if tout < 7.0:
        cop = max(1.3, cop_nominal * (1.0 - 0.025 * (7.0 - tout)))
    else:
        cop = cop_nominal
        
    internal_gain_w = max(
        0.0, float(resolve_room_param(room, config, "internal_gain_w", 0.0))
    )

    # 2. Ventilación (infiltración variable + ventana Phaff-De Gids)
    ach_base = effective_base_ach(room, t_air, tout, wind_speed)
    q_window = window_airflow(room, weather, t_indoor=t_air)
    state["_window_airflow"] = q_window

    ach_window_available = q_window / max(0.1, volume)
    ventilation_max_ach = max(
        0.0, float(config.get("ventilation_max_ach", 2.0))
    )
    ach_window_limit = min(
        ach_window_available, max(0.0, ventilation_max_ach - ach_base)
    )

    if bool(config.get("ventilation_control", True)):
        ach_window_used = ventilation_control_ach(
            w, wout, target_w, ach_base, ach_base + ach_window_limit, True
        )
    else:
        ach_window_used = ach_window_limit

    ach_total = ach_base + ach_window_used

    # 3. Condensación superficial multisuperficie (T_si = T_in - U * R_si * ΔT)
    surf_cond_kg, glass_cond_kg, surf_latent_w, min_t_si = (
        compute_surface_condensation(
            room, state, config, weather, psych, pressure, dt_s
        )
    )
    if surf_cond_kg > 0.0:
        state["condensate_kg"] += surf_cond_kg
        state["condensate_hour_kg"] += surf_cond_kg
        state["glass_condensate_kg"] += glass_cond_kg
        state["glass_condensate_hour_kg"] += glass_cond_kg
        state["condensation"] = True

    # 4. Ocupación y reparto solar
    people = room_occupancy(room, config, int(weather.get("hour", hour)))
    moisture_per_person = max(
        0.0, float(config.get("moisture_per_person_g_h", 0.0))
    )
    sensible_gain_per_person = max(
        0.0, float(config.get("sensible_gain_per_person_w", 0.0))
    )

    moisture_rate_kg_s = (people * moisture_per_person / 1000.0) / 3600.0
    sensible_w = people * sensible_gain_per_person + internal_gain_w
    solar_w = room_solar_gain_w(room, weather, config, hour, int(hour) // 24)

    solar_mass_frac = clamp(
        float(
            resolve_room_param(
                room, config, "solar_mass_fraction",
                config.get("solar_mass_fraction", 0.60)
            )
        ),
        0.0,
        1.0
    )
    q_solar_mass = solar_w * solar_mass_frac
    q_solar_air = solar_w * (1.0 - solar_mass_frac)

    # 5. Deshumidificación (descontando lo que ya condensó en superficies frías)
    extracted_kg = 0.0
    dehum_minutes = 0.0
    dehum_heat_w = 0.0

    if dehumidifier_enabled and dehumidifier_l_day > 0.0:
        w_after_surf = max(0.0, w_initial - surf_cond_kg / effective_moisture_mass)
        rh_curr = psych.relative_humidity(t_air, w_after_surf, pressure)
        cap_kg_h = dehumidifier_capacity_kg_h(dehumidifier_l_day, t_air, rh_curr)
        excess_kg = max(0.0, (w_after_surf - target_w) * effective_moisture_mass)

        if excess_kg > 0.0 and cap_kg_h > 0.0:
            extracted_kg = min(excess_kg, cap_kg_h * dt_h)
            dehum_minutes = min(dt_h * 60.0, extracted_kg / cap_kg_h * 60.0)
            dehum_electric_kwh = dehumidifier_power_kw * dehum_minutes / 60.0

            state["dehumidified_kg"] += extracted_kg
            state["dehumidifier_minutes"] += dehum_minutes
            state["dehumidifier_kwh"] += dehum_electric_kwh

            duty_fraction = dehum_minutes / (dt_h * 60.0)
            h_fg_local = latent_heat_vaporization_j_kg(t_air)
            electric_heat_w = dehumidifier_power_kw * 1000.0 * duty_fraction
            latent_heat_w = (extracted_kg * h_fg_local) / dt_s
            dehum_heat_w = (electric_heat_w + latent_heat_w) * dehumidifier_heat_factor

    # 6. Balance térmico 2N con envolvente sol-aire/terreno y calor latente superficial
    ua_env, t_env_eq, _, _, _ = envelope_conductance_and_equivalent_temp(
        room, config, weather
    )
    mean_w = 0.5 * (max(0.0, w_initial) + max(0.0, wout))
    cp_moist = CP_AIR + 1860.0 * mean_w
    ua_vent = (dry_mass * ach_total / 3600.0) * cp_moist
    ua_total = ua_env + ua_vent

    t_ext_effective = (
        (ua_env * t_env_eq + ua_vent * tout) / ua_total
        if ua_total > 1e-9 else tout
    )

    q_air_base = sensible_w + q_solar_air + dehum_heat_w + surf_latent_w
    q_mass_base = q_solar_mass

    t_air_free, _ = exact_2node_thermal_step(
        t_air, t_mass, t_ext_effective, ua_total, ua_int, c_air, c_mass,
        q_air_base, q_mass_base, dt_s
    )

    heater_power_w = heater_kw * 1000.0
    heater_on_seconds = 0.0

    def states_after_heater(on_seconds):
        on_s = clamp(float(on_seconds), 0.0, dt_s)
        off_s = dt_s - on_s
        ta, tm = t_air, t_mass
        if on_s > 1e-9:
            ta, tm = exact_2node_thermal_step(
                ta, tm, t_ext_effective, ua_total, ua_int, c_air, c_mass,
                q_air_base + heater_power_w, q_mass_base, on_s
            )
        if off_s > 1e-9:
            ta, tm = exact_2node_thermal_step(
                ta, tm, t_ext_effective, ua_total, ua_int, c_air, c_mass,
                q_air_base, q_mass_base, off_s
            )
        return ta, tm

    if (
        heater_enabled
        and heater_power_w > 0.0
        and t_air < target_temperature
        and t_air_free < target_temperature
    ):
        ta_full, _ = states_after_heater(dt_s)
        if ta_full <= target_temperature:
            heater_on_seconds = dt_s
        else:
            low, high = 0.0, dt_s
            for _ in range(50):
                mid = (low + high) / 2.0
                ta_mid, _ = states_after_heater(mid)
                if ta_mid < target_temperature:
                    low = mid
                else:
                    high = mid
            heater_on_seconds = (low + high) / 2.0

    t_air_new, t_mass_new = states_after_heater(heater_on_seconds)
    heater_w = heater_power_w * heater_on_seconds / dt_s

    # Media analítica del subpaso (evita sesgo de extremo en temperatura)
    t_air_substep_mean = 0.5 * (t_air + t_air_new)
    if 1e-9 < heater_on_seconds < dt_s - 1e-9:
        t_peak, _ = states_after_heater(heater_on_seconds)
        t_air_substep_mean = (
            0.5 * (t_air + t_peak) * (heater_on_seconds / dt_s)
            + 0.5 * (t_peak + t_air_new) * ((dt_s - heater_on_seconds) / dt_s)
        )

    # 7. Combustión de butano coherente (121.1 g/kWh_PCI y kg de gas sobre fuel_kwh)
    combustion_g = 0.0
    heater_kwh_th = heater_power_w * heater_on_seconds / 3600000.0
    combustion_rate_kg_s = 0.0
    butane_kg_step = 0.0

    if heating_type == "butane" and heater_kwh_th > 0.0:
        butane_flued = bool(resolve_room_param(room, config, "butane_flued", False))
        if butane_flued:
            fuel_kwh = heater_kwh_th / 0.90
            combustion_g = 0.0
        else:
            fuel_kwh = heater_kwh_th
            combustion_g = fuel_kwh * float(
                config.get("combustion_moisture_g_kwh", 121.1)
            )
            combustion_rate_kg_s = (combustion_g / 1000.0) / dt_s

        butane_kg_step = fuel_kwh / 12.8
        heater_kwh = fuel_kwh
    else:
        heater_kwh = heater_energy_kwh(heater_kwh_th, heating_type, cop)
    # 8. Balance analítico de humedad incluyendo sumidero superficial
    total_moisture_source_kg_s = (
        moisture_rate_kg_s
        + combustion_rate_kg_s
        - (extracted_kg / dt_s)
        - (surf_cond_kg / dt_s)
    )

    if ach_total > 0.0:
        mass_flow_vent_kg_s = dry_mass * ach_total / 3600.0
        w_eq = wout + total_moisture_source_kg_s / mass_flow_vent_kg_s
        decay = math.exp(-(mass_flow_vent_kg_s / effective_moisture_mass) * dt_s)
        w = max(0.0, w_eq + (w_initial - w_eq) * decay)
        state["ventilation_m3"] += ach_total * volume * dt_h
    else:
        w = max(
            0.0,
            w_initial + (total_moisture_source_kg_s * dt_s) / effective_moisture_mass
        )

    if ach_window_used > 0.0:
        state["ventilation_minutes"] += dt_h * 60.0

    # 9. Acumuladores finales
    state["heater_kwh_th"] += heater_kwh_th
    state["heater_kwh"] += heater_kwh
    state["heater_butane_kg"] += butane_kg_step
    if heater_on_seconds > 0.0:
        state["heater_minutes"] += heater_on_seconds / 60.0

    state["temperature"] = t_air_new
    state["mass_temperature"] = t_mass_new
    state["w"] = w
    update_room_thermal_properties(room, state, pressure)

    # Saturación volumétrica residual (solo si w aún excede saturación del aire)
    air_cond = apply_condensation(state, psych, pressure)
    if air_cond > 0.0:
        h_fg_local = latent_heat_vaporization_j_kg(t_air_new)
        state["temperature"] += (
            (air_cond * h_fg_local) / max(100.0, state["air_capacity"])
        )
        update_room_thermal_properties(room, state, pressure)

    return {
        "people": people,
        "solar_ghi": solar_ghi,
        "solar_w": solar_w,
        "ua": ua_total,
        "ua_envelope": ua_env,
        "ua_vent": ua_vent,
        "heater_w": heater_w,
        "heater_on_w": heater_power_w if heater_on_seconds > 0.0 else 0.0,
        "heater_kw": heater_kw,
        "heater_on_minutes": heater_on_seconds / 60.0,
        "dehum_heat_w": dehum_heat_w,
        "dehum_minutes": dehum_minutes,
        "dehum_kg": extracted_kg,
        "combustion_g": combustion_g,
        "ventilation_ach": ach_total,
        "ventilation_window_ach": ach_window_used,
        "heater_kwh_th": heater_kwh_th,
        "heating_type": heating_type,
        "mass_temperature": t_mass_new,
        "t_air_substep_mean": t_air_substep_mean,
        "glass_condensate_kg": glass_cond_kg,
        "min_surface_temperature": min_t_si
    }

# ---------------------------------------------------------------------------
# RESULTADOS HORARIOS
# ---------------------------------------------------------------------------

def counter_delta(state, key):
    """Incremento de un contador acumulado desde el inicio de la hora."""
    base = 0.0
    hour_base = state.get("_hour_base") or {}
    if key in hour_base:
        base = float(hour_base[key])
    return max(0.0, float(state.get(key, 0.0)) - base)


def room_hour_result(room, state, config, psych, weather,
                     hour, hour_data):
    """
    Construye el resultado horario de una estancia incluyendo el nodo de masa
    térmica, temperatura superficial del vidrio y condensación real en ventanas.

    tin, rh y w_g_kg:
        Estado al final de la hora.

    tin_avg, rh_avg y w_g_kg_avg:
        Condiciones medias durante los subpasos de esa hora.

    wet_bulb_c:
        Temperatura de bulbo húmedo calculada con las condiciones
        medias horarias. Se utiliza como indicador higrotérmico
        comparativo, no como PMV.

    Los consumos, caudales y minutos son el incremento de esa hora,
    no el total desde el inicio de la simulación. Los campos *_total
    conservan el acumulado.
    """

    pressure = resolve_pressure_pa(config)

    # Estado final de la hora
    t = float(state["temperature"])
    t_mass = float(state.get("mass_temperature", t))
    w = max(0.0, float(state["w"]))

    rh = psych.relative_humidity(t, w, pressure)
    dew = psych.dew_point(t, w, pressure)

    # Medias horarias (integrando la media analítica de cada subpaso)
    samples = max(1, int(hour_data.get("samples", 1)))
    t_avg = hour_data.get("temperature_sum", t) / samples
    t_mass_avg = hour_data.get("mass_temperature_sum", t_mass) / samples
    w_avg = max(0.0, hour_data.get("humidity_ratio_sum", w) / samples)

    rh_avg = psych.relative_humidity(t_avg, w_avg, pressure)
    wet_bulb = wet_bulb_temperature_c(psych, t_avg, w_avg, pressure)

    # Temperatura superficial interior más fría real y condensación acumulada
    tout = float(weather["temperature"])
    t_surface = float(state.get("min_surface_temperature", t))
    t_glass = float(state.get("glass_temperature", t_surface))
    cond_hour = float(state.get("condensate_hour_kg", 0.0))
    glass_cond_hour = float(state.get("glass_condensate_hour_kg", 0.0))

    return {
        "hour": hour,
        "time": weather.get("timestamp"),

        "tout": tout,
        "rhout": float(weather["rh"]),

        # Radiación global horizontal exterior.
        "solar": float(weather["solar"]),

        # Estado final.
        "tin": t,
        "mass_temperature": t_mass,
        "rh": rh,
        "w_g_kg": w * 1000.0,

        # Medias horarias
        "tin_avg": t_avg,
        "mass_temperature_avg": t_mass_avg,
        "rh_avg": rh_avg,
        "w_g_kg_avg": w_avg * 1000.0,

        # Indicador higrotérmico comparativo
        "wet_bulb_c": wet_bulb,
        "hygrothermal_index_c": wet_bulb,

        # Punto de rocío y condensación superficial
        "dew": dew,
        "surface": t_surface,
        "glass_temperature": t_glass,
        "condensation": (t_surface <= dew) or (cond_hour > 0.0),

        # Condensación efectiva (vidrios + cerramientos + aire)
        "condensate_kg": cond_hour,
        "condensate_total_kg": state["condensate_kg"],
        "glass_condensate_kg": glass_cond_hour,
        "glass_condensate_total_kg": state.get("glass_condensate_kg", 0.0),

        # Deshumidificación
        "dehum_kg": counter_delta(state, "dehumidified_kg"),
        "dehum_kg_total": state["dehumidified_kg"],
        "dehum_kwh": counter_delta(state, "dehumidifier_kwh"),
        "dehum_kwh_total": state["dehumidifier_kwh"],
        "dehum_min": counter_delta(state, "dehumidifier_minutes"),
        "dehum_min_total": state["dehumidifier_minutes"],

        # Calefacción
        "heater_kwh": counter_delta(state, "heater_kwh"),
        "heater_kwh_total": state["heater_kwh"],
        "heater_kwh_th": counter_delta(state, "heater_kwh_th"),
        "heater_kwh_th_total": state["heater_kwh_th"],
        "heater_butane_kg": counter_delta(state, "heater_butane_kg"),
        "heater_butane_kg_total": state["heater_butane_kg"],
        "heat_min": counter_delta(state, "heater_minutes"),
        "heat_min_total": state["heater_minutes"],

        # Ventilación
        "ventilation_m3": counter_delta(state, "ventilation_m3"),
        "ventilation_m3_total": state["ventilation_m3"],
        "vent_min": counter_delta(state, "ventilation_minutes"),
        "vent_min_total": state["ventilation_minutes"],

        # Estado físico de la estancia
        "dry_air_kg": state["dry_air_kg"],
        "ua": hour_data["ua"],
        "capacity_mj_k": state["capacity"] / 1000000.0,
        "air_capacity_mj_k": state.get("air_capacity", 0.0) / 1000000.0,
        "mass_capacity_mj_k": state.get("mass_capacity", 0.0) / 1000000.0,

        # Ganancia solar media y ocupación
        "solar_w": hour_data["solar_w"],
        "people": hour_data["people"]
    }

# ---------------------------------------------------------------------------
# SIMULACION MULTIESTANCIA
# ---------------------------------------------------------------------------

def normalize_weather_row(row, timestamp=None,
                          utc_offset_seconds=None):
    """
    Convierte una fila meteorológica en un diccionario normalizado.

    Admite:
        - Filas antiguas con 4 campos.
        - Filas actuales con 6 campos.
        - Filas nuevas con 8 campos, incluidas DNI y DHI.
    """

    if isinstance(row, dict):

        return {
            "hour": int(row.get("hour", 0)),
            "temperature": float(row["temperature"]),
            "rh": float(row["rh"]),
            "solar": float(row.get("solar", 0.0)),
            "wind_speed_m_s": float(
                row.get("wind_speed_m_s", 0.0)
            ),
            "wind_direction_deg": row.get(
                "wind_direction_deg"
            ),
            "dni": row.get("dni"),
            "dhi": row.get("dhi"),
            "timestamp": timestamp
        }

    return {
        "hour": int(row[0]),
        "temperature": float(row[1]),
        "rh": float(row[2]),
        "solar": float(row[3]),
        "wind_speed_m_s": (
            float(row[4]) if len(row) > 4 else 0.0
        ),
        "wind_direction_deg": (
            float(row[5]) if len(row) > 5 else None
        ),
        "dni": (
            None
            if len(row) <= 6 or row[6] is None
            else float(row[6])
        ),
        "dhi": (
            None
            if len(row) <= 7 or row[7] is None
            else float(row[7])
        ),
        "timestamp": timestamp,
        "utc_offset_seconds": utc_offset_seconds
    }

def normalize_connections(config, room_names):
    """
    Normaliza las conexiones.

    Formato:
    {
        "room_a": "SALON",
        "room_b": "COCINA",
        "type": "open",
        "ventilation_transfer_factor": 0.5
    }
    """
    connections = []

    for connection in config.get("connections", []):
        a = connection.get("room_a")
        b = connection.get("room_b")

        if a not in room_names or b not in room_names or a == b:
            continue

        item = copy.deepcopy(connection)

        item.setdefault("type", "open")
        item.setdefault("ventilation_transfer_factor", 0.0)

        connections.append(item)

    return connections

import sys
import os
import linecache
import functools
from datetime import datetime


def debug_calculo(func):
    """
    Registra los pasos de cálculo de una simulación.

    El fichero se genera junto al script y contiene las líneas
    ejecutadas, sus comentarios y las variables locales.

    No modifica los resultados del motor.
    """

    @functools.wraps(func)
    def wrapper(*args, **kwargs):

        # Ubicación del script y fichero de depuración.
        script = os.path.abspath(__file__)
        carpeta = os.path.dirname(script)
        ruta = os.path.join(carpeta, "debug_calculo.txt")

        archivo = open(ruta, "w", encoding="utf-8")

        archivo.write(
            "DEBUG DEL MOTOR HIGROTÉRMICO\n"
            "Inicio: {}\n\n".format(datetime.now())
        )

        # Conservamos cualquier trazador previo.
        trazador_anterior = sys.gettrace()

        def trace(frame, event, arg):
            """
            Registra las líneas ejecutadas dentro del script.
            """

            # No registrar funciones de otros módulos.
            if os.path.abspath(frame.f_code.co_filename) != script:
                return None

            if event == "line":

                numero = frame.f_lineno
                funcion = frame.f_code.co_name

                # Recuperar el código fuente de la línea.
                codigo = linecache.getline(
                    script, numero
                ).strip()

                archivo.write(
                    "\n[{}:{}] {}\n".format(
                        funcion, numero, codigo
                    )
                )

                # Registrar el comentario inmediatamente anterior,
                # cuando exista.
                comentario = linecache.getline(
                    script, numero - 1
                ).strip()

                if comentario.startswith("#"):
                    archivo.write(
                        "Comentario: {}\n".format(comentario)
                    )

                # Registrar las variables locales disponibles.
                # Los valores corresponden al estado anterior
                # a la ejecución de la línea indicada.
                for nombre, valor in frame.f_locals.items():

                    try:
                        representacion = repr(valor)
                    except Exception:
                        representacion = "<no representable>"

                    archivo.write(
                        "    {} = {}\n".format(
                            nombre, representacion
                        )
                    )

            return trace

        try:
            # Activar el registro exclusivamente durante
            # la ejecución de la simulación.
            sys.settrace(trace)

            return func(*args, **kwargs)

        finally:
            # Restaurar el estado incluso si hay una excepción.
            sys.settrace(trazador_anterior)

            archivo.write(
                "\nFin: {}\n".format(datetime.now())
            )

            archivo.close()

    return wrapper

#@debug_calculo
def simulate(config, selected_room=None, hours=24, substep_minutes=5):
    """
    Simula la vivienda completa, manteniendo todas las estancias
    y sus conexiones.

    selected_room:
        None -> presenta los resultados globales.
        int  -> presenta los resultados de la estancia por índice.
        str  -> presenta los resultados de la estancia por nombre.

    La selección NO altera el proceso físico de simulación.

    Aunque se solicite una única estancia, todas las habitaciones
    conectadas participan en la evolución de sus estados.

    Devuelve:
        results:
            Resultados de la vista seleccionada.

        global_results:
            Resultados globales de toda la vivienda.

        rooms:
            Resultados horarios de cada estancia.

        room_results:
            Resumen final de todas las estancias.
    """

    psych = Psychrometrics()

    rooms_cfg = copy.deepcopy(
        config.get("rooms", [])
    )

    if not rooms_cfg:
        raise ValueError(
            "No hay estancias configuradas."
        )

    config["pressure_pa"] = resolve_pressure_pa(config)
    pressure = float(config["pressure_pa"])
    
    weather_rows = config.get("weather", [])

    if len(weather_rows) < min(int(hours), 24):
        raise ValueError(
            "El perfil meteorológico no contiene suficientes horas."
        )

    weather_times = config.get(
        "weather_times",
        []
    )

    weather_utc_offset = config.get(
        "weather_utc_offset_seconds"
    )
    config["weather"] = align_weather_midpoint(config["weather"])

    hours = int(hours)
    substep_minutes = float(substep_minutes)

    if hours <= 0:
        raise ValueError(
            "El número de horas debe ser positivo."
        )

    if substep_minutes <= 0:
        raise ValueError(
            "El subpaso debe ser positivo."
        )

    # --------------------------------------------------------------
    # 1. PREPARACIÓN DE TODAS LAS ESTANCIAS
    # --------------------------------------------------------------

    room_names_list = [
        room["name"]
        for room in rooms_cfg
    ]

    if len(set(room_names_list)) != len(room_names_list):
        raise ValueError(
            "Hay nombres de estancia duplicados."
        )

    room_map = {
        room["name"]: room
        for room in rooms_cfg
    }

    room_names = set(
        room_map.keys()
    )

    # Todas las conexiones se mantienen.
    connections = normalize_connections(
        config,
        room_names
    )

    # --------------------------------------------------------------
    # 2. INICIALIZACIÓN DE ESTADOS
    # --------------------------------------------------------------

    states = {}

    for room in rooms_cfg:

        states[room["name"]] = create_room_state(
            room,
            config,
            psych
        )

    results_by_room = {
        room["name"]: []
        for room in rooms_cfg
    }

    # --------------------------------------------------------------
    # 3. RESOLUCIÓN TEMPORAL
    # --------------------------------------------------------------

    dt_s = (
        substep_minutes * 60.0
    )

    steps_per_hour = int(
        round(3600.0 / dt_s)
    )

    if (
        abs(steps_per_hour * dt_s - 3600.0)
        > 1e-6
    ):
        raise ValueError(
            "El subpaso debe dividir exactamente una hora."
        )

    # --------------------------------------------------------------
    # 4. SIMULACIÓN HORARIA
    # --------------------------------------------------------------

    for hour in range(hours):

        weather_index = (
            hour % len(weather_rows)
        )

        wx_row = weather_rows[weather_index]

        timestamp = (
            weather_times[weather_index]
            if weather_index < len(weather_times)
            else None
        )

        weather = normalize_weather_row(
            wx_row,
            timestamp,
            weather_utc_offset
        )

        # ----------------------------------------------------------
        # 4.1. REINICIO DE ACUMULADORES HORARIOS
        # ----------------------------------------------------------

        for state in states.values():

            state["condensate_hour_kg"] = 0.0
            state["glass_condensate_hour_kg"] = 0.0
            state["_hour_base"] = {
                "dehumidified_kg": state["dehumidified_kg"],
                "dehumidifier_kwh": state["dehumidifier_kwh"],
                "heater_kwh": state["heater_kwh"],
                "heater_kwh_th": state["heater_kwh_th"],
                "heater_butane_kg": state["heater_butane_kg"],
                "ventilation_m3": state["ventilation_m3"],
                "ventilation_minutes": state["ventilation_minutes"],
                "dehumidifier_minutes": state["dehumidifier_minutes"],
                "heater_minutes": state["heater_minutes"]
            }

        # Acumuladores de las variables horarias.
        hour_data = {}

        for name in states:
            hour_data[name] = {
                "ua": 0.0,
                "solar_w": 0.0,
                "people": 0,
                "temperature_sum": 0.0,
                "mass_temperature_sum": 0.0,
                "humidity_ratio_sum": 0.0,
                "samples": 0
            }

        # ----------------------------------------------------------
        # 4.2. SUBPASOS DE CINCO MINUTOS
        # ----------------------------------------------------------

        for step in range(steps_per_hour):

            # A. Caudales de las ventanas.
            #
            # Se calculan antes del intercambio entre estancias.
            for room in rooms_cfg:
                r_name = room["name"]
                states[r_name]["_window_airflow"] = window_airflow(
                    room, weather, t_indoor=states[r_name]["temperature"]
                )

            # B. Intercambio entre estancias.
            #
            # Se utilizan todos los estados simultáneamente.
            exchange_air_between_rooms(
                room_map, states, connections, pressure, dt_s
            )

            # C. Evolución individual de cada estancia.
            for room in rooms_cfg:

                name = room["name"]

                data = simulate_room_substep(
                    room, states[name], config, weather, psych, hour, dt_s
                )

                # Acumulación de conductancia y ganancias solares.
                hour_data[name]["ua"] += data["ua"]
                hour_data[name]["solar_w"] += data["solar_w"]
                hour_data[name]["people"] = data["people"]

                # Acumulación de los estados al final de cada subpaso.
                # Se utilizará para obtener las medias horarias.
                hour_data[name]["temperature_sum"] += data.get(
                    "t_air_substep_mean", states[name]["temperature"]
                )
                
                hour_data[name]["mass_temperature_sum"] += states[name].get(
                    "mass_temperature", states[name]["temperature"]
                )

                hour_data[name]["humidity_ratio_sum"] += (
                    states[name]["w"]
                )

                hour_data[name]["samples"] += 1

        # ----------------------------------------------------------
        # 4.3. RESULTADOS HORARIOS DE CADA ESTANCIA
        # ----------------------------------------------------------

        for room in rooms_cfg:

            name = room["name"]

            hour_data[name]["ua"] /= (
                steps_per_hour
            )

            hour_data[name]["solar_w"] /= (
                steps_per_hour
            )

            result = room_hour_result(
                room,
                states[name],
                config,
                psych,
                weather,
                hour,
                hour_data[name]
            )

            results_by_room[name].append(
                result
            )

    # --------------------------------------------------------------
    # 5. RESUMEN DE CADA ESTANCIA
    # --------------------------------------------------------------

    room_summary = {}

    for room in rooms_cfg:

        name = room["name"]

        rows = results_by_room[name]

        if not rows:
            continue

        last = rows[-1]

        mean_ua = (
            sum(
                row["ua"]
                for row in rows
            ) / len(rows)
        )

        room_summary[name] = {
            "tin": last["tin"],
            "mass_temperature": last["mass_temperature"],
            "rh": last["rh"],
            "w_g_kg": last["w_g_kg"],
            "wet_bulb_c": last["wet_bulb_c"],
            "condensate_kg": sum(row.get("condensate_kg", 0.0) for row in rows),
            "glass_condensate_kg": sum(row.get("glass_condensate_kg", 0.0) for row in rows),
            "volume": states[name]["volume"],
            "capacity": states[name]["capacity"],
            "ua": mean_ua
        }

    # --------------------------------------------------------------
    # 6. MAGNITUDES GLOBALES
    # --------------------------------------------------------------

    total_volume = sum(
        state["volume"]
        for state in states.values()
    )

    total_capacity = sum(
        state["capacity"]
        for state in states.values()
    )

    total_ua = sum(
        room_summary[name]["ua"]
        for name in room_summary
    )

    # --------------------------------------------------------------
    # 7. RESULTADOS GLOBALES HORARIOS
    # --------------------------------------------------------------

    global_results = []

    for index in range(hours):

        total_dry_mass = 0.0

        # Estados finales.
        weighted_temperature = 0.0
        weighted_w = 0.0
        weighted_surface = 0.0

        # Medias temporales horarias.
        weighted_temperature_avg = 0.0
        weighted_w_avg = 0.0

        room_rows = [
            results_by_room[name][index]
            for name in results_by_room
        ]

        for result in room_rows:

            mass = max(
                0.01,
                float(result.get("dry_air_kg", 0.0))
            )

            total_dry_mass += mass

            weighted_temperature += (
                result["tin"] * mass
            )

            weighted_w += (
                result["w_g_kg"] / 1000.0 * mass
            )

            weighted_surface += (
                result.get("surface", result["tin"])
                * mass
            )

            weighted_temperature_avg += (
                result["tin_avg"] * mass
            )

            weighted_w_avg += (
                result["w_g_kg_avg"] / 1000.0 * mass
            )
            
        total_mass_cap = sum(max(0.001, float(r.get("mass_capacity_mj_k", 0.0))) for r in room_rows)
        mean_mass_t = sum(
            r.get("mass_temperature", r["tin"]) * max(0.001, float(r.get("mass_capacity_mj_k", 0.0)))
            for r in room_rows
        ) / total_mass_cap
        mean_mass_t_avg = sum(
            r.get("mass_temperature_avg", r["tin_avg"]) * max(0.001, float(r.get("mass_capacity_mj_k", 0.0)))
            for r in room_rows
        ) / total_mass_cap

        mean_t = (
            weighted_temperature
            / max(0.01, total_dry_mass)
        )

        mean_w = (
            weighted_w
            / max(0.01, total_dry_mass)
        )

        mean_surface = (
            weighted_surface
            / max(0.01, total_dry_mass)
        )

        mean_t_avg = (
            weighted_temperature_avg
            / max(0.01, total_dry_mass)
        )

        mean_w_avg = (
            weighted_w_avg
            / max(0.01, total_dry_mass)
        )

        mean_rh = psych.relative_humidity(
            mean_t,
            mean_w,
            pressure
        )

        mean_rh_avg = psych.relative_humidity(
            mean_t_avg,
            mean_w_avg,
            pressure
        )

        mean_dew = psych.dew_point(
            mean_t,
            mean_w,
            pressure
        )

        mean_wet_bulb = wet_bulb_temperature_c(
            psych,
            mean_t_avg,
            mean_w_avg,
            pressure
        )

        def sum_key(key):
            return sum(
                row.get(key, 0.0)
                for row in room_rows
            )

        global_results.append({

            "hour": index,
            "time": room_rows[0].get("time"),

            # Estado final global.
            "tin": mean_t,
            "rh": mean_rh,
            "w_g_kg": mean_w * 1000.0,

            # Medias horarias globales.
            "tin_avg": mean_t_avg,
            "rh_avg": mean_rh_avg,
            "w_g_kg_avg": mean_w_avg * 1000.0,

            # Indicador higrotérmico.
            "wet_bulb_c": mean_wet_bulb,
            "hygrothermal_index_c": mean_wet_bulb,

            "dew": mean_dew,
            "surface": mean_surface,

            "condensation": any(
                row.get("condensation", False)
                for row in room_rows
            ),

            "tout": room_rows[0]["tout"],
            "rhout": room_rows[0]["rhout"],
            "solar": room_rows[0]["solar"],

            # Magnitudes agregadas de las estancias.
            "solar_w": sum_key("solar_w"),
            "ua": sum_key("ua"),

            "condensate_kg": sum_key("condensate_kg"),

            "dehum_kg": sum_key("dehum_kg"),
            "dehum_kwh": sum_key("dehum_kwh"),

            "heater_kwh": sum_key("heater_kwh"),
            "heater_kwh_th": sum_key("heater_kwh_th"),
            "heater_butane_kg": sum_key("heater_butane_kg"),

            "ventilation_m3": sum_key("ventilation_m3"),
            "vent_min": sum_key("vent_min"),

            "dehum_min": sum_key("dehum_min"),
            "heat_min": sum_key("heat_min"),
            "mass_temperature": mean_mass_t,
            "mass_temperature_avg": mean_mass_t_avg,
            "glass_condensate_kg": sum_key("glass_condensate_kg")
        })

    # --------------------------------------------------------------
    # 8. RESULTADO COMPLETO
    # --------------------------------------------------------------

    full_result = {
        "room": "TODA LA VIVIENDA",

        "results": global_results,
        "global_results": global_results,

        "rooms": results_by_room,
        "room_results": room_summary,

        "room_order": room_names_list,

        "ua": total_ua,
        "volume": total_volume,
        "capacity": total_capacity
    }

    # La selección se aplica exclusivamente a la vista de resultados.
    return select_simulation_view(
        full_result,
        selected_room
    )

def select_simulation_view(simulation_result, selected_room=None):
    """
    Genera una vista de resultados a partir de una simulación completa.

    No ejecuta cálculos físicos ni modifica los resultados almacenados.

    selected_room:
        None -> vista global.
        int  -> índice de la estancia.
        str  -> nombre de la estancia.
    """

    view = dict(simulation_result)

    if (
        selected_room is None
        or selected_room == "TODA LA VIVIENDA"
    ):

        view["room"] = "TODA LA VIVIENDA"

        view["results"] = (
            simulation_result["global_results"]
        )

        view["selected_room"] = None

        return view

    room_order = simulation_result["room_order"]

    if isinstance(selected_room, int):

        if not 0 <= selected_room < len(room_order):
            raise ValueError(
                "Índice de estancia no válido."
            )

        room_name = room_order[selected_room]

    elif isinstance(selected_room, str):

        room_name = selected_room

        if room_name not in simulation_result["rooms"]:
            raise ValueError(
                "La estancia seleccionada no existe."
            )

    else:

        raise ValueError(
            "Selección de estancia no válida."
        )

    view["room"] = room_name

    view["results"] = (
        simulation_result["rooms"][room_name]
    )

    view["selected_room"] = room_name

    room_summary = (
        simulation_result["room_results"][room_name]
    )

    view["ua"] = room_summary["ua"]
    view["volume"] = room_summary["volume"]
    view["capacity"] = room_summary["capacity"]

    return view

def simulation_signature(config, hours=24, substep_minutes=5):
    """
    Genera una huella determinista de la configuración de simulación.

    La huella cambia cuando cambia cualquier dato del JSON,
    el número de horas o el intervalo de integración.

    No incluye la selección de estancia: cambiar la vista no
    invalida los resultados calculados.
    """

    payload = {
        "config": config,
        "hours": int(hours),
        "substep_minutes": float(substep_minutes)
    }

    serialized = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(
        serialized.encode("utf-8")
    ).hexdigest()

# ---------------------------------------------------------------------------
# CONFIGURACION Y VALIDACION
# ---------------------------------------------------------------------------

def _ensure_room_defaults(rooms):
    """
    Completa los parámetros predeterminados de las estancias.

    La disponibilidad de los equipos se establece en False cuando
    no está especificada expresamente en el JSON.

    Los valores explícitos existentes se conservan.
    """

    for room in rooms:

        room.setdefault(
            "windows_open",
            False
        )

        room.setdefault(
            "window_opening_area_m2",
            0.0
        )

        room.setdefault(
            "window_airflow_m3_h",
            None
        )

        room.setdefault(
            "wind_factor",
            0.60
        )

        room.setdefault(
            "window_discharge_coefficient",
            0.60
        )

        # La ausencia de equipo no equivale a equipo instalado.
        room.setdefault(
            "heater_enabled",
            False
        )

        room.setdefault(
            "dehumidifier_enabled",
            False
        )

        # Valores técnicos de referencia.
        # Solo se utilizan si el equipo correspondiente está habilitado.
        room.setdefault(
            "heater_kw",
            0.0
        )

        room.setdefault(
            "dehumidifier_l_day",
            0.0
        )

        room.setdefault(
            "dehumidifier_power_kw",
            0.0
        )

        room.setdefault(
            "heating_type",
            "butane"
        )

        room.setdefault(
            "window_groups",
            []
        )
        room.setdefault("hygroscopic_buffer_factor", None)
        room.setdefault("internal_coupling_w_m2k", None)
        room.setdefault("solar_mass_fraction", None)
        room.setdefault("floor_against_ground", True)
        room.setdefault("butane_flued", None)
        room.setdefault("window_open_ratio", 0.5)
        room.setdefault("window_open_height", 1.2)
        room.setdefault("window_ventilation_mode", "single_sided")

def load_config(path=CONFIG_FILE):
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        merged = copy.deepcopy(DEFAULT_CONFIG)
        merged.update(data)
        merged.setdefault("connections", [])
        _ensure_room_defaults(merged.get("rooms") or [])
        return merged

    merged = copy.deepcopy(DEFAULT_CONFIG)
    _ensure_room_defaults(merged["rooms"])
    return merged


def save_config(config, path=CONFIG_FILE):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)


def validate_config(config):
    """Valida los parámetros básicos del modelo."""
    positive = (
        "pressure_pa",
        "thermal_mass_j_m2k",
        "heater_kw"
    )

    for key in positive:
        if float(config[key]) <= 0:
            raise ValueError(
                "El parámetro %s debe ser positivo." % key
            )

    if not 0 < float(config["target_rh"]) <= 100:
        raise ValueError(
            "La HR objetivo debe estar entre 0 y 100."
        )

    if not 0 <= float(config.get("initial_rh", 0)) <= 100:
        raise ValueError(
            "La HR inicial debe estar entre 0 y 100."
        )

    if float(config.get("heat_pump_cop", 1.0)) <= 0:
        raise ValueError(
            "El COP de la bomba de calor debe ser positivo."
        )

    weather = config.get("weather") or []
    if len(weather) < 24:
        raise ValueError(
            "El perfil meteorológico debe contener 24 horas."
        )

    for i, row in enumerate(weather):
        if not isinstance(row, (list, tuple)) or len(row) < 4:
            raise ValueError(
                "La hora %d del perfil exterior está incompleta." % i
            )
        rh = float(row[2])
        if not 0 <= rh <= 100:
            raise ValueError(
                "La HR exterior de la hora %d debe estar entre 0 y 100."
                % i
            )
        if float(row[3]) < 0:
            raise ValueError(
                "La radiación de la hora %d no puede ser negativa." % i
            )
        if len(row) > 4 and float(row[4]) < 0:
            raise ValueError(
                "El viento de la hora %d no puede ser negativo." % i
            )
        if len(row) > 5 and not 0 <= float(row[5]) <= 360:
            raise ValueError(
                "La dirección del viento de la hora %d "
                "debe estar entre 0 y 360°." % i
            )

    if not config["rooms"]:
        raise ValueError("Debe existir al menos una estancia.")

    room_names = set()

    for room in config["rooms"]:
        name = room["name"]

        if name in room_names:
            raise ValueError(
                "Nombre de estancia duplicado: %s" % name
            )
        for key in ("internal_gain_w", "dehumidifier_l_day",
                    "dehumidifier_power_kw", "heater_kw"):
            value = room.get(key)
            if value is not None and float(value) < 0:
                raise ValueError(
                    "%s: %s no puede ser negativo." % (name, key))

        ht = room.get("heating_type")
        if ht and ht not in ("butane", "electric", "heat_pump"):
            raise ValueError(
                "%s: tipo de calefacción no válido: %s" % (name, ht))

        room_names.add(name)

        for key in ("height", "floor_area"):
            if float(room[key]) <= 0:
                raise ValueError(
                    "%s: %s debe ser positivo." % (name, key)
                )

        for key in (
            "window_area", "wall_area", "roof_area",
            "floor_exposed_area", "window_u", "wall_u",
            "roof_u", "floor_u", "air_changes_h",
            "thermal_mass_j_m2k", "window_opening_area_m2",
            "wind_factor", "window_discharge_coefficient"
        ):
            if float(room.get(key, 0.0)) < 0:
                raise ValueError(
                    "%s: %s no puede ser negativo." % (name, key)
                )

        custom_flow = room.get("window_airflow_m3_h")

        if custom_flow is not None and float(custom_flow) < 0:
            raise ValueError(
                "%s: el caudal de ventana no puede ser negativo." % name
            )
            
        h_buf = room.get("hygroscopic_buffer_factor")
        if h_buf is not None and float(h_buf) < 1.0:
            raise ValueError(
                "%s: hygroscopic_buffer_factor debe ser >= 1.0." % name
            )

        h_int = room.get("internal_coupling_w_m2k")
        if h_int is not None and float(h_int) <= 0.0:
            raise ValueError(
                "%s: internal_coupling_w_m2k debe ser positivo." % name
            )

        s_frac = room.get("solar_mass_fraction")
        if s_frac is not None and not (0.0 <= float(s_frac) <= 1.0):
            raise ValueError(
                "%s: solar_mass_fraction debe estar entre 0 y 1." % name
            )

    for connection in config.get("connections", []):
        a = connection.get("room_a")
        b = connection.get("room_b")

        if a not in room_names or b not in room_names:
            raise ValueError(
                "Una conexión hace referencia a una estancia inexistente."
            )

        if a == b:
            raise ValueError(
                "Una estancia no puede conectarse consigo misma."
            )

        factor = float(
            connection.get("ventilation_transfer_factor", 0.0)
        )

        if not 0.0 <= factor <= 1.0:
            raise ValueError(
                "El factor de transferencia debe estar entre 0 y 1."
            )

        if connection.get("type") == "custom":
            flow = connection.get(
                "airflow_m3_h", connection.get("flow_m3_h")
            )
            if flow is None:
                raise ValueError(
                    "La conexión custom entre {} y {} necesita "
                    "un caudal.".format(a, b)
                )
            if float(flow) < 0:
                raise ValueError(
                    "El caudal de la conexión entre %s y %s "
                    "no puede ser negativo." % (a, b)
                )

    if float(config.get("ventilation_max_ach", 0.0)) < 0:
        raise ValueError(
            "La ventilación máxima no puede ser negativa."
        )

# ---------------------------------------------------------------------------
# CALIBRACION DEL MODELO Y SIMULACION CON ASIMILACION (actualizacion de parametross)
# ---------------------------------------------------------------------------

class AdaptiveCalibrator:
    """
    Motor de contraste y auto-calibración progresiva (Gemelo Digital).
    Compara mediciones reales (T, HR) por estancia y hora contra la
    predicción del modelo 2N-Hygro y ajusta suavemente los parámetros
    característicos de cada habitación.
    """

    def __init__(self, config, learning_rate=0.04):
        self.cfg = copy.deepcopy(config)
        self.lr = clamp(float(learning_rate), 0.005, 0.20)
        self.psych = Psychrometrics()

    def _compute_residuals(self, current_cfg, observations):
        """
        Ejecuta una simulación sobre el horizonte de las observaciones
        y devuelve el error medio por estancia en T (°C) y w (kg/kg).
        Formato de observations:
        [
            {"hour": 0, "room": "SALON", "tin": 18.5, "rh": 62.0},
            {"hour": 1, "room": "SALON", "tin": 19.1, "rh": 60.5},
            ...
        ]
        """
        if not observations:
            return {}

        max_hour = max(int(obs["hour"]) for obs in observations) + 1
        hours_to_sim = min(max_hour, len(current_cfg.get("weather", [])))
        if hours_to_sim <= 0:
            return {}

        # Inicializar estado con la primera medición disponible de cada estancia
        sim_cfg = copy.deepcopy(current_cfg)
        first_obs_by_room = {}
        for obs in sorted(observations, key=lambda x: int(x["hour"])):
            r_name = obs["room"]
            if r_name not in first_obs_by_room:
                first_obs_by_room[r_name] = obs

        if first_obs_by_room:
            temps = [float(o["tin"]) for o in first_obs_by_room.values()]
            rhs = [float(o["rh"]) for o in first_obs_by_room.values()]
            sim_cfg["initial_temperature"] = sum(temps) / len(temps)
            sim_cfg["initial_rh"] = sum(rhs) / len(rhs)

        sim_res = simulate(sim_cfg, hours=hours_to_sim, substep_minutes=5)
        rooms_sim = sim_res.get("rooms", {})
        pressure = float(sim_cfg["pressure_pa"])

        residuals = {}
        for obs in observations:
            r_name = obs["room"]
            h = int(obs["hour"])
            if r_name not in rooms_sim or h >= len(rooms_sim[r_name]):
                continue

            pred_row = rooms_sim[r_name][h]
            t_meas = float(obs["tin"])
            rh_meas = float(obs["rh"])
            w_meas = self.psych.humidity_ratio(t_meas, rh_meas, pressure)

            t_pred = float(pred_row["tin"])
            w_pred = float(pred_row["w_g_kg"]) / 1000.0

            err_t = t_meas - t_pred
            err_w = w_meas - w_pred

            # Filtro de anomalías (ignora eventos extremos no modelados)
            if abs(err_t) > 3.0 or abs(err_w) > 0.004:
                continue

            entry = residuals.setdefault(r_name, {"err_t": [], "err_w": [], "abs_err_t": [], "abs_err_w": []})
            entry["err_t"].append(err_t)
            entry["err_w"].append(err_w)
            entry["abs_err_t"].append(abs(err_t))
            entry["abs_err_w"].append(abs(err_w))

        return residuals

    def assimilate_and_update(self, observations, iterations=8):
        """
        Ajusta iterativamente los parámetros físicos de las estancias observadas
        usando gradientes numéricos locales (sensibilidad física de cada parámetro).
        """
        report = {}

        for _ in range(max(1, int(iterations))):
            base_res = self._compute_residuals(self.cfg, observations)
            if not base_res:
                break

            for room in self.cfg.get("rooms", []):
                r_name = room["name"]
                if r_name not in base_res or not base_res[r_name]["err_t"]:
                    continue

                mean_err_t = sum(base_res[r_name]["err_t"]) / len(base_res[r_name]["err_t"])
                mean_err_w = sum(base_res[r_name]["err_w"]) / len(base_res[r_name]["err_w"])

                # 1. Ajuste de infiltración base (air_changes_h) mediante balance de humedad
                # Si w_real < w_pred (mean_err_w < 0) en invierno, entra más aire seco exterior -> subir ACH
                pressure = resolve_pressure_pa(self.cfg)
                w_out_avg = sum(
                    self.psych.humidity_ratio(float(w_row[1]), float(w_row[2]), pressure)
                    for w_row in self.cfg.get("weather", [])[:12]
                ) / max(1, min(12, len(self.cfg.get("weather", []))))

                w_in_avg = self.psych.humidity_ratio(
                    float(self.cfg["initial_temperature"]),
                    float(self.cfg["initial_rh"]),
                    float(self.cfg["pressure_pa"])
                )
                delta_w_ext = w_in_avg - w_out_avg
                if abs(delta_w_ext) > 0.001:
                    ach_old = float(room.get("air_changes_h", 0.35))
                    # Dirección física del gradiente
                    ach_step = -self.lr * (mean_err_w / delta_w_ext) * 0.5
                    room["air_changes_h"] = round(clamp(ach_old + ach_step, 0.05, 3.0), 4)

                # 2. Ajuste de pérdidas de envolvente (wall_u) mediante balance térmico
                t_out_avg = sum(
                    float(w_row[1]) for w_row in self.cfg.get("weather", [])[:12]
                ) / max(1, min(12, len(self.cfg.get("weather", []))))
                delta_t_ext = float(self.cfg["initial_temperature"]) - t_out_avg

                if abs(delta_t_ext) > 2.0 and float(room.get("wall_area", 0.0)) > 0.0:
                    u_old = float(room.get("wall_u", 1.1))
                    # Si la habitación está más fría de lo predicho (mean_err_t < 0), pierde más calor -> subir U
                    u_step = -self.lr * (mean_err_t / delta_t_ext) * 0.4
                    room["wall_u"] = round(clamp(u_old + u_step, 0.15, 4.5), 4)

                # 3. Ajuste de amortiguamiento higroscópico (hygroscopic_buffer_factor)
                # Si la amplitud de oscilación real de humedad es menor que la predicha -> subir buffer
                rmse_w = sum(base_res[r_name]["abs_err_w"]) / len(base_res[r_name]["abs_err_w"])
                if rmse_w > 0.0005:
                    buf_old = float(
                        resolve_room_param(
                            room, self.cfg, "hygroscopic_buffer_factor",
                            self.cfg.get("hygroscopic_buffer_factor", 2.5)
                        )
                    )
                    # Si el error medio es cercano a cero pero el error absoluto es alto, falta amortiguamiento
                    if abs(mean_err_w) < 0.3 * rmse_w:
                        buf_new = clamp(buf_old * (1.0 + self.lr * 0.5), 1.0, 6.0)
                        room["hygroscopic_buffer_factor"] = round(buf_new, 3)

                report[r_name] = {
                    "rmse_t_c": round(sum(base_res[r_name]["abs_err_t"]) / len(base_res[r_name]["abs_err_t"]), 3),
                    "rmse_w_g_kg": round((rmse_w * 1000.0), 3),
                    "air_changes_h": room["air_changes_h"],
                    "wall_u": room["wall_u"],
                    "hygroscopic_buffer_factor": room.get("hygroscopic_buffer_factor")
                }

        return self.cfg, report

def load_observations_csv(path):
    """
    Lee un archivo CSV con mediciones reales por hora y estancia,
    incluyendo estado real de equipos, ocupación y clima exterior.
    """
    import csv
    observations = []
    with open(path, "r", encoding="utf-8-sig") as f:
        sample = f.read(2048)
        f.seek(0)
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(f, delimiter=delimiter)

        for row in reader:
            if not row or not row.get("room") or not row.get("tin") or not row.get("rh"):
                continue

            raw_h = str(row.get("hour", "0")).strip()
            if "T" in raw_h or ":" in raw_h:
                # Extrae la hora del día si viene en formato timestamp
                hour_val = int(raw_h.split("T")[-1].split(":")[0])
            else:
                hour_val = int(float(raw_h.replace(",", ".")))

            def parse_opt_float(key):
                val = str(row.get(key, "")).strip().replace(",", ".")
                return float(val) if val != "" else None

            def parse_opt_bool(key):
                val = str(row.get(key, "")).strip().lower()
                if val in ("1", "true", "si", "sí", "yes", "on"):
                    return True
                if val in ("0", "false", "no", "off"):
                    return False
                return None

            observations.append({
                "hour": hour_val,
                "room": str(row["room"]).strip(),
                "tin": float(str(row["tin"]).replace(",", ".")),
                "rh": float(str(row["rh"]).replace(",", ".")),
                "heater_on": parse_opt_bool("heater_on"),
                "heater_kw": parse_opt_float("heater_kw"),
                "dehum_on": parse_opt_bool("dehum_on"),
                "dehum_l_day": parse_opt_float("dehum_l_day"),
                "windows_open": parse_opt_bool("windows_open"),
                "window_airflow_m3_h": parse_opt_float("window_airflow_m3_h"),
                "people": parse_opt_float("people"),
                "tout": parse_opt_float("tout"),
                "rhout": parse_opt_float("rhout"),
                "solar": parse_opt_float("solar"),
                "wind": parse_opt_float("wind")
            })

    return observations


def _apply_hourly_overrides(sim_cfg, hour_idx, obs_at_hour):
    """
    Aplica a una copia de la configuración las condiciones reales medidas
    en esa hora (equipos encendidos/apagados, ventanas, ocupación y clima).
    """
    step_cfg = copy.deepcopy(sim_cfg)

    # 1. Actualizar clima exterior de esa hora si el usuario aportó datos reales
    if 0 <= hour_idx < len(step_cfg.get("weather", [])):
        w_row = list(step_cfg["weather"][hour_idx])
        for obs in obs_at_hour:
            if obs.get("tout") is not None:
                w_row[1] = obs["tout"]
            if obs.get("rhout") is not None:
                w_row[2] = obs["rhout"]
            if obs.get("solar") is not None:
                w_row[3] = obs["solar"]
            if obs.get("wind") is not None and len(w_row) > 4:
                w_row[4] = obs["wind"]
        step_cfg["weather"][hour_idx] = w_row

    # 2. Actualizar estado de equipos, ventanas y ocupación por estancia en esa hora
    obs_by_room = {o["room"]: o for o in obs_at_hour}
    for room in step_cfg.get("rooms", []):
        r_obs = obs_by_room.get(room["name"])
        if not r_obs:
            continue

        if r_obs.get("heater_on") is not None:
            room["heater_enabled"] = bool(r_obs["heater_on"])
            if room["heater_enabled"] and r_obs.get("heater_kw") is not None:
                room["heater_kw"] = float(r_obs["heater_kw"])
            elif room["heater_enabled"] and float(room.get("heater_kw", 0.0)) <= 0.0:
                room["heater_kw"] = float(step_cfg.get("heater_kw", 2.0))

        if r_obs.get("dehum_on") is not None:
            room["dehumidifier_enabled"] = bool(r_obs["dehum_on"])
            if room["dehumidifier_enabled"] and r_obs.get("dehum_l_day") is not None:
                room["dehumidifier_l_day"] = float(r_obs["dehum_l_day"])

        if r_obs.get("windows_open") is not None:
            room["windows_open"] = bool(r_obs["windows_open"])
        if r_obs.get("window_airflow_m3_h") is not None:
            room["window_airflow_m3_h"] = float(r_obs["window_airflow_m3_h"])

        if r_obs.get("people") is not None:
            room["people"] = int(round(r_obs["people"]))
            # Fuerza ocupación activa durante esa hora observada
            step_cfg["occupancy_start"] = 0
            step_cfg["occupancy_end"] = 23

    return step_cfg


def simulate_with_assimilation(config, observations=None, selected_room=None,
                               hours=24, substep_minutes=5, auto_calibrate=True):
    """
    Ejecuta la simulación horaria conectada al motor de asimilación:
    - Aplica en cada hora el estado real registrado de calefacción,
      deshumidificador, ventanas, ocupación y clima exterior.
    - Contrasta la predicción del modelo 2N-Hygro con la lectura real (T, HR)
      y reajusta suavemente los parámetros físicos de cada estancia.
    - Actualiza el estado (T_aire, T_masa, w) con la lectura real para las
      horas siguientes.
    """
    if not observations:
        return simulate(
            config,
            selected_room=selected_room,
            hours=hours,
            substep_minutes=substep_minutes
        )

    working_cfg = copy.deepcopy(config)
    validate_config(working_cfg)

    working_cfg["pressure_pa"] = resolve_pressure_pa(working_cfg)
    working_cfg["weather"] = align_weather_midpoint(working_cfg["weather"])

    psych = Psychrometrics()
    pressure = float(working_cfg["pressure_pa"])
    lr = 0.05  # Tasa de aprendizaje online por hora observada

    # Agrupar observaciones por índice horario
    obs_by_hour = {}
    for obs in observations:
        h = int(obs["hour"])
        obs_by_hour.setdefault(h, []).append(obs)

    # Inicializar estados de las estancias
    rooms_map = {r["name"]: r for r in working_cfg["rooms"]}
    states = {
        r["name"]: create_room_state(r, working_cfg, psych)
        for r in working_cfg["rooms"]
    }

    # Si hay observación en hora 0, fijar estado inicial exacto
    if 0 in obs_by_hour:
        for obs in obs_by_hour[0]:
            r_name = obs["room"]
            if r_name in states:
                t_m = float(obs["tin"])
                w_m = psych.humidity_ratio(t_m, float(obs["rh"]), pressure)
                states[r_name]["temperature"] = t_m
                states[r_name]["mass_temperature"] = t_m
                states[r_name]["w"] = w_m
                update_room_thermal_properties(
                    rooms_map[r_name], states[r_name], pressure
                )

    hourly_records = {name: [] for name in states}
    calibration_log = []

    substeps = max(1, int(round(60.0 / float(substep_minutes))))
    dt_s = 3600.0 / substeps

    for h in range(hours):
        obs_this_hour = obs_by_hour.get(h, [])
        step_cfg = _apply_hourly_overrides(working_cfg, h, obs_this_hour)
        step_rooms = {r["name"]: r for r in step_cfg["rooms"]}

        w_row = step_cfg["weather"][h % len(step_cfg["weather"])]
        weather = {
            "hour": int(w_row[0]),
            "temperature": float(w_row[1]),
            "rh": float(w_row[2]),
            "solar": float(w_row[3]),
            "wind_speed": float(w_row[4]) if len(w_row) > 4 else 0.0,
            "wind_direction": float(w_row[5]) if len(w_row) > 5 else 0.0,
            "dni": float(w_row[6]) if len(w_row) > 6 and w_row[6] is not None else None,
            "dhi": float(w_row[7]) if len(w_row) > 7 and w_row[7] is not None else None
        }
        w_out = psych.humidity_ratio(
            weather["temperature"], weather["rh"], pressure
        )

        # Reinicio de contadores horarios
        for st in states.values():
            st["condensate_hour_kg"] = 0.0
            st["glass_condensate_hour_kg"] = 0.0
            st["_hour_base"] = {
                "dehumidified_kg": st["dehumidified_kg"],
                "dehumidifier_kwh": st["dehumidifier_kwh"],
                "heater_kwh": st["heater_kwh"],
                "heater_kwh_th": st["heater_kwh_th"],
                "heater_butane_kg": st["heater_butane_kg"],
                "ventilation_m3": st["ventilation_m3"],
                "ventilation_minutes": st["ventilation_minutes"],
                "dehumidifier_minutes": st["dehumidifier_minutes"],
                "heater_minutes": st["heater_minutes"]
            }

        hour_data = {
            name: {
                "ua": 0.0,
                "solar_w": 0.0,
                "people": 0,
                "temperature_sum": 0.0,
                "mass_temperature_sum": 0.0,
                "humidity_ratio_sum": 0.0,
                "samples": 0
            }
            for name in states
        }

        # Avance físico de 1 hora en subpasos
        for _ in range(substeps):
            for name, r_def in step_rooms.items():
                states[name]["_window_airflow"] = window_airflow(
                    r_def, weather, t_indoor=states[name]["temperature"]
                )

            exchange_air_between_rooms(
                step_rooms,
                states,
                step_cfg.get("connections", []),
                pressure,
                dt_s
            )

            for name, r_def in step_rooms.items():
                sub_info = simulate_room_substep(
                    r_def, states[name], step_cfg, weather, psych, h, dt_s
                )
                hour_data[name]["ua"] += sub_info["ua"] / substeps
                hour_data[name]["solar_w"] += sub_info["solar_w"] / substeps
                hour_data[name]["people"] = sub_info["people"]
                hour_data[name]["temperature_sum"] += states[name]["temperature"]
                hour_data[name]["mass_temperature_sum"] += states[name].get(
                    "mass_temperature", states[name]["temperature"]
                )
                hour_data[name]["humidity_ratio_sum"] += states[name]["w"]
                hour_data[name]["samples"] += 1

        # Asimilación y reajuste al final de la hora si existe medición en h + 1
        next_obs_list = obs_by_hour.get(h + 1, [])
        if auto_calibrate and next_obs_list:
            for obs in next_obs_list:
                r_name = obs["room"]
                if r_name not in states:
                    continue

                st = states[r_name]
                real_room = rooms_map[r_name]

                t_pred = float(st["temperature"])
                w_pred = float(st["w"])

                t_meas = float(obs["tin"])
                w_meas = psych.humidity_ratio(
                    t_meas, float(obs["rh"]), pressure
                )

                err_t = t_meas - t_pred
                err_w = w_meas - w_pred

                # Salvaguarda contra eventos extremos no registrados
                if abs(err_t) <= 3.0 and abs(err_w) <= 0.004:
                    # 1. Ajuste de infiltración base (ACH)
                    delta_w_ext = w_pred - w_out
                    if abs(delta_w_ext) > 0.0008:
                        ach_old = float(real_room.get("air_changes_h", 0.35))
                        ach_new = clamp(
                            ach_old - lr * (err_w / delta_w_ext) * 0.4,
                            0.05,
                            3.0
                        )
                        real_room["air_changes_h"] = round(ach_new, 4)

                    # 2. Ajuste de transmitancia de muros (wall_u)
                    delta_t_ext = t_pred - weather["temperature"]
                    if (
                        abs(delta_t_ext) > 2.0
                        and float(real_room.get("wall_area", 0.0)) > 0.0
                    ):
                        u_old = float(real_room.get("wall_u", 1.1))
                        u_new = clamp(
                            u_old - lr * (err_t / delta_t_ext) * 0.35,
                            0.15,
                            4.5
                        )
                        real_room["wall_u"] = round(u_new, 4)

                    # 3. Ajuste de amortiguamiento higroscópico
                    if abs(err_w) > 0.0004:
                        buf_old = float(
                            resolve_room_param(
                                real_room,
                                working_cfg,
                                "hygroscopic_buffer_factor",
                                working_cfg.get("hygroscopic_buffer_factor", 2.5)
                            )
                        )
                        w_mean_h = (
                            hour_data[r_name]["humidity_ratio_sum"] / substeps
                        )
                        dw_pred = w_pred - w_mean_h
                        if dw_pred * err_w < 0:
                            buf_new = clamp(
                                buf_old * (1.0 + lr * 0.4), 1.0, 6.0
                            )
                            real_room["hygroscopic_buffer_factor"] = round(
                                buf_new, 3
                            )

                    calibration_log.append({
                        "hour": h + 1,
                        "room": r_name,
                        "err_t": round(err_t, 2),
                        "err_w_g_kg": round(err_w * 1000.0, 2),
                        "ach": real_room["air_changes_h"],
                        "wall_u": real_room["wall_u"],
                        "buffer": real_room.get("hygroscopic_buffer_factor")
                    })

                # Asimilación de estado (Aire, Masa térmica y Humedad)
                st["temperature"] = t_meas
                st["mass_temperature"] = (
                    float(st["mass_temperature"]) + 0.25 * err_t
                )
                st["w"] = w_meas
                update_room_thermal_properties(real_room, st, pressure)

        # Guardar resultados horarios de la estancia
        for name, r_def in step_rooms.items():
            hourly_records[name].append(
                room_hour_result(
                    r_def,
                    states[name],
                    step_cfg,
                    psych,
                    weather,
                    h,
                    hour_data[name]
                )
            )

    # Construir estructura de salida compatible con toda la aplicación
    base_view = simulate(
        working_cfg,
        selected_room=None,
        hours=hours,
        substep_minutes=substep_minutes
    )
    base_view["rooms"] = hourly_records
    base_view["calibrated_config"] = working_cfg
    base_view["calibration_log"] = calibration_log
    return select_simulation_view(base_view, selected_room)

# ---------------------------------------------------------------------------
# INTERFAZ GRAFICA
# ---------------------------------------------------------------------------

class ToolTip:
    """Globo descriptivo posicionado exactamente bajo el cursor del ratón."""

    def __init__(self, widget, text, delay_ms=550):
        import sys
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.after_id = None
        self.popup = None
        self._last_x = 0
        self._last_y = 0

        if sys.platform != "win32" and sys.platform != "darwin":
            return

        widget.bind("<Enter>", self._on_enter, add="+")
        widget.bind("<Motion>", self._on_motion, add="+")
        widget.bind("<Leave>", self._hide, add="+")
        widget.bind("<ButtonPress>", self._hide, add="+")

    def _on_enter(self, event):
        self._last_x = event.x_root
        self._last_y = event.y_root
        self._schedule()

    def _on_motion(self, event):
        self._last_x = event.x_root
        self._last_y = event.y_root

    def _schedule(self):
        self._cancel_schedule()
        self.after_id = self.widget.after(self.delay_ms, self._show)

    def _cancel_schedule(self):
        if self.after_id is not None:
            try:
                self.widget.after_cancel(self.after_id)
            except Exception:
                pass
            self.after_id = None

    def _show(self):
        self.after_id = None
        if self.popup is not None or not self.text:
            return

        self.popup = tk.Toplevel(self.widget)
        self.popup.wm_overrideredirect(True)
        lbl = ttk.Label(
            self.popup, text=self.text, justify="left",
            wraplength=320, padding=8, relief="solid"
        )
        lbl.pack()
        self.popup.update_idletasks()

        x = self._last_x + 12
        y = self._last_y + 18

         # Evita que el globo se corte si el ratón está muy cerca del borde derecho o inferior
        screen_w = self.widget.winfo_screenwidth()
        screen_h = self.widget.winfo_screenheight()
        tip_w = self.popup.winfo_reqwidth()
        tip_h = self.popup.winfo_reqheight()

        if x + tip_w > screen_w - 8:
            x = max(8, screen_w - tip_w - 8)
        if y + tip_h > screen_h - 8:
            y = max(8, self._last_y - tip_h - 10)

        self.popup.wm_geometry("+%d+%d" % (x, y))

    def _hide(self, event=None):
        self._cancel_schedule()
        if self.popup is not None:
            self.popup.destroy()
            self.popup = None

class App:
    """
    Interfaz gráfica del simulador higrotérmico.

    La interfaz permite:
    - Configurar las condiciones generales de simulación.
    - Gestionar las propiedades térmicas de las estancias.
    - Configurar ventanas abiertas y su superficie efectiva.
    - Configurar las conexiones entre estancias.
    - Editar el perfil meteorológico exterior, incluido el viento.
    - Simular una estancia o la vivienda completa.
    - Consultar resultados, gráficas y exportarlos a CSV.
    """

    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1200x850")
        self.root.minsize(700, 600)

        self.cfg = load_config()
        self.last_simulation = None
        self.full_simulation = None
        self._simulation_valid = False
        self._simulation_cache_signature = None
        self._suspend_invalidation = False

        self._build_ui()
        # Ajustar la ventana al escritorio de Windows.
        self._ajustar_ventana_windows()
        self._refresh_all()
        
        self.observations = []
    # -----------------------------------------------------------------------
    # CONSTRUCCION GENERAL
    # -----------------------------------------------------------------------

    def _build_ui(self):
        style = ttk.Style(self.root)
        # CONFIGURACION DE FUENTES Y ALTURA DE FILAS
        style.configure(
            "Treeview",
            font=("Segoe UI", 8),
            rowheight=42
        )

        style.configure(
            "Treeview.Heading",
            font=("Segoe UI", 8, "bold"),
            padding=(4, 6)
        )

        style.configure(
            "Vertical.TScrollbar",
            arrowsize=16
        )

        style.configure(
            "Horizontal.TScrollbar",
            arrowsize=16
        )

        self.nb = ttk.Notebook(self.root)
        self.nb.pack(
            fill="both",
            expand=True,
            padx=8,
            pady=8
        )

        self.tab_sim = ttk.Frame(self.nb)
        self.tab_general = ttk.Frame(self.nb)
        self.tab_rooms = ttk.Frame(self.nb)
        self.tab_connections = ttk.Frame(self.nb)
        self.tab_weather = ttk.Frame(self.nb)

        self.nb.add(self.tab_sim, text="Simulación")
        self.nb.add(self.tab_general, text="Configuración general")
        self.nb.add(self.tab_rooms, text="Estancias")
        self.nb.add(self.tab_connections, text="Conexiones")
        self.nb.add(self.tab_weather, text="Perfil exterior")

        self._build_sim_tab()
        self._build_general_tab()
        self._build_rooms_tab()
        self._build_connections_tab()
        self._build_weather_tab()

    def _ajustar_ventana_windows(self):
        import sys
        import ctypes
        from ctypes import wintypes

        # No modificar la geometría de Android u otros sistemas.
        if sys.platform != "win32":
            return

        self.root.update_idletasks()

        # Obtener el área de trabajo, excluida la barra de tareas.
        rect = wintypes.RECT()

        SPI_GETWORKAREA = 48

        if not ctypes.windll.user32.SystemParametersInfoW(
            SPI_GETWORKAREA,
            0,
            ctypes.byref(rect),
            0
        ):
            return

        ancho_disponible = rect.right - rect.left
        alto_disponible = rect.bottom - rect.top

        # Ventana relativamente estrecha y completamente visible.
        ancho = min(600, ancho_disponible - 40)
        alto = min(650, alto_disponible - 60)

        x = rect.left + max(0, (ancho_disponible - ancho) // 2)
        y = rect.top + max(0, (alto_disponible - alto) // 2)

        self.root.geometry(
            "{}x{}+{}+{}".format(ancho, alto, x, y)
        )
    # -----------------------------------------------------------------------
    # UTILIDADES DE INTERFAZ
    # -----------------------------------------------------------------------

    @staticmethod
    def _to_float(value):
        return float(str(value).replace(",", ".").strip())

    @staticmethod
    def _to_int(value):
        return int(float(str(value).replace(",", ".").strip()))

    @staticmethod
    def _format(value, decimals=2):
        try:
            return ("%%.%df" % decimals) % float(value)
        except (TypeError, ValueError):
            return str(value)

    def _normalise_config(self):
        """
        Normaliza la configuración y establece los indicadores
        de disponibilidad de equipos en cada estancia.

        Las configuraciones anteriores que no contienen estos
        indicadores se interpretan como estancias sin equipos.
        """

        if "normalize_config" in globals():
            self.cfg = normalize_config(self.cfg)

        for room in self.cfg.get("rooms", []):

            room.setdefault(
                "heater_enabled",
                False
            )

            room.setdefault(
                "dehumidifier_enabled",
                False
            )

    def _refresh_all(self):
        self._normalise_config()
        self._refresh_rooms()
        self._refresh_connections()
        self._refresh_weather()

    # -----------------------------------------------------------------------
    # PESTAÑA GENERAL
    # -----------------------------------------------------------------------

    def _build_general_tab(self):
        frame = self.tab_general

        # Contenedor desplazable para evitar que los grupos queden
        # fuera de la zona visible en pantallas pequeñas.
        container = ttk.Frame(frame)
        container.pack(fill="both", expand=True, padx=8, pady=8)

        canvas = tk.Canvas(
            container,
            highlightthickness=0
        )

        scroll = tk.Scrollbar(
            container,
            orient="vertical",
            command=canvas.yview,
            width=16
        )

        inner = ttk.Frame(canvas)

        window_id = canvas.create_window(
            (0, 0),
            window=inner,
            anchor="nw"
        )

        canvas.configure(yscrollcommand=scroll.set)

        inner.bind(
            "<Configure>",
            lambda event: canvas.configure(
                scrollregion=canvas.bbox("all")
            )
        )

        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                window_id,
                width=event.width
            )
        )

        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")


        self.general_vars = {}
        self.general_bool_vars = {}

        self.general_thermal_profile_var = tk.StringVar()

        # --------------------------------------------------------------
        # CONSTRUCTOR DE GRUPOS
        # --------------------------------------------------------------

        def add_group(title, fields):

            group = ttk.LabelFrame(
                inner,
                text=title
            )

            group.pack(
                fill="x",
                expand=True,
                padx=5,
                pady=5
            )

            group.grid_columnconfigure(
                0,
                weight=1
            )

            group.grid_columnconfigure(
                1,
                minsize=150
            )

            for row, (key, label_text, kind) in enumerate(fields):

                label = ttk.Label(
                    group,
                    text=label_text,
                    justify="left",
                    anchor="w"
                )

                label.grid(
                    row=row,
                    column=0,
                    sticky="ew",
                    padx=8,
                    pady=5
                )

                ToolTip(
                    label,
                    PARAMETER_TIPS.get(
                        key,
                        label_text
                    )
                )

                if kind == "bool":

                    var = tk.BooleanVar(
                        value=bool(
                            self.cfg.get(key, False)
                        )
                    )

                    self.general_bool_vars[key] = var

                    control = ttk.Checkbutton(
                        group,
                        variable=var
                    )

                    control.grid(
                        row=row,
                        column=1,
                        sticky="e",
                        padx=10,
                        pady=5
                    )

                    var.trace_add(
                        "write",
                        self._invalidate_simulation
                    )

                else:

                    if kind == "choice":

                        var = tk.StringVar(
                            value=str(
                                self.cfg.get(key, "")
                            )
                        )

                        values = (
                            "butane",
                            "electric",
                            "heat_pump"
                        )

                        control = ttk.Combobox(
                            group,
                            textvariable=var,
                            values=values,
                            state="readonly",
                            width=18
                        )

                    else:

                        value = self.cfg.get(key, "")

                        var = tk.StringVar(
                            value="" if value is None
                            else str(value)
                        )

                        control = ttk.Entry(
                            group,
                            textvariable=var,
                            width=18
                        )

                    self.general_vars[key] = var

                    control.grid(
                        row=row,
                        column=1,
                        sticky="e",
                        padx=8,
                        pady=5
                    )

                    var.trace_add(
                        "write",
                        self._invalidate_simulation
                    )

            # Ajusta automáticamente el ancho de las etiquetas.
            def resize_labels(event):
                available = max(
                    90,
                    event.width - 175
                )

                for child in group.winfo_children():

                    if isinstance(child, ttk.Label):
                        child.configure(
                            wraplength=available
                        )

            group.bind(
                "<Configure>",
                resize_labels
            )

            return group

        # --------------------------------------------------------------
        # CONDICIONES PSICROMÉTRICAS
        # --------------------------------------------------------------

        add_group(
            "Condiciones iniciales y consignas",
            [
                ("pressure_pa", "Presión atmosférica (Pa)", "float"),
                ("initial_temperature", "Temperatura inicial (°C)", "float"),
                ("initial_rh", "Humedad relativa inicial (%)", "float"),
                ("target_temperature", "Consigna de temperatura (°C)", "float"),
                ("target_rh", "Consigna de humedad relativa (%)", "float")
            ]
        )

        # --------------------------------------------------------------
        # OCUPACIÓN Y GANANCIAS
        # --------------------------------------------------------------

        add_group(
            "Ocupación y ganancias internas",
            [
                ("occupancy_start", "Hora de inicio de ocupación", "float"),
                ("occupancy_end", "Hora de fin de ocupación", "float"),
                ("moisture_per_person_g_h", "Humedad generada por persona (g/h)", "float"),
                ("sensible_gain_per_person_w", "Ganancia sensible por persona (W)", "float"),
                ("internal_gain_w", "Aporte térmico medio de equipos y aparatos (W)", "float")
            ]
        )

        # --------------------------------------------------------------
        # VENTILACIÓN
        # --------------------------------------------------------------

        add_group(
            "Ventilación",
            [
                ("ventilation_max_ach", "ACH máximo total", "float"),
                ("ventilation_control", "Habilitar ventilación automática por humedad", "bool")
            ]
        )

        # --------------------------------------------------------------
        # VALORES PREDETERMINADOS DE ESTANCIAS
        # --------------------------------------------------------------

        add_group(
            "Valores predeterminados para nuevas estancias",
            [
                ("air_changes_h", "Renovaciones base (1/h)", "float"),
                ("thermal_mass_j_m2k", "Inercia térmica efectiva (J/m²K)", "float")
            ]
        )

        # --------------------------------------------------------------
        # NIVEL DE INERCIA TÉRMICA
        # --------------------------------------------------------------
        # Perfil de inercia térmica predeterminado (General)
        prof_frame = ttk.Frame(inner)
        prof_frame.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Label(prof_frame, text="Perfil de inercia predeterminado:").pack(side="left")
        self.general_thermal_profile_var = tk.StringVar(value="Personalizada")
        gen_combo = ttk.Combobox(
            prof_frame,
            textvariable=self.general_thermal_profile_var,
            values=list(THERMAL_MASS_PRESETS.keys()) + ["Personalizada"],
            state="readonly",
            width=20
        )
        gen_combo.pack(side="right")
        gen_combo.bind("<<ComboboxSelected>>", self._on_general_thermal_profile)

        # --------------------------------------------------------------
        # LOCALIZACIÓN
        # --------------------------------------------------------------

        add_group(
            "Localización de la vivienda",
            [
                ("latitude_deg", "Latitud (grados decimales)", "float"),
                ("longitude_deg", "Longitud (grados decimales)", "float"),
                ("altitude_m", "Altitud sobre el nivel del mar (m)", "float")
            ]
        )

        # --------------------------------------------------------------
        # RADIACIÓN SOLAR, INERCIA HIGROSCÓPICA
        # --------------------------------------------------------------

        add_group(
            "Modelo de aportación solar",
            [
                ("solar_enabled", "Habilitar ganancias solares", "bool"),
                ("solar_factor", "Factor solar del acristalamiento g", "float"),
                ("solar_glazing_area_factor", "Fracción acristalada del hueco", "float"),
                ("solar_shading_factor", "Factor global de sombra", "float"),
                ("solar_ground_reflectance", "Reflectancia del terreno", "float")
            ]
        )

        add_group(
            "Fecha de referencia",
            [
                ("solar_date", "Fecha manual para perfiles meteorológicos antiguos (AAAA-MM-DD)", "text")
            ]
        )

        add_group(
            "Inercia higroscópica y acoplamiento interno (Respaldo global)",
            [
                ("hygroscopic_buffer_factor", "Factor de amortiguamiento higroscópico (>= 1.0)", "float"),
                ("internal_coupling_w_m2k", "Coeficiente convectivo-radiativo interior (W/m²K)", "float"),
                ("solar_mass_fraction", "Fracción solar absorbida por la masa (0-1)", "float")
            ]
        )

        ttk.Label(
            inner,
            text=(
                "Los parámetros globales de equipos son valores de referencia. "
                "La disponibilidad efectiva de calefacción y deshumidificación "
                "se establece por separado en cada estancia."
            ),
            wraplength=700,
            justify="left"
        ).pack(
            anchor="w",
            padx=10,
            pady=12
        )

    def _on_general_thermal_profile(self, event=None):
        profile = self.general_thermal_profile_var.get()

        if profile in THERMAL_MASS_PRESETS:
            self.general_vars["thermal_mass_j_m2k"].set(
                str(THERMAL_MASS_PRESETS[profile])
            )

    # -----------------------------------------------------------------------
    # PESTAÑA DE SIMULACION
    # -----------------------------------------------------------------------

    def _build_sim_tab(self):
        frame = self.tab_sim

        # ------------------------------------------------------------------
        # SELECCIÓN DEL ÁMBITO DE SIMULACIÓN
        # ------------------------------------------------------------------

        top = ttk.LabelFrame(frame, text="Ámbito de simulación")
        top.pack(fill="x", padx=8, pady=6)

        ttk.Label(top, text="Estancia a simular").pack(side="left", padx=8, pady=8)

        self.room_choice = tk.StringVar(value="TODA LA VIVIENDA")
        self.room_combo = ttk.Combobox(
            top, textvariable=self.room_choice, width=28, state="readonly"
        )
        self.room_combo.pack(side="left", padx=8, pady=8)
        self.room_combo.bind("<<ComboboxSelected>>", self._on_room_choice_changed)

        ttk.Label(
            top,
            text="Los parámetros generales se configuran en la pestaña correspondiente."
        ).pack(side="left", padx=12, pady=8)

        # ------------------------------------------------------------------
        # BOTONERA
        # ------------------------------------------------------------------

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", padx=8, pady=5)

        # Botón clásico tk.Button para poder cambiar su color de fondo al modificar parámetros
        self.btn_simulate = tk.Button(
            buttons,
            text="Simular 24 h",
            command=self._run,
            bg="#2e7d32",
            fg="white",
            activebackground="#1b5e20",
            activeforeground="white",
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=3
        )
        self.btn_simulate.pack(side="left", padx=4)

        ttk.Button(
            buttons, text="Calibrar con CSV real", command=self._calibrate_from_csv
        ).pack(side="left", padx=4)

        ttk.Button(
            buttons, text="Guardar configuración", command=self._save
        ).pack(side="left", padx=4)

        ttk.Button(
            buttons, text="Cargar configuración", command=self._load
        ).pack(side="left", padx=4)

        ttk.Button(
            buttons, text="Exportar resultados CSV", command=self._export_csv
        ).pack(side="left", padx=4)

        # ------------------------------------------------------------------
        # RESULTADOS TEXTUALES
        # ------------------------------------------------------------------

        result_frame = ttk.LabelFrame(frame, text="Resultados")
        result_frame.pack(fill="both", expand=True, padx=8, pady=5)

        self.summary = tk.Text(
            result_frame, height=12, width=140, wrap="none", font=("Consolas", 9)
        )

        # Barra vertical.
        scroll_y = tk.Scrollbar(
            result_frame, orient="vertical", command=self.summary.yview, width=16
        )

        # Barra horizontal.
        scroll_x = tk.Scrollbar(
            result_frame, orient="horizontal", command=self.summary.xview, width=16
        )
        self.summary.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.summary.grid(row=0, column=0, sticky="nsew", padx=(4, 0), pady=(4, 0))
        scroll_y.grid(row=0, column=1, sticky="ns", padx=(0, 4), pady=(4, 0))
        scroll_x.grid(row=1, column=0, sticky="ew", padx=4, pady=(0, 4))

        result_frame.grid_rowconfigure(0, weight=1)
        result_frame.grid_columnconfigure(0, weight=1)

        self.summary.insert("end", "Configura los parámetros y pulsa «Simular 24 h».\n")

        # ------------------------------------------------------------------
        # GRÁFICAS
        # ------------------------------------------------------------------

        self.plot_frame = ttk.Frame(frame)
        self.plot_frame.pack(fill="both", expand=True, padx=8, pady=5)

    # -----------------------------------------------------------------------
    # PESTAÑA DE ESTANCIAS
    # -----------------------------------------------------------------------
    def _build_rooms_tab(self):
        frame = self.tab_rooms

        # ------------------------------------------------------------------
        # NAVEGACIÓN ENTRE ESTANCIAS
        # ------------------------------------------------------------------

        nav = ttk.Frame(frame)
        nav.pack(fill="x", padx=8, pady=6)

        ttk.Button(
            nav,
            text="◀ Anterior",
            command=self._prev_room
        ).pack(side="left", padx=4)

        self.room_label_var = tk.StringVar(value="")
        self.room_label_var.trace_add(
            "write",
            self._invalidate_simulation
        )

        ttk.Label(
            nav,
            textvariable=self.room_label_var
        ).pack(side="left", padx=20)

        ttk.Button(
            nav,
            text="Siguiente ▶",
            command=self._next_room
        ).pack(side="left", padx=4)

        # ------------------------------------------------------------------
        # FORMULARIO DESPLAZABLE
        # ------------------------------------------------------------------

        form_container = ttk.Frame(frame)
        form_container.pack(
            fill="both",
            expand=True,
            padx=8,
            pady=6
        )

        canvas = tk.Canvas(
            form_container,
            highlightthickness=0
        )

        scroll = ttk.Scrollbar(
            form_container,
            orient="vertical",
            command=canvas.yview
        )

        inner = ttk.Frame(canvas)

        window_id = canvas.create_window(
            (0, 0),
            window=inner,
            anchor="nw"
        )

        canvas.configure(yscrollcommand=scroll.set)

        inner.bind(
            "<Configure>",
            lambda event: canvas.configure(
                scrollregion=canvas.bbox("all")
            )
        )

        canvas.bind(
            "<Configure>",
            lambda event: canvas.itemconfigure(
                window_id,
                width=event.width
            )
        )

        canvas.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self._room_form_inner = inner

        # ------------------------------------------------------------------
        # PARÁMETROS DE LA ESTANCIA
        # ------------------------------------------------------------------

        self._room_form_fields = [
            ("Nombre", "name", str),
            ("Altura (m)", "height", float),
            ("Superficie suelo (m²)", "floor_area", float),

            ("Muros exteriores (m²)", "wall_area", float),

            ("Cubierta exterior (m²)", "roof_area", float),

            ("Suelo expuesto (m²)", "floor_exposed_area", float),

            ("Renovaciones base (1/h)", "air_changes_h", float),
            ("Masa térmica (J/m²K)", "thermal_mass_j_m2k", float),

            ("Personas habituales", "people", int),
            ("Ganancia interna (W)", "internal_gain_w", float),

            ("Deshumidificador (L/día)", "dehumidifier_l_day", float),
            ("Potencia deshumidificador (kW)", "dehumidifier_power_kw", float),

            ("Calefacción (kW térmicos)", "heater_kw", float),

            ("Fracción apertura ventana (0-1)", "window_open_ratio", float),
            ("Altura apertura ventana (m)", "window_open_height", float),
            ("Coeficiente descarga ventana", "window_discharge_coefficient", float)
        ]

        self.room_form_vars = {}

        for i, (label, key, _typ) in enumerate(
            self._room_form_fields
        ):

            ttk.Label(
                inner,
                text=label
            ).grid(
                row=i,
                column=0,
                sticky="w",
                padx=8,
                pady=3
            )

            var = tk.StringVar()
            self.room_form_vars[key] = var
            self.room_form_vars[key].trace_add(
                "write",
                self._invalidate_simulation
            )

            ttk.Entry(
                inner,
                textvariable=var,
                width=24
            ).grid(
                row=i,
                column=1,
                padx=8,
                pady=3
            )

        # --------------------------------------------------------------
        # COMPOSICIONES CONSTRUCTIVAS Y TRANSMITANCIAS
        # --------------------------------------------------------------

        self.room_u_vars = {}
        self.room_u_profile_vars = {}

        u_labels = {
            "window_u": "Composición de ventanas - U (W/m²K)",
            "wall_u": "Composición de muros - U (W/m²K)",
            "roof_u": "Composición de cubierta - U (W/m²K)",
            "floor_u": "Composición de suelo expuesto - U (W/m²K)"
        }

        row = len(self._room_form_fields)

        for key, label_text in u_labels.items():

            label = ttk.Label(
                inner,
                text=label_text
            )

            label.grid(
                row=row,
                column=0,
                sticky="w",
                padx=8,
                pady=4
            )

            ToolTip(
                label,
                "Selecciona una composición constructiva de referencia. "
                "El valor U se rellena automáticamente. La opción "
                "Personalizado permite introducir una transmitancia propia."
            )

            self.room_u_profile_vars[key] = tk.StringVar(
                value="Personalizado"
            )

            self.room_u_vars[key] = tk.StringVar(
                value=str(self.cfg.get(key, 1.0))
            )
            self.room_u_vars[key].trace_add(
                "write",
                self._invalidate_simulation
            )

            control_frame = ttk.Frame(inner)

            control_frame.grid(
                row=row,
                column=1,
                sticky="ew",
                padx=8,
                pady=4
            )

            combo = ttk.Combobox(
                control_frame,
                textvariable=self.room_u_profile_vars[key],
                values=(
                    list(U_VALUE_PRESETS[key].keys())
                    + ["Personalizado"]
                ),
                state="readonly",
                width=29
            )

            combo.pack(
                side="left",
                fill="x",
                expand=True
            )

            combo.bind(
                "<<ComboboxSelected>>",
                lambda event, k=key: self._on_room_u_profile_changed(k)
            )

            ttk.Entry(
                control_frame,
                textvariable=self.room_u_vars[key],
                width=10
            ).pack(
                side="right",
                padx=(6, 0)
            )

            ToolTip(
                combo,
                "Composición constructiva de referencia. "
                "El valor numérico asociado es orientativo."
            )

            row += 1

        # --------------------------------------------------------------
        # NIVEL DE INERCIA TÉRMICA
        # --------------------------------------------------------------
        ttk.Label(
            inner,
            text="Nivel de inercia térmica"
        ).grid(row=row, column=0, sticky="w", padx=8, pady=4)

        self.room_thermal_profile_var = tk.StringVar(value="Personalizada")
        self.room_thermal_profile_var.trace_add("write", self._invalidate_simulation)

        self.room_thermal_profile_combo = ttk.Combobox(
            inner,
            textvariable=self.room_thermal_profile_var,
            values=list(THERMAL_MASS_PRESETS.keys()) + ["Personalizada"],
            state="readonly",
            width=22
        )
        self.room_thermal_profile_combo.grid(row=row, column=1, sticky="w", padx=8, pady=4)
        self.room_thermal_profile_combo.bind(
            "<<ComboboxSelected>>",
            self._on_room_thermal_profile_changed
        )
        row += 1

        # --------------------------------------------------------------
        # ACABADO INTERIOR Y PARÁMETROS 2N-HYGRO DE LA ESTANCIA
        # --------------------------------------------------------------
        finish_frame = ttk.LabelFrame(
            inner,
            text="Acabado interior, amortiguamiento higroscópico y reparto solar"
        )
        finish_frame.grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=8)

        ttk.Label(finish_frame, text="Perfil de acabado / mobiliario").grid(
            row=0, column=0, sticky="w", padx=8, pady=4
        )
        self.room_finish_profile_var = tk.StringVar(value="Personalizado")
        self.room_finish_combo = ttk.Combobox(
            finish_frame,
            textvariable=self.room_finish_profile_var,
            values=list(ROOM_FINISH_PRESETS.keys()) + ["Personalizado"],
            state="readonly",
            width=42
        )
        self.room_finish_combo.grid(row=0, column=1, sticky="w", padx=8, pady=4)
        self.room_finish_combo.bind(
            "<<ComboboxSelected>>",
            self._on_room_finish_profile_changed
        )

        self.room_hygro_buffer_var = tk.StringVar(value="")
        self.room_coupling_h_var = tk.StringVar(value="")
        self.room_solar_mass_frac_var = tk.StringVar(value="")

        for idx_f, (lbl_f, var_f) in enumerate([
            ("Factor amortiguamiento higroscópico (>= 1.0, vacío = global)", self.room_hygro_buffer_var),
            ("Acoplamiento aire-masa h_int (W/m²K, vacío = global)", self.room_coupling_h_var),
            ("Fracción solar directa a masa (0-1, vacío = global)", self.room_solar_mass_frac_var)
        ], start=1):
            ttk.Label(finish_frame, text=lbl_f).grid(
                row=idx_f, column=0, sticky="w", padx=8, pady=3
            )
            var_f.trace_add("write", self._invalidate_simulation)
            ttk.Entry(finish_frame, textvariable=var_f, width=18).grid(
                row=idx_f, column=1, sticky="w", padx=8, pady=3
            )
        row += 1

        # --------------------------------------------------------------
        # VENTANAS Y ORIENTACIÓN
        # --------------------------------------------------------------
        self.room_window_groups = []
        self.room_window_area_var = tk.StringVar(
            value="Superficie total de huecos: 0.00 m²"
        )

        window_frame = ttk.LabelFrame(inner, text="Ventanas y orientación")
        window_frame.grid(
            row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=8
        )

        ttk.Label(
            window_frame, textvariable=self.room_window_area_var
        ).pack(anchor="w", padx=8, pady=(6, 2))

        win_cols = ("orientation", "area", "g", "shade")
        self.win_groups_tree = ttk.Treeview(
            window_frame, columns=win_cols, show="headings", height=4
        )
        for col_w, title_w, width_w in [
            ("orientation", "Orientación", 100),
            ("area", "Superficie (m²)", 120),
            ("g", "Factor g", 95),
            ("shade", "Sombra", 95)
        ]:
            self.win_groups_tree.heading(col_w, text=title_w)
            self.win_groups_tree.column(col_w, width=width_w, anchor="center")

        self.win_groups_tree.pack(fill="x", padx=8, pady=4)
        self.win_groups_tree.bind(
            "<<TreeviewSelect>>", self._on_win_group_selected
        )

        # Formulario en línea para editar/añadir grupo sin abrir Toplevel
        win_edit_row = ttk.Frame(window_frame)
        win_edit_row.pack(fill="x", padx=8, pady=4)

        self.wg_orient_var = tk.StringVar(value="S")
        self.wg_area_var = tk.StringVar(value="1.5")
        self.wg_g_var = tk.StringVar(value="0.55")
        self.wg_shade_var = tk.StringVar(value="1.0")

        ttk.Label(win_edit_row, text="Orientación:").pack(side="left", padx=2)
        ttk.Combobox(
            win_edit_row,
            textvariable=self.wg_orient_var,
            values=("N", "NE", "E", "SE", "S", "SO", "O", "NO", "AVERAGE"),
            state="readonly",
            width=9
        ).pack(side="left", padx=3)

        ttk.Label(win_edit_row, text="m²:").pack(side="left", padx=2)
        ttk.Entry(win_edit_row, textvariable=self.wg_area_var, width=7).pack(
            side="left", padx=3
        )

        ttk.Label(win_edit_row, text="g:").pack(side="left", padx=2)
        ttk.Entry(win_edit_row, textvariable=self.wg_g_var, width=6).pack(
            side="left", padx=3
        )

        ttk.Label(win_edit_row, text="Sombra:").pack(side="left", padx=2)
        ttk.Entry(win_edit_row, textvariable=self.wg_shade_var, width=6).pack(
            side="left", padx=3
        )

        win_btn_row = ttk.Frame(window_frame)
        win_btn_row.pack(fill="x", padx=8, pady=(2, 6))

        ttk.Button(
            win_btn_row, text="Añadir grupo", command=self._add_win_group
        ).pack(side="left", padx=3)

        ttk.Button(
            win_btn_row, text="Actualizar seleccionado", command=self._update_win_group
        ).pack(side="left", padx=3)

        ttk.Button(
            win_btn_row, text="Eliminar seleccionado", command=self._delete_win_group
        ).pack(side="left", padx=3)

        row += 1
        
        # ------------------------------------------------------------------
        # EQUIPOS INSTALADOS Y CONTACTO CON TERRENO
        # ------------------------------------------------------------------
        equipment_frame = ttk.LabelFrame(inner, text="Equipos instalados y contacto con el terreno")
        equipment_frame.grid(row=row, column=0, columnspan=2, sticky="ew", padx=8, pady=8)

        self.room_heater_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            equipment_frame,
            text="Calefacción disponible en esta estancia",
            variable=self.room_heater_enabled_var
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        ttk.Label(equipment_frame, text="Tipo de calefacción:").grid(
            row=1, column=0, sticky="w", padx=8, pady=4
        )
        self.room_heating_type_var = tk.StringVar(value="butane")
        ttk.Combobox(
            equipment_frame,
            textvariable=self.room_heating_type_var,
            values=("butane", "electric", "heat_pump"),
            state="readonly",
            width=18
        ).grid(row=1, column=1, sticky="w", padx=8, pady=4)

        self.room_butane_flued_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            equipment_frame,
            text="Estufa de butano con evacuación exterior (chimenea)",
            variable=self.room_butane_flued_var
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        self.room_dehumidifier_enabled_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(
            equipment_frame,
            text="Deshumidificador disponible en esta estancia",
            variable=self.room_dehumidifier_enabled_var
        ).grid(row=3, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        self.room_floor_ground_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            equipment_frame,
            text="Suelo en contacto con el terreno (amortiguado)",
            variable=self.room_floor_ground_var
        ).grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=4)

        for v in (
            self.room_heater_enabled_var, self.room_heating_type_var,
            self.room_butane_flued_var, self.room_dehumidifier_enabled_var,
            self.room_floor_ground_var
        ):
            v.trace_add("write", self._invalidate_simulation)
        row += 1

        # ------------------------------------------------------------------
        # VENTANAS
        # ------------------------------------------------------------------

        self.room_windows_open_var = tk.BooleanVar(
            value=False
        )

        ttk.Checkbutton(
            inner,
            text="Ventanas abiertas",
            variable=self.room_windows_open_var
        ).grid(
            row=row,
            column=0,
            columnspan=2,
            sticky="w",
            padx=8,
            pady=5
        )
        self.room_windows_open_var.trace_add(
            "write",
            self._invalidate_simulation
        )


        row += 1

        ttk.Label(
            inner,
            text="Caudal manual ventana (m³/h, opcional)"
        ).grid(
            row=row,
            column=0,
            sticky="w",
            padx=8,
            pady=3
        )

        self.room_manual_flow_var = tk.StringVar()
        self.room_manual_flow_var.trace_add(
            "write",
            self._invalidate_simulation
        )

        ttk.Entry(
            inner,
            textvariable=self.room_manual_flow_var,
            width=24
        ).grid(
            row=row,
            column=1,
            padx=8,
            pady=3
        )

        row += 1

        # ------------------------------------------------------------------
        # BOTONERA
        # ------------------------------------------------------------------

        buttons = ttk.Frame(inner)

        buttons.grid(
            row=row,
            column=0,
            columnspan=2,
            pady=10,
            sticky="w"
        )

        ttk.Button(
            buttons,
            text="Guardar cambios",
            command=self._save_room_form
        ).pack(side="left", padx=4)

        ttk.Button(
            buttons,
            text="Añadir estancia",
            command=self._add_room
        ).pack(side="left", padx=4)

        ttk.Button(
            buttons,
            text="Eliminar estancia",
            command=self._delete_room
        ).pack(side="left", padx=4)

        self._current_room_index = 0

    def _on_room_u_profile_changed(self, key):
        profile = self.room_u_profile_vars[key].get()

        if profile in U_VALUE_PRESETS[key]:
            self.room_u_vars[key].set(
                str(U_VALUE_PRESETS[key][profile])
            )

    def _on_room_thermal_profile_changed(self, event=None):
        profile = self.room_thermal_profile_var.get()
        if profile in THERMAL_MASS_PRESETS:
            # Sincroniza directamente con el campo visible del formulario
            self.room_form_vars["thermal_mass_j_m2k"].set(
                str(THERMAL_MASS_PRESETS[profile])
            )

    def _on_room_finish_profile_changed(self, event=None):
        profile = self.room_finish_profile_var.get()
        if profile in ROOM_FINISH_PRESETS:
            preset = ROOM_FINISH_PRESETS[profile]
            self.room_hygro_buffer_var.set(str(preset["hygroscopic_buffer_factor"]))
            self.room_coupling_h_var.set(str(preset["internal_coupling_w_m2k"]))
            self.room_solar_mass_frac_var.set(str(preset["solar_mass_fraction"]))

    def _refresh_rooms(self):
        """Actualiza el combo de ámbitos y recarga el formulario."""
        self.room_combo["values"] = (
            ["TODA LA VIVIENDA"] +
            [r.get("name", "") for r in self.cfg.get("rooms", [])]
        )
        if self.room_choice.get() not in self.room_combo["values"]:
            self.room_choice.set("TODA LA VIVIENDA")
        if hasattr(self, "room_form_vars"):
            self._load_room_form()


    def _load_room_form(self):
        rooms = self.cfg.get("rooms", [])

        if not rooms:
            return

        self._suspend_invalidation = True

        try:
            self._current_room_index = max(
                0,
                min(
                    self._current_room_index,
                    len(rooms) - 1
                )
            )

            room = rooms[self._current_room_index]

            self.room_label_var.set(
                "%d / %d" % (
                    self._current_room_index + 1,
                    len(rooms)
                )
            )

            for key, var in self.room_form_vars.items():

                value = room.get(key, "")

                if value is None:
                    value = ""

                var.set(str(value))

            # Valores U y perfil constructivo.
            for key, var in self.room_u_vars.items():

                value = float(room.get(key, 1.0))

                var.set(str(value))

                profile = room.get(
                    key + "_profile",
                    "Personalizado"
                )

                if profile not in U_VALUE_PRESETS[key]:
                    profile = "Personalizado"

                self.room_u_profile_vars[key].set(
                    profile
                )

            # Inercia térmica.
            mass_value = float(
                room.get(
                    "thermal_mass_j_m2k",
                    100000.0
                )
            )

            mass_profile = room.get(
                "thermal_mass_profile",
                "Personalizada"
            )

            if mass_profile not in THERMAL_MASS_PRESETS:
                mass_profile = "Personalizada"

            self.room_thermal_profile_var.set(
                mass_profile
            )

            # Acabado interior y parámetros 2N-Hygro
            h_buf = room.get("hygroscopic_buffer_factor")
            h_int = room.get("internal_coupling_w_m2k")
            s_frac = room.get("solar_mass_fraction")

            self.room_hygro_buffer_var.set("" if h_buf is None else str(h_buf))
            self.room_coupling_h_var.set("" if h_int is None else str(h_int))
            self.room_solar_mass_frac_var.set("" if s_frac is None else str(s_frac))

            finish_profile = room.get("finish_profile", "Personalizado")
            if finish_profile not in ROOM_FINISH_PRESETS:
                finish_profile = "Personalizado"
            self.room_finish_profile_var.set(finish_profile)

            # Grupos de ventanas.
            self.room_window_groups = copy.deepcopy(
                room.get("window_groups") or []
            )

            # Compatibilidad con JSON antiguos.
            if (
                not self.room_window_groups
                and float(room.get("window_area", 0.0)) > 0.0
            ):

                self.room_window_groups = [
                    {
                        "orientation": "AVERAGE",
                        "area_m2": float(room["window_area"]),
                        "g_factor": float(
                            self.cfg.get("solar_factor", 0.55)
                        ),
                        "shade_factor": float(
                            self.cfg.get(
                                "solar_shading_factor",
                                1.0
                            )
                        )
                    }
                ]

            self._refresh_win_groups_tree() 

            total_area = sum(
                float(group.get("area_m2", 0.0))
                for group in self.room_window_groups
            )

            self.room_window_area_var.set(
                "Superficie total de huecos: %.2f m²"
                % total_area
            )

            self.room_heater_enabled_var.set(
                bool(room.get("heater_enabled", False))
            )

            self.room_dehumidifier_enabled_var.set(
                bool(room.get("dehumidifier_enabled", False))
            )

            self.room_heating_type_var.set(
                room.get("heating_type", "")
            )
            self.room_butane_flued_var.set(bool(room.get("butane_flued", False)))
            self.room_floor_ground_var.set(bool(room.get("floor_against_ground", True)))
            
            self.room_windows_open_var.set(
                bool(room.get("windows_open", False))
            )

            manual = room.get("window_airflow_m3_h")

            self.room_manual_flow_var.set(
                "" if manual is None else str(manual)
            )

        finally:
            self._suspend_invalidation = False

    def _refresh_win_groups_tree(self):
        if not hasattr(self, "win_groups_tree"):
            return
        for item in self.win_groups_tree.get_children():
            self.win_groups_tree.delete(item)
        for idx, g in enumerate(self.room_window_groups):
            orient_lbl = "Media (todas)" if g.get("orientation") == "AVERAGE" else g.get("orientation", "S")
            self.win_groups_tree.insert(
                "", "end", iid=str(idx),
                values=(orient_lbl, g["area_m2"], g["g_factor"], g["shade_factor"])
            )
        total_area = sum(float(g.get("area_m2", 0.0)) for g in self.room_window_groups)
        self.room_window_area_var.set("Superficie total de huecos: %.2f m²" % total_area)

    def _on_win_group_selected(self, event=None):
        sel = self.win_groups_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        g = self.room_window_groups[idx]
        orient_val = "Media (todas)" if g.get("orientation") == "AVERAGE" else str(g.get("orientation", "S"))
        self.wg_orient_var.set(orient_val)
        self.wg_area_var.set(str(g.get("area_m2", 0.0)))
        self.wg_g_var.set(str(g.get("g_factor", 0.55)))
        self.wg_shade_var.set(str(g.get("shade_factor", 1.0)))

    def _parse_wg_inputs(self):
        area = self._to_float(self.wg_area_var.get())
        g_val = self._to_float(self.wg_g_var.get())
        shade = self._to_float(self.wg_shade_var.get())
        if area <= 0:
            raise ValueError("La superficie del hueco debe ser positiva.")
        if not (0.0 <= g_val <= 1.0 and 0.0 <= shade <= 1.0):
            raise ValueError("Los factores g y sombra deben estar entre 0 y 1.")
        orient_raw = self.wg_orient_var.get()
        orient_code = "AVERAGE" if orient_raw == "Media (todas)" else orient_raw
        return {
            "orientation": orient_code,
            "area_m2": area,
            "g_factor": g_val,
            "shade_factor": shade
        }

    def _add_win_group(self):
        try:
            self.room_window_groups.append(self._parse_wg_inputs())
            self._refresh_win_groups_tree()
            self._invalidate_simulation()
        except Exception as exc:
            messagebox.showerror("Grupos de ventanas", str(exc))

    def _update_win_group(self):
        sel = self.win_groups_tree.selection()
        if not sel:
            messagebox.showwarning("Ventanas", "Selecciona primero un grupo de ventanas en la lista.")
            return
        try:
            self.room_window_groups[int(sel[0])] = self._parse_wg_inputs()
            self._refresh_win_groups_tree()
            self._invalidate_simulation()
        except Exception as exc:
            messagebox.showerror("Grupos de ventanas", str(exc))

    def _delete_win_group(self):
        sel = self.win_groups_tree.selection()
        if not sel:
            return
        del self.room_window_groups[int(sel[0])]
        self._refresh_win_groups_tree()
        self._invalidate_simulation()

    def _collect_room_form(self):
        """
        Lee, valida y devuelve el diccionario de configuración
        correspondiente a la estancia actualmente seleccionada.
        """

        try:
            data = copy.deepcopy(self.cfg["rooms"][self._current_room_index])

            types = {
                key: typ
                for (_, key, typ) in self._room_form_fields
            }

            for key, var in self.room_form_vars.items():

                typ = types[key]
                value = var.get().strip()

                # El caudal manual es opcional: un campo vacío
                # significa que no se ha establecido un caudal manual.
                if key == "window_airflow_m3_h" and not value:
                    data[key] = None

                elif typ is str:
                    data[key] = value

                else:
                    if not value:
                        raise ValueError(
                            "El campo '%s' no puede estar vacío." % key
                        )

                    try:
                        data[key] = typ(value.replace(",", "."))
                    except ValueError:
                        raise ValueError(
                            "El campo '%s' debe contener un número válido."
                            % key
                        )

            # Transmitancias U.
            for key, var in self.room_u_vars.items():

                data[key] = self._to_float(
                    var.get()
                )

                profile = self.room_u_profile_vars[key].get()

                # Si el valor introducido no coincide con la composición elegida,
                # queda identificado como personalizado.
                if profile in U_VALUE_PRESETS[key]:

                    expected = U_VALUE_PRESETS[key][profile]

                    if abs(data[key] - expected) > 1e-6:
                        profile = "Personalizado"

                data[key + "_profile"] = profile

            # Inercia térmica.
            data["thermal_mass_j_m2k"] = self._to_float(self.room_form_vars["thermal_mass_j_m2k"].get())

            data["thermal_mass_profile"] = (
                self.room_thermal_profile_var.get()
            )
            
            data["butane_flued"] = bool(self.room_butane_flued_var.get())
            data["floor_against_ground"] = bool(self.room_floor_ground_var.get())

            # Disponibilidad de equipos.
            data["heater_enabled"] = bool(
                self.room_heater_enabled_var.get()
            )

            data["dehumidifier_enabled"] = bool(
                self.room_dehumidifier_enabled_var.get()
            )

            # Grupos de ventanas.
            data["window_groups"] = copy.deepcopy(
                self.room_window_groups
            )

            data["window_area"] = sum(
                float(group.get("area_m2", 0.0))
                for group in data["window_groups"]
            )

            # Tipo de calefacción.
            heating_type = self.room_heating_type_var.get().strip()

            if heating_type:
                data["heating_type"] = heating_type

            # Ventanas: estado de apertura.
            data["windows_open"] = bool(
                self.room_windows_open_var.get()
            )

            # Caudal manual de ventilación por ventanas (m³/h).
            flow = self.room_manual_flow_var.get().strip()

            data["window_airflow_m3_h"] = (
                self._to_float(flow)
                if flow else None
            )

            if not data["name"]:
                raise ValueError(
                    "El nombre no puede estar vacío."
                )

            # Parámetros 2N-Hygro de la estancia (opcionales; None = usar global)
            buf_str = self.room_hygro_buffer_var.get().strip()
            data["hygroscopic_buffer_factor"] = self._to_float(buf_str) if buf_str else None
            if data["hygroscopic_buffer_factor"] is not None and data["hygroscopic_buffer_factor"] < 1.0:
                raise ValueError("El factor de amortiguamiento higroscópico debe ser >= 1.0.")

            coup_str = self.room_coupling_h_var.get().strip()
            data["internal_coupling_w_m2k"] = self._to_float(coup_str) if coup_str else None
            if data["internal_coupling_w_m2k"] is not None and data["internal_coupling_w_m2k"] <= 0.0:
                raise ValueError("El acoplamiento aire-masa debe ser positivo.")

            sfrac_str = self.room_solar_mass_frac_var.get().strip()
            data["solar_mass_fraction"] = self._to_float(sfrac_str) if sfrac_str else None
            if data["solar_mass_fraction"] is not None and not (0.0 <= data["solar_mass_fraction"] <= 1.0):
                raise ValueError("La fracción solar a masa debe estar entre 0 y 1.")

            data["finish_profile"] = self.room_finish_profile_var.get()

            # Nombres únicos.
            for idx, existing in enumerate(
                self.cfg.get("rooms", [])
            ):

                if idx == self._current_room_index:
                    continue

                if (
                    existing.get("name", "").strip().lower()
                    == data["name"].lower()
                ):
                    raise ValueError(
                        "Ya existe una estancia con ese nombre."
                    )

            # Geometría.
            for key in ("height", "floor_area"):

                if data[key] <= 0:
                    raise ValueError(
                        "%s debe ser positivo." % key
                    )

            # Parámetros no negativos.
            non_negative = (
                "window_area",
                "window_u",
                "wall_area",
                "wall_u",
                "roof_area",
                "roof_u",
                "floor_exposed_area",
                "floor_u",
                "air_changes_h",
                "thermal_mass_j_m2k",
                "people",
                "internal_gain_w",
                "dehumidifier_l_day",
                "dehumidifier_power_kw",
                "heater_kw",
                "window_opening_area_m2"
            )

            for key in non_negative:

                if data.get(key, 0) < 0:
                    raise ValueError(
                        "%s no puede ser negativo." % key
                    )

            if not 0 <= data["wind_factor"] <= 1:
                raise ValueError(
                    "El factor de viento debe estar entre 0 y 1."
                )

            if not 0 < data["window_discharge_coefficient"] <= 1:
                raise ValueError(
                    "El coeficiente de descarga debe estar entre 0 y 1."
                )

            if (
                data["windows_open"]
                and (data["window_area"] * data.get("window_open_ratio", 0.5)) <= 0
                and data["window_airflow_m3_h"] is None
            ):
                raise ValueError(
                    "Si las ventanas están abiertas, la estancia debe tener superficie acristalada "
                    "con fracción de apertura > 0 o un caudal manual."
                )

            if data.get("heating_type") not in (
                None,
                "butane",
                "electric",
                "heat_pump"
            ):
                raise ValueError(
                    "El tipo de calefacción no es válido."
                )

            return data

        except Exception as exc:

            messagebox.showerror(
                "Datos de estancia",
                str(exc)
            )

            return None


    def _commit_room_form(self):
        """Valida y guarda el formulario en la estancia actual."""
        data = self._collect_room_form()

        if data is None:
            return False

        old_room = copy.deepcopy(
            self.cfg["rooms"][self._current_room_index]
        )

        old_name = old_room.get("name")

        if data != old_room:

            self.cfg["rooms"][self._current_room_index] = data

            self._invalidate_simulation()

        new_name = data["name"]

        if old_name != new_name:

            for connection in self.cfg.get("connections", []):

                if connection.get("room_a") == old_name:
                    connection["room_a"] = new_name

                if connection.get("room_b") == old_name:
                    connection["room_b"] = new_name

            self._refresh_connections()
            self._invalidate_simulation()

        return True


    def _save_room_form(self):
        if self._commit_room_form():
            self._load_room_form()
            self._refresh_rooms()
            messagebox.showinfo("Estancia", "Cambios guardados.")


    def _next_room(self):
        if self._current_room_index >= len(self.cfg["rooms"]) - 1:
            return
        if not self._commit_room_form():
            return
        self._current_room_index += 1
        self._load_room_form()


    def _prev_room(self):
        if self._current_room_index <= 0:
            return
        if not self._commit_room_form():
            return
        self._current_room_index -= 1
        self._load_room_form()


    def _add_room(self):
        new_room = {
            "name": "NUEVA_%d" % (
                len(self.cfg["rooms"]) + 1
            ),

            "height": 2.6,
            "floor_area": 15.0,

            "window_area": 0.0,
            "window_u": 2.4,

            "wall_area": 20.0,
            "wall_u": 1.1,

            "roof_area": 0.0,
            "roof_u": 0.85,

            "floor_exposed_area": 0.0,
            "floor_u": 1.6,

            "air_changes_h": self.cfg.get(
                "air_changes_h",
                0.35
            ),

            "thermal_mass_j_m2k": self.cfg.get(
                "thermal_mass_j_m2k",
                100000.0
            ),

            "people": 0,
            "internal_gain_w": 0.0,

            # No se presupone la existencia de equipos.
            "heater_enabled": False,
            "heater_kw": 0.0,
            "heating_type": self.cfg.get(
                "heating_type",
                "butane"
            ),

            "dehumidifier_enabled": False,
            "dehumidifier_l_day": 0.0,
            "dehumidifier_power_kw": 0.0,

            "hygroscopic_buffer_factor": None,
            "internal_coupling_w_m2k": None,
            "solar_mass_fraction": None,
            "finish_profile": "Personalizado",

            # Ventanas.
            "windows_open": False,
            "window_opening_area_m2": 0.0,
            "window_airflow_m3_h": None,
            "wind_factor": 0.60,
            "window_discharge_coefficient": 0.60
        }

        self.cfg["rooms"].append(new_room)

        self._current_room_index = (
            len(self.cfg["rooms"]) - 1
        )

        self._load_room_form()
        self._refresh_rooms()
        self._invalidate_simulation()


    def _delete_room(self):
        if len(self.cfg["rooms"]) <= 1:
            messagebox.showwarning(
                "Estancias", "Debe quedar al menos una estancia.")
            return
        room_name = self.cfg["rooms"][self._current_room_index].get("name")
        if not messagebox.askyesno(
                "Eliminar", "¿Eliminar la estancia '%s'?" % room_name):
            return
        del self.cfg["rooms"][self._current_room_index]
        self.cfg["connections"] = [
            c for c in self.cfg.get("connections", [])
            if c.get("room_a") != room_name and c.get("room_b") != room_name
        ]
        self._current_room_index = max(0, self._current_room_index - 1)
        self._load_room_form()
        self._refresh_connections()
        self._refresh_rooms()
        self._invalidate_simulation()

    # -----------------------------------------------------------------------
    # PESTAÑA DE CONEXIONES
    # -----------------------------------------------------------------------

    def _build_connections_tab(self):
        frame = self.tab_connections

        # Panel inferior de edición en línea (anclado abajo para que nunca desaparezca)
        edit_box = ttk.LabelFrame(frame, text="Editar o añadir conexión")
        edit_box.pack(side="bottom", fill="x", padx=8, pady=6)

        row1 = ttk.Frame(edit_box)
        row1.pack(fill="x", padx=6, pady=4)

        self.conn_a_var = tk.StringVar()
        self.conn_b_var = tk.StringVar()
        self.conn_type_var = tk.StringVar(value="open")

        ttk.Label(row1, text="Estancia A:").pack(side="left", padx=2)
        self.conn_a_combo = ttk.Combobox(
            row1, textvariable=self.conn_a_var, state="readonly", width=16
        )
        self.conn_a_combo.pack(side="left", padx=4)

        ttk.Label(row1, text="Estancia B:").pack(side="left", padx=2)
        self.conn_b_combo = ttk.Combobox(
            row1, textvariable=self.conn_b_var, state="readonly", width=16
        )
        self.conn_b_combo.pack(side="left", padx=4)

        ttk.Label(row1, text="Tipo:").pack(side="left", padx=2)
        ttk.Combobox(
            row1,
            textvariable=self.conn_type_var,
            values=("open", "ajar", "closed_gap", "custom"),
            state="readonly",
            width=12
        ).pack(side="left", padx=4)

        row2 = ttk.Frame(edit_box)
        row2.pack(fill="x", padx=6, pady=4)

        self.conn_factor_var = tk.StringVar(value="0.5")
        self.conn_flow_var = tk.StringVar(value="")

        ttk.Label(row2, text="Factor transf. vent. (0-1):").pack(side="left", padx=2)
        ttk.Entry(row2, textvariable=self.conn_factor_var, width=8).pack(side="left", padx=4)

        ttk.Label(row2, text="Caudal custom m³/h (opcional):").pack(side="left", padx=2)
        ttk.Entry(row2, textvariable=self.conn_flow_var, width=10).pack(side="left", padx=4)

        btns = ttk.Frame(edit_box)
        btns.pack(fill="x", padx=6, pady=(2, 6))

        ttk.Button(
            btns, text="Añadir como nueva", command=self._add_connection
        ).pack(side="left", padx=4)

        ttk.Button(
            btns, text="Actualizar seleccionada", command=self._edit_connection
        ).pack(side="left", padx=4)

        ttk.Button(
            btns, text="Eliminar seleccionada", command=self._delete_connection
        ).pack(side="left", padx=4)

        # Tabla superior de conexiones
        cols = ("room_a", "room_b", "type", "ventilation_transfer_factor", "airflow_m3_h")
        tree_container = ttk.Frame(frame)
        tree_container.pack(side="top", fill="both", expand=True, padx=8, pady=6)

        self.connection_tree = ttk.Treeview(
            tree_container, columns=cols, show="headings", height=6
        )

        headings = {
            "room_a": "Estancia A",
            "room_b": "Estancia B",
            "type": "Tipo",
            "ventilation_transfer_factor": "Factor transf.",
            "airflow_m3_h": "Caudal custom m³/h"
        }
        widths = {
            "room_a": 130, "room_b": 130, "type": 100,
            "ventilation_transfer_factor": 115, "airflow_m3_h": 140
        }

        for col in cols:
            self.connection_tree.heading(col, text=headings[col])
            self.connection_tree.column(col, width=widths[col], anchor="center")

        scroll_y = tk.Scrollbar(
            tree_container, orient="vertical",
            command=self.connection_tree.yview, width=16
        )
        self.connection_tree.configure(yscrollcommand=scroll_y.set)
        self.connection_tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.connection_tree.bind("<<TreeviewSelect>>", self._on_connection_selected)

    def _refresh_connections(self):
        room_names = [r.get("name", "") for r in self.cfg.get("rooms", [])]
        if hasattr(self, "conn_a_combo"):
            self.conn_a_combo["values"] = room_names
            self.conn_b_combo["values"] = room_names
            if room_names and self.conn_a_var.get() not in room_names:
                self.conn_a_var.set(room_names[0])
            if len(room_names) > 1 and self.conn_b_var.get() not in room_names:
                self.conn_b_var.set(room_names[1])

        for item in self.connection_tree.get_children():
            self.connection_tree.delete(item)

        for idx, conn in enumerate(self.cfg.get("connections", [])):
            self.connection_tree.insert(
                "", "end", iid=str(idx),
                values=(
                    conn.get("room_a", ""),
                    conn.get("room_b", ""),
                    conn.get("type", ""),
                    conn.get("ventilation_transfer_factor", 0.5),
                    conn.get("airflow_m3_h", conn.get("flow_m3_h", ""))
                )
            )

    def _on_connection_selected(self, event=None):
        sel = self.connection_tree.selection()
        if not sel:
            return
        conn = self.cfg["connections"][int(sel[0])]
        self.conn_a_var.set(conn.get("room_a", ""))
        self.conn_b_var.set(conn.get("room_b", ""))
        self.conn_type_var.set(conn.get("type", "open"))
        self.conn_factor_var.set(str(conn.get("ventilation_transfer_factor", 0.5)))
        flow = conn.get("airflow_m3_h", conn.get("flow_m3_h"))
        self.conn_flow_var.set("" if flow is None else str(flow))

    def _parse_connection_inputs(self):
        room_a = self.conn_a_var.get().strip()
        room_b = self.conn_b_var.get().strip()
        ctype = self.conn_type_var.get().strip() or "open"

        if not room_a or not room_b:
            raise ValueError("Debes seleccionar ambas estancias.")
        if room_a == room_b:
            raise ValueError("Una conexión debe unir dos estancias diferentes.")

        factor = self._to_float(self.conn_factor_var.get())
        if not 0.0 <= factor <= 1.0:
            raise ValueError("El factor de transferencia debe estar entre 0 y 1.")

        flow_str = self.conn_flow_var.get().strip()
        flow = self._to_float(flow_str) if flow_str else None
        if flow is not None and flow < 0:
            raise ValueError("El caudal personalizado no puede ser negativo.")
        if ctype == "custom" and flow is None:
            raise ValueError("Debes indicar un caudal m³/h para tipo 'custom'.")

        return {
            "room_a": room_a,
            "room_b": room_b,
            "type": ctype,
            "ventilation_transfer_factor": factor,
            "airflow_m3_h": flow
        }

    def _add_connection(self):
        try:
            conn = self._parse_connection_inputs()
            self.cfg.setdefault("connections", []).append(conn)
            self._refresh_connections()
            self._invalidate_simulation()
        except Exception as exc:
            messagebox.showerror("Conexión", str(exc))
    def _edit_connection(self):
        sel = self.connection_tree.selection()
        if not sel:
            messagebox.showwarning("Conexiones", "Selecciona primero una fila de la tabla.")
            return
        try:
            conn = self._parse_connection_inputs()
            self.cfg["connections"][int(sel[0])] = conn
            self._refresh_connections()
            self._invalidate_simulation()
        except Exception as exc:
            messagebox.showerror("Conexión", str(exc))

    def _delete_connection(self):
        sel = self.connection_tree.selection()
        if not sel:
            return
        del self.cfg["connections"][int(sel[0])]
        self._refresh_connections()
        self._invalidate_simulation()

    # -----------------------------------------------------------------------
    # PESTAÑA DE PERFIL EXTERIOR
    # -----------------------------------------------------------------------

    def _build_weather_tab(self):
        frame = self.tab_weather

        toolbar = ttk.Frame(frame)
        toolbar.pack(side="top", fill="x", padx=8, pady=6)

        ttk.Button(
            toolbar,
            text="Obtener perfil de Internet (próximas 24 h)",
            command=self._download_weather
        ).pack(side="left", padx=4)

        # Panel inferior de edición en línea de la hora seleccionada
        edit_box = ttk.LabelFrame(frame, text="Editar hora seleccionada")
        edit_box.pack(side="bottom", fill="x", padx=8, pady=6)

        self.wx_selected_label = ttk.Label(edit_box, text="Hora: --")
        self.wx_selected_label.pack(anchor="w", padx=6, pady=(4, 2))

        grid_wx = ttk.Frame(edit_box)
        grid_wx.pack(fill="x", padx=6, pady=4)

        self.wx_edit_vars = {}
        wx_fields = [
            ("temp", "T ext (°C):"),
            ("rh", "HR (%):"),
            ("ghi", "GHI:"),
            ("dni", "DNI:"),
            ("dhi", "DHI:"),
            ("wind", "Viento m/s:"),
            ("dir", "Dir °:")
        ]

        for idx_w, (k_w, lbl_w) in enumerate(wx_fields):
            r_pos = idx_w // 4
            c_pos = (idx_w % 4) * 2
            ttk.Label(grid_wx, text=lbl_w).grid(
                row=r_pos, column=c_pos, sticky="w", padx=3, pady=3
            )
            v_w = tk.StringVar()
            self.wx_edit_vars[k_w] = v_w
            ttk.Entry(grid_wx, textvariable=v_w, width=8).grid(
                row=r_pos, column=c_pos + 1, sticky="w", padx=4, pady=3
            )

        ttk.Button(
            edit_box, text="Aplicar cambios a la hora seleccionada",
            command=self._apply_weather_edit
        ).pack(anchor="w", padx=6, pady=(2, 6))

        # Tabla superior de 24 horas
        container = ttk.Frame(frame)
        container.pack(side="top", fill="both", expand=True, padx=8, pady=4)

        columns = ("time", "temp", "rh", "ghi", "dni", "dhi", "wind", "direction")
        self.weather_tree = ttk.Treeview(
            container, columns=columns, show="headings", height=10
        )

        headings = {
            "time": "Hora", "temp": "T °C", "rh": "HR %",
            "ghi": "GHI", "dni": "DNI", "dhi": "DHI",
            "wind": "Viento", "direction": "Dir °"
        }
        widths = {
            "time": 125, "temp": 70, "rh": 70, "ghi": 75,
            "dni": 75, "dhi": 75, "wind": 75, "direction": 75
        }

        for column in columns:
            self.weather_tree.heading(column, text=headings[column])
            self.weather_tree.column(column, width=widths[column], anchor="center", stretch=False)

        scroll_y = tk.Scrollbar(
            container, orient="vertical", command=self.weather_tree.yview, width=16
        )
        scroll_x = tk.Scrollbar(
            container, orient="horizontal", command=self.weather_tree.xview, width=16
        )
        self.weather_tree.configure(yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set)

        self.weather_tree.grid(row=0, column=0, sticky="nsew")
        scroll_y.grid(row=0, column=1, sticky="ns")
        scroll_x.grid(row=1, column=0, sticky="ew")

        container.grid_rowconfigure(0, weight=1)
        container.grid_columnconfigure(0, weight=1)

        self.weather_tree.bind("<<TreeviewSelect>>", self._on_weather_selected)

    def _on_weather_selected(self, event=None):
        sel = self.weather_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        row = self.cfg["weather"][idx]
        self.wx_selected_label.configure(text="Editando índice horario: %02d" % idx)
        self.wx_edit_vars["temp"].set(str(row[1]))
        self.wx_edit_vars["rh"].set(str(row[2]))
        self.wx_edit_vars["ghi"].set(str(row[3]))
        self.wx_edit_vars["dni"].set("" if len(row) <= 6 or row[6] is None else str(row[6]))
        self.wx_edit_vars["dhi"].set("" if len(row) <= 7 or row[7] is None else str(row[7]))
        self.wx_edit_vars["wind"].set(str(row[4] if len(row) > 4 else 0.0))
        self.wx_edit_vars["dir"].set(str(row[5] if len(row) > 5 else 0.0))

    def _apply_weather_edit(self):
        sel = self.weather_tree.selection()
        if not sel:
            messagebox.showwarning("Perfil exterior", "Selecciona primero una fila horaria.")
            return
        try:
            idx = int(sel[0])
            row = self.cfg["weather"][idx]
            temp = self._to_float(self.wx_edit_vars["temp"].get())
            rh = self._to_float(self.wx_edit_vars["rh"].get())
            ghi = self._to_float(self.wx_edit_vars["ghi"].get())
            wind = self._to_float(self.wx_edit_vars["wind"].get())
            direction = self._to_float(self.wx_edit_vars["dir"].get())

            dni_s = self.wx_edit_vars["dni"].get().strip()
            dhi_s = self.wx_edit_vars["dhi"].get().strip()
            dni = self._to_float(dni_s) if dni_s else None
            dhi = self._to_float(dhi_s) if dhi_s else None

            if not 0 <= rh <= 100:
                raise ValueError("La HR debe estar entre 0 y 100 %.")
            if ghi < 0 or wind < 0 or (dni is not None and dni < 0) or (dhi is not None and dhi < 0):
                raise ValueError("La radiación y el viento no pueden ser negativos.")
            if not 0 <= direction <= 360:
                raise ValueError("La dirección debe estar entre 0 y 360°.")

            self.cfg["weather"][idx] = [int(row[0]), temp, rh, ghi, wind, direction, dni, dhi]
            self._invalidate_simulation()
            self._refresh_weather()
        except Exception as exc:
            messagebox.showerror("Perfil exterior", str(exc))

    def _refresh_weather(self):
        for item in self.weather_tree.get_children():
            self.weather_tree.delete(item)

        rows = self.cfg.get("weather", [])
        timestamps = self.cfg.get("weather_times", [])

        for idx, row in enumerate(rows):

            if idx < len(timestamps):
                time_label = str(timestamps[idx])
            else:
                time_label = "%02d:00" % int(row[0])

            dni = (
                row[6]
                if len(row) > 6 and row[6] is not None
                else ""
            )

            dhi = (
                row[7]
                if len(row) > 7 and row[7] is not None
                else ""
            )

            self.weather_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    time_label,
                    row[1],
                    row[2],
                    row[3],
                    dni,
                    dhi,
                    row[4] if len(row) > 4 else 0.0,
                    row[5] if len(row) > 5 else 0.0
                )
            )

    def _download_weather(self):
        """
        Descarga las próximas 24 horas de condiciones meteorológicas
        usando la latitud y longitud de la configuración general.
        """

        try:
            self._collect_main_fields()

            validate_config(self.cfg)

            downloaded = fetch_open_meteo_weather(
                self.cfg,
                forecast_hours=24
            )

            self.cfg.update(downloaded)

            # La fecha de referencia queda alineada con el perfil descargado.
            if self.cfg.get("weather_times"):
                self.cfg["solar_date"] = (
                    self.cfg["weather_times"][0][:10]
                )

            # Actualiza el control de fecha de la configuración general.
            if "solar_date" in self.general_vars:
                self.general_vars["solar_date"].set(
                    self.cfg["solar_date"]
                )

            self._invalidate_simulation()
            self._refresh_weather()

            times = self.cfg["weather_times"]

            messagebox.showinfo(
                "Perfil meteorológico",
                "Perfil descargado correctamente.\n\n"
                "Inicio: %s\n"
                "Fin: %s\n"
                "Horas: %d\n"
                "Zona horaria: %s"
                % (
                    times[0],
                    times[-1],
                    len(times),
                    self.cfg.get("weather_timezone", "")
                )
            )

        except Exception as exc:

            messagebox.showerror(
                "Descarga meteorológica",
                str(exc)
            )

    # -----------------------------------------------------------------------
    # LECTURA DE CONFIGURACION GENERAL
    # -----------------------------------------------------------------------

    def _collect_main_fields(self):
        """
        Actualiza directamente las claves del JSON desde la pestaña general.
        """

        before = copy.deepcopy(self.cfg)

        for key, var in self.general_vars.items():

            value = var.get().strip()

            if key in (
                "heating_type",
                "solar_date"
            ):
                self.cfg[key] = value

            elif key in (
                "occupancy_start",
                "occupancy_end"
            ):
                self.cfg[key] = self._to_int(value)

            elif key == "altitude_m":

                self.cfg[key] = (
                    None if not value
                    else self._to_float(value)
                )

            else:
                self.cfg[key] = self._to_float(value)

        # Parámetros booleanos.
        for key, var in self.general_bool_vars.items():
            self.cfg[key] = bool(var.get())

        profile = self.general_thermal_profile_var.get()

        mass_value = float(
            self.cfg["thermal_mass_j_m2k"]
        )

        if profile in THERMAL_MASS_PRESETS:

            expected = THERMAL_MASS_PRESETS[profile]

            if abs(mass_value - expected) > 1e-6:
                profile = "Personalizada"

        self.cfg["thermal_mass_profile"] = profile

        if self.cfg != before:
            self._invalidate_simulation()

        # Validación horaria.
        for key in ("occupancy_start", "occupancy_end"):

            if not 0 <= int(self.cfg[key]) <= 23:
                raise ValueError(
                    "%s debe estar comprendida entre 0 y 23."
                    % key
                )

        if self.cfg["solar_date"]:
            date.fromisoformat(
                str(self.cfg["solar_date"])[:10]
            )

    # -----------------------------------------------------------------------
    # SIMULACION
    # -----------------------------------------------------------------------

    def _run(self):
        import time
        try:
            t0 = time.perf_counter()
            if not self._ensure_simulation():
                return

            t1 = time.perf_counter()

            self._show_results(
                self.last_simulation
            )

            t2 = time.perf_counter()

            self._plot(
                self.last_simulation
            )

            t3 = time.perf_counter()

            print("Simulación: {:.3f} s".format(t1 - t0))
            print("Texto: {:.3f} s".format(t2 - t1))
            print("Gráfico: {:.3f} s".format(t3 - t2))

        except Exception as exc:
            messagebox.showerror(
                "Error de simulación",
                str(exc)
            )

    def _invalidate_simulation(self, *args):
        """
        Marca los resultados como obsoletos cuando cambia
        algún parámetro físico o de configuración.

        No se ejecuta al cambiar el selector de estancia.
        """

        if getattr(self, "_suspend_invalidation", False):
            return
        self._simulation_valid = False
        if hasattr(self, "btn_simulate"):
            self.btn_simulate.configure(
                text="Simular 24 h (pendiente)*",
                bg="#d97706",
                activebackground="#b45309"
            )

    def _ensure_simulation(self, force_recalculate=True):
        """
        Ejecuta la simulación completa solamente si es necesario.

        Si cambia únicamente la selección de estancia,
        reutiliza los resultados almacenados.
        """
        if not self._commit_room_form():
            return False

        self._collect_main_fields()
        validate_config(self.cfg)

        current_signature = simulation_signature(
            self.cfg, hours=24, substep_minutes=5
        )

        need_calc = (
            self.full_simulation is None
            or (
                force_recalculate
                and (not self._simulation_valid or current_signature != self._simulation_cache_signature)
            )
        )
        # Siempre simula la vivienda completa.
        if need_calc:
            import time
            t_start = time.perf_counter()
            if getattr(self, "observations", None):
                self.full_simulation = simulate_with_assimilation(
                    self.cfg,
                    observations=self.observations,
                    selected_room=None,
                    hours=24,
                    substep_minutes=5,
                    auto_calibrate=True
                )
                if "calibrated_config" in self.full_simulation:
                    self.cfg = self.full_simulation["calibrated_config"]
            else:
                self.full_simulation = simulate(
                    self.cfg,
                    selected_room=None,
                    hours=24,
                    substep_minutes=5
                )

            elapsed = time.perf_counter() - t_start
            try:
                with open("perfil_ejecucion.txt", "a", encoding="utf-8") as f_log:
                    f_log.write(
                        "[%s] Simulación 24h completada en %.3f s\n"
                        % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), elapsed)
                    )
            except Exception:
                pass

            self._simulation_cache_signature = current_signature
            self._mark_simulation_clean()

        # Selecciona solamente la vista que se presenta.
        choice = self.room_choice.get()
        selected_room = None if choice == "TODA LA VIVIENDA" else choice
        self.last_simulation = select_simulation_view(
            self.full_simulation, selected_room
        )
        return True

    def _mark_simulation_clean(self):
        self._simulation_valid = True
        if hasattr(self, "btn_simulate"):
            self.btn_simulate.configure(
                text="Simular 24 h",
                bg="#2e7d32",
                activebackground="#1b5e20"
            )

    def _on_room_choice_changed(self, event=None):
        """Cambia la estancia visualizada; avisa si hay cambios pendientes sin simular."""
        if self.full_simulation is None:
            self._run()
            return

        recalc = False
        if not self._simulation_valid:
            recalc = messagebox.askyesno(
                "Cambios pendientes",
                "Has modificado parámetros desde la última simulación.\n\n"
                "¿Deseas volver a calcular ahora antes de mostrar esta estancia?\n"
                "(Pulsa 'No' para ver los resultados anteriores sin perder tus cambios)."
            )

        try:
            choice = self.room_choice.get()
            selected_room = None if choice == "TODA LA VIVIENDA" else choice

            if recalc:
                if not self._ensure_simulation(force_recalculate=True):
                    return
            else:
                self.last_simulation = select_simulation_view(
                    self.full_simulation, selected_room
                )

            self._show_results(self.last_simulation)
            self._plot(self.last_simulation)
        except Exception as exc:
            messagebox.showerror("Vista de estancia", str(exc))

    # -----------------------------------------------------------------------
    # PRESENTACION DE RESULTADOS
    # -----------------------------------------------------------------------

    def _show_results(self, sim):
        rows = sim.get("results", [])

        if not rows:
            self.summary.delete("1.0", "end")
            self.summary.insert(
                "end",
                "La simulación no ha generado resultados."
            )
            return

        mean_t = sum(x["tin"] for x in rows) / len(rows)
        mean_rh = sum(x["rh"] for x in rows) / len(rows)
        mean_wet_bulb = sum(
            row.get("wet_bulb_c", row.get("tin", 0.0))
            for row in rows
        ) / len(rows)
        mean_t_mass = sum(x.get("mass_temperature", x["tin"]) for x in rows) / len(rows)
        glass_cond_kg = sum(x.get("glass_condensate_kg", 0.0) for x in rows)

        cond_h = sum(
            1 for x in rows
            if x.get("condensation", False)
        )

        vent = sum(x.get("vent_min", 0) for x in rows)
        dehum = sum(x.get("dehum_min", 0) for x in rows)
        heat = sum(x.get("heat_min", 0) for x in rows)

        dehum_kg = sum(
            x.get("dehum_kg", 0)
            for x in rows
        )

        condensate_kg = sum(
            x.get("condensate_kg", 0)
            for x in rows
        )

        heater_kwh = sum(
            x.get("heater_kwh", 0)
            for x in rows
        )

        heater_kwh_th = sum(
            x.get("heater_kwh_th", 0)
            for x in rows
        )

        fuel_kg = sum(
            x.get("heater_butane_kg", 0)
            for x in rows
        )

        txt = (
            "RESULTADOS: %s\n" % sim.get("room", "Simulación") +
            "Volumen: %.1f m³ | UA: %.1f W/K | "
            "Capacidad térmica: %.2f MJ/K\n" %
            (
                sim.get("volume", 0),
                sim.get("ua", 0),
                sim.get("capacity", 0) / 1e6
            ) +
            "T aire media: %.1f °C | T masa térmica media: %.1f °C | HR media: %.1f %%\n" %
            (mean_t, mean_t_mass, mean_rh) +
            "Temperatura de bulbo húmedo media: %.1f °C\n" %
            mean_wet_bulb +
            "Horas con riesgo de condensación superficial: %d\n" %
            cond_h +
            "Ventilación adicional: %.0f min/día\n" % vent +
            "Deshumidificador: %.0f min/día | Agua extraída: %.2f L\n" %
            (dehum, dehum_kg) +
            "Condensación total: %.3f kg (en vidrios: %.3f kg)\n" %
            (condensate_kg, glass_cond_kg) +
            "Calefacción: %.0f min/día\n" % heat +
            "Energía térmica suministrada: %.2f kWh\n" %
            heater_kwh_th +
            "Energía consumida: %.2f kWh\n" % heater_kwh +
            "Combustible butano: %.3f kg\n" % fuel_kg +
            "Temperatura final: %.1f °C | HR final: %.1f %%\n\n" %
            (rows[-1]["tin"], rows[-1]["rh"])
        )

        # Encabezado de las columnas de resultados horarios.
        txt += (
            "Hora  T ext  T aire T masa  HR int  TBH   Rocío  Superf.  "
            "Vent  Desh  Cal  Cond.\n"
        )

        for row in rows:
            txt += (
                "%02d   %5.1f  %6.1f %6.1f  %6.1f  %5.1f  %6.1f  "
                "%6.1f  %4.0f  %4.0f  %4.0f  %5.3f\n"
                % (
                    row.get("hour", 0),
                    row.get("tout", 0),
                    row.get("tin", 0),
                    row.get("mass_temperature", row.get("tin", 0)),
                    row.get("rh", 0),
                    row.get("wet_bulb_c", 0),
                    row.get("dew", 0),
                    row.get("surface", 0),
                    row.get("vent_min", 0),
                    row.get("dehum_min", 0),
                    row.get("heat_min", 0),
                    row.get("condensate_kg", 0)
                )
            )

        # Información adicional por estancia, si la devuelve el motor.
        room_results = sim.get("room_results", {})

        if room_results:
            txt += "\nRESULTADOS POR ESTANCIA\n"

            for room_name, room_data in room_results.items():
                txt += (
                    "%s: T %.1f °C | HR %.1f %% | "
                    "Condensados %.3f kg\n"
                    % (
                        room_name,
                        room_data.get("tin", 0),
                        room_data.get("rh", 0),
                        room_data.get("condensate_kg", 0)
                    )
                )

        self.summary.delete("1.0", "end")
        self.summary.insert("end", txt)

    # -----------------------------------------------------------------------
    # GRAFICAS
    # -----------------------------------------------------------------------

    def _plot(self, sim):
        for child in self.plot_frame.winfo_children():
            child.destroy()

        try:
            import matplotlib
            matplotlib.use("TkAgg")
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

            rows = sim.get("results", [])
            x = [row.get("hour", i) for i, row in enumerate(rows)]

            fig = Figure(figsize=(8.6, 4.4), dpi=90)
            fig.subplots_adjust(bottom=0.28, top=0.94, left=0.08, right=0.91)

            ax = fig.add_subplot(111)

            # Curvas de temperatura
            l_tin, = ax.plot(x, [r.get("tin", 0) for r in rows], label="T aire", linewidth=1.6)
            l_tmass, = ax.plot(x, [r.get("mass_temperature", r.get("tin", 0)) for r in rows], linestyle="-.", label="T masa")
            l_tout, = ax.plot(x, [r.get("tout", 0) for r in rows], label="T ext")
            l_dew, = ax.plot(x, [r.get("dew", 0) for r in rows], label="Rocío")
            l_tbh, = ax.plot(x, [r.get("wet_bulb_c", 0) for r in rows], label="TBH")
            l_surf, = ax.plot(x, [r.get("surface", 0) for r in rows], label="T superf.")

            ax.set_xlabel("Hora", fontsize=8)
            ax.set_ylabel("Temperatura (°C)", fontsize=8)
            ax.tick_params(labelsize=8)
            ax.grid(True, alpha=0.4)

            # Eje derecho: HR (%) y barras de activación (0-100%, altura máx ~18%)
            ax_rh = ax.twinx()
            ax_rh.set_ylim(0, 100)
            ax_rh.set_ylabel("HR (%) / Actividad", fontsize=8)
            ax_rh.tick_params(labelsize=8)

            l_rh, = ax_rh.plot(
                x, [r.get("rh", 0) for r in rows],
                color="#6a1b9a", linestyle="--", marker="o", markersize=2.5,
                label="HR int (%)"
            )

            # Barras semitransparentes (altura máxima 18% del eje)
            heat_h = [min(18.0, (r.get("heat_min", 0) / 60.0) * 18.0) for r in rows]
            dehum_h = [min(18.0, (r.get("dehum_min", 0) / 60.0) * 18.0) for r in rows]
            vent_h = [min(18.0, (r.get("vent_min", 0) / 60.0) * 18.0) for r in rows]

            b_heat = ax_rh.bar(
                [h - 0.25 for h in x], heat_h, width=0.25,
                color="#e53935", alpha=0.24, label="Calef."
            )
            b_dehum = ax_rh.bar(
                x, dehum_h, width=0.25,
                color="#1e88e5", alpha=0.24, label="Deshum."
            )
            b_vent = ax_rh.bar(
                [h + 0.25 for h in x], vent_h, width=0.25,
                color="#43a047", alpha=0.24, label="Ventil."
            )

            artists = [l_tin, l_tmass, l_tout, l_dew, l_tbh, l_surf, l_rh, b_heat, b_dehum, b_vent]
            labels = [a.get_label() for a in artists]

            # Leyenda debajo del eje X en 2 filas (5 columnas)
            leg = ax.legend(
                artists,
                labels,
                loc="upper center",
                bbox_to_anchor=(0.5, -0.17),
                ncol=5,
                fontsize=7.5,
                frameon=True,
                handlelength=1.6,
                columnspacing=0.9
            )

            # Mapa interactivo para conmutar visibilidad al pulsar cada elemento de la leyenda
            legend_map = {}
            for leg_handle, leg_text, orig_artist in zip(leg.legend_handles, leg.get_texts(), artists):
                leg_handle.set_picker(6)
                leg_text.set_picker(6)
                leg_text.set_bbox(dict(boxstyle="round,pad=0.2", facecolor="#e8f5e9", edgecolor="none"))
                legend_map[leg_handle] = (orig_artist, leg_handle, leg_text)
                legend_map[leg_text] = (orig_artist, leg_handle, leg_text)

            canvas = FigureCanvasTkAgg(fig, master=self.plot_frame)

            def on_legend_pick(event):
                item = legend_map.get(event.artist)
                if not item:
                    return
                target, l_h, l_t = item
                if hasattr(target, "get_visible"):
                    vis = not target.get_visible()
                    target.set_visible(vis)
                else:
                    # BarContainer
                    vis = not target.patches[0].get_visible() if target.patches else True
                    for p in target.patches:
                        p.set_visible(vis)

                l_h.set_alpha(1.0 if vis else 0.25)
                l_t.set_alpha(1.0 if vis else 0.45)
                l_t.set_bbox(
                    dict(
                        boxstyle="round,pad=0.2",
                        facecolor="#e8f5e9" if vis else "#eeeeee",
                        edgecolor="none"
                    )
                )
                canvas.draw_idle()

            fig.canvas.mpl_connect("pick_event", on_legend_pick)
            canvas.draw()
            canvas.get_tk_widget().pack(fill="both", expand=True)

        except Exception as exc:
            ttk.Label(
                self.plot_frame,
                text="Gráfico no disponible: %s" % exc
            ).pack()

    # -----------------------------------------------------------------------
    # GUARDAR Y CARGAR CONFIGURACION
    # -----------------------------------------------------------------------

    def _save(self):
        try:
            # Guarda primero los cambios pendientes de la estancia.
            if not self._commit_room_form():
                return

            # Recoge la configuración general.
            self._collect_main_fields()

            validate_config(self.cfg)

            path = filedialog.asksaveasfilename(
                defaultextension=".json",
                filetypes=[
                    ("Configuración JSON", "*.json")
                ],
                initialfile=CONFIG_FILE
            )

            if path:
                save_config(
                    self.cfg,
                    path
                )

                messagebox.showinfo(
                    "Configuración",
                    "Configuración guardada correctamente."
                )

        except Exception as exc:
            messagebox.showerror(
                "Error",
                str(exc)
            )

    def _load(self):
        path = filedialog.askopenfilename(
            filetypes=[
                ("Configuración JSON", "*.json")
            ]
        )

        if not path:
            return

        try:
            self.cfg = load_config(path)

            self._current_room_index = 0

            # Normalización y valores predeterminados.
            self._normalise_config()

            validate_config(self.cfg)

            # Actualiza los campos generales.
            for key, var in self.general_vars.items():
                val = self.cfg.get(key, "")
                var.set("" if val is None else str(val))

            for key, var in self.general_bool_vars.items():
                var.set(
                    bool(self.cfg.get(key, False))
                )

            # Sincroniza el perfil de masa térmica mostrado en pantalla.
            self.general_thermal_profile_var.set(
                self.cfg.get(
                    "thermal_mass_profile",
                    "Personalizado"
                )
            )

            self.last_simulation = None
            self.full_simulation = None
            self._simulation_valid = False
            self._simulation_cache_signature = None

            # Limpia los resultados anteriores.
            self.summary.delete(
                "1.0",
                "end"
            )

            self.summary.insert(
                "end",
                "Configuración cargada. Ejecuta una simulación.\n"
            )

            # Limpia las gráficas anteriores.
            for child in self.plot_frame.winfo_children():
                child.destroy()

            # Actualiza todas las pestañas.
            self._refresh_all()

            self._load_room_form()

            messagebox.showinfo(
                "Configuración",
                "Configuración cargada correctamente."
            )

        except Exception as exc:
            messagebox.showerror(
                "Error de carga",
                str(exc)
            )

    # -----------------------------------------------------------------------
    # EXPORTACION CSV
    # -----------------------------------------------------------------------

    def _export_csv(self):
        if not self.last_simulation:
            messagebox.showwarning(
                "Exportar",
                "Primero ejecuta una simulación."
            )
            return

        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[
                ("CSV", "*.csv")
            ],
            initialfile="resultados_vivienda.csv"
        )

        if not path:
            return

        try:
            import csv

            rows = self.last_simulation.get("results", [])

            if not rows:
                raise ValueError(
                    "No hay resultados que exportar."
                )

            with open(
                path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as f:

                writer = csv.DictWriter(
                    f,
                    fieldnames=list(rows[0].keys()),
                    delimiter=";"
                )

                writer.writeheader()
                writer.writerows(rows)

            messagebox.showinfo(
                "Exportar",
                "Resultados exportados correctamente."
            )

        except Exception as exc:
            messagebox.showerror(
                "Exportación",
                str(exc)
            )

    def _calibrate_from_csv(self):
        path = filedialog.askopenfilename(
            title="Seleccionar archivo CSV de mediciones reales",
            filetypes=[("Archivos CSV", "*.csv"), ("Todos los archivos", "*.*")]
        )
        if not path:
            return

        try:
            if not self._commit_room_form():
                return
            self._collect_main_fields()

            obs = load_observations_csv(path)
            if not obs:
                raise ValueError("El archivo CSV no contiene registros válidos (hour, room, tin, rh).")

            self.observations = obs

            # 1. Ajuste global iterativo sobre la serie completa (AdaptiveCalibrator)
            calibrator = AdaptiveCalibrator(self.cfg, learning_rate=0.05)
            calibrated_cfg, report = calibrator.assimilate_and_update(obs, iterations=6)

            # 2. Pasada con asimilación temporal hora a hora y actualización de interfaz
            sim_res = simulate_with_assimilation(
                calibrated_cfg,
                observations=obs,
                selected_room=None,
                hours=24,
                substep_minutes=5,
                auto_calibrate=True
            )

            self.cfg = sim_res["calibrated_config"]
            self.full_simulation = sim_res
            self._simulation_valid = True
            self._refresh_all()

            choice = self.room_choice.get()
            self.last_simulation = select_simulation_view(
                self.full_simulation,
                None if choice == "TODA LA VIVIENDA" else choice
            )
            self._show_results(self.last_simulation)
            self._plot(self.last_simulation)

            # Resumen de parámetros reajustados
            lines = ["Calibración y asimilación completadas:\n"]
            for r_name, metrics in report.items():
                lines.append(
                    f"• {r_name}: ACH={metrics['air_changes_h']} 1/h | "
                    f"U_muro={metrics['wall_u']} W/m²K | "
                    f"Buffer={metrics['hygroscopic_buffer_factor']} "
                    f"(RMSE: {metrics['rmse_t_c']} °C, {metrics['rmse_w_g_kg']} g/kg)"
                )

            messagebox.showinfo("Gemelo Digital Calibrado", "\n".join(lines))

        except Exception as exc:
            messagebox.showerror("Error de calibración", str(exc))

# ---------------------------------------------------------------------------
# ARRANQUE DE LA APLICACION
# ---------------------------------------------------------------------------

def main():
    root = tk.Tk()
    App(root)
    root.mainloop()

if __name__ == "__main__":
    main()
