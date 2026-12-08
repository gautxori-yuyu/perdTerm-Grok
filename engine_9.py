# -*- coding: utf-8 -*-
"""
SIMULADOR HIGROTÉRMICO SIMPLIFICADO DE VIVIENDA
Compatible con Python 3.8.
CoolProp HumidAirProp se utiliza si está instalado; existe alternativa psicrométrica.

Este documento de módulo es la referencia en lenguaje natural del modelo. Se
puede entender qué se calcula, con qué hipótesis y dónde está cada decisión sin
leer el código. Las funciones y clases repiten después la explicación concreta
de su parte.

================================================================================
1. ALCANCE Y FILOSOFÍA DEL MODELO
================================================================================
El programa estima, hora a hora, la temperatura y la humedad del aire de cada
estancia de una vivienda, el consumo de los equipos y el riesgo de condensación
superficial. No es un CFD ni un modelo de transferencia de calor
multidimensional: es un modelo zonal de parámetros concentrados, pensado para
comparar escenarios (aislamiento, ventilación, equipos, horarios) y no para
certificar el comportamiento real de una construcción.

La regla de diseño es que cada fenómeno tenga una representación explícita,
sencilla y auditable, y que toda magnitud que el usuario pueda querer cambiar
esté en la configuración y visible en la interfaz. Cuando una hipótesis es
discutible, se documenta aquí y se deja un parámetro para alterarla, en lugar
de esconderla en una constante.

Unidades: SI salvo indicación. Temperaturas en °C, potencias en W, energías en
J, caudales de aire en m³/h, humedad específica en kg de vapor por kg de aire
seco (kg/kg) y humedad relativa en %. La interfaz muestra la humedad específica
en g/kg.

================================================================================
2. NODOS DE CADA ESTANCIA
================================================================================
Cada estancia se representa con dos nodos térmicos y un nodo de humedad:

  - Nodo de aire: masa de aire seco del volumen de la estancia, con su
    capacidad térmica C_aire = m_seco · (cp_aire + cp_vapor · w). Es el nodo que
    se mide como "temperatura seca" y el que intercambia calor con el exterior,
    con las estancias vecinas y con los equipos.

  - Nodo de masa: la masa constructiva acoplada al aire (suelo, techos,
    tabiques, mobiliario pesado), con capacidad C_masa = thermal_mass_j_m2k ·
    superficie en planta. No tiene temperatura superficial propia: es un único
    nodo de inercia. El acoplamiento con el aire es convectivo-radiativo y vale
    internal_coupling_w_m2k · INTERNAL_AREA_FACTOR · superficie en planta. Se
    supone un área interna efectiva de 3,5 veces la superficie en planta (suelo
    + techo + tabiques), de modo que el coeficiente por m² de suelo queda en el
    entorno de 25-30 W/m²K, coherente con la suma de convección y radiación de
    una habitación amueblada.

  - Nodo de humedad: la cantidad de vapor del aire, expresada como humedad
    específica w. La capacidad de humedad no es solo la del aire: los
    materiales adsorbentes (yeso, madera, textiles, papel) captan y ceden vapor
    y amortiguan las variaciones. Se modela multiplicando la masa de aire seco
    por hygroscopic_buffer_factor, que actúa como capacidad efectiva de vapor.
    Con 1,0 el recinto se comporta como aire puro; con 2,5 (valor habitual en
    una vivienda amueblada) una ganancia de vapor produce la mitad de salto de
    humedad específica que en aire desnudo. Este factor no cambia la cantidad
    de vapor generada: cambia cuánto se nota en la humedad del aire.

La temperatura de la masa y la humedad del aire son independientes: la masa no
adsorbe vapor en este modelo (el amortiguamiento higroscópico se aplica al nodo
de humedad mediante el factor anterior, no con un cuarto nodo).

================================================================================
3. INTEGRACIÓN TEMPORAL
================================================================================
La simulación avanza por horas (0-23) y, dentro de cada hora, por subpasos
configurables (por defecto 15 minutos, es decir, cuatro subpasos por hora).
Cada subpaso:

  1. Calcula las condiciones exteriores de la hora (temperatura, HR, radiación,
     viento) y las condiciones sol-aire de cada paño.
  2. Calcula el intercambio de aire y calor con las estancias vecinas.
  3. Calcula la ventilación exterior, las ganancias internas y solares, la
     calefacción y la deshumidificación.
  4. Integra el sistema acoplado aire-masa con la solución analítica exacta de
     dos nodos lineales (ver exact_2node_thermal_step), no con Euler. Esto evita
     que un subpaso demasiado largo con mucha ventilación produzca
     inestabilidad numérica o temperaturas negativas.
  5. Actualiza la humedad, descuenta la condensación superficial y reparte el
     calor latente.

La solución exacta de dos nodos es la razón por la que el resultado no depende
del tamaño de subpaso de forma apreciable, salvo por la variación de las
condiciones de contorno dentro de la hora, que se mantienen constantes.

================================================================================
4. ENVOLVENTE Y CONDICIONES DE CONTORNO
================================================================================
Cada cerramiento se resume en una transmitancia U y una superficie. No se
resuelve la conducción transitoria dentro del cerramiento: se supone régimen
estacionario en cada subpaso y la inercia se concentra en el nodo de masa
interior. Es una simplificación habitual en modelos zonales de este tamaño.

Muros exteriores: cada paño puede tener su orientación y su U (wall_groups).
La temperatura exterior de cada paño es la sol-aire:

    T_sol-aire = T_exterior + alfa · I_paño / h_ext - pérdida_cielo

con alfa = exterior_absorptance, h_ext = 25 W/m²K y una pérdida por radiación
nocturna de 2 K con radiación difusa baja y 0,5 K con radiación alta. La
irradiancia sobre el paño se obtiene con el modelo solar (posición del sol,
incidencia directa y difusa, albedo con solar_ground_reflectance).

Cubierta: igual, con la irradiancia sobre el plano inclinado definido por
roof_tilt_deg y roof_azimuth_deg.

Ventanas: U constante y temperatura exterior seca, sin sol-aire, porque el
vidrio tiene poca absortividad y su ganancia solar se contabiliza aparte como
ganancia interna (solar_factor, solar_shading_factor, área acristalada).

Suelo: el criterio es explícito y depende de la casilla "suelo en contacto con
el terreno" de cada estancia:

  - Si está marcada, el forjado es una solera y transfiere con el terreno a
    ground_temperature, usando floor_ground_u (si está vacía, floor_u). El
    terreno es un sumidero estable, no sigue la temperatura exterior.
  - Si no está marcada, el forjado separa de otro espacio. Ese espacio se
    asimila por defecto al aire exterior, con floor_u y la superficie
    floor_exposed_area (si es 0, la superficie en planta completa). Es la
    hipótesis conservadora en invierno: el piso de abajo sin calefacción se
    supone tan frío como la calle.
  - Si el usuario activa adjacent_air_enabled, ese espacio deja de ser el
    exterior y pasa a ser un aire a temperatura fija adjacent_air_temperature.
    Sirve para representar un edificio de varias plantas, donde el piso anexo
    suele estar a una temperatura intermedia, o una buhardilla. La misma
    temperatura se aplica al techo cuando no hay cubierta propia (roof_area = 0)
    y solo existe un forjado hacia el desván.

Techo: si roof_area > 0 hay cubierta y se usa la sol-aire de la cubierta. Si
roof_area = 0 pero roof_u > 0, se interpreta que la estancia tiene un forjado
superior y no una cubierta: la superficie es la superficie en planta y su
temperatura exterior es la del aire anexo si está activado, o la sol-aire de la
cubierta en caso contrario.

La UA total de la envolvente es la suma de muros, cubierta, suelo en terreno,
suelo expuesto y ventanas. Para condensación se calcula además la temperatura
superficial interior de cada cerramiento:

    T_si = T_aire - U · R_si · (T_aire - T_exterior_cerramiento)

con R_si = 0,13 m²K/W. Esta expresión es la del régimen estacionario con
resistencia superficial interior; es una estimación, no un cálculo de puentes
térmicos.

================================================================================
5. VENTILACIÓN E INFILTRACIÓN
================================================================================
Cada estancia tiene una renovación base air_changes_h (infiltración y
ventilación permanente) que se aplica siempre. Sobre ella:

  - La apertura de ventanas añade caudal según el modo (single_sided o cross),
    la fracción de apertura, la altura de apertura y el coeficiente de descarga.
    Con ΔT pequeño se usa una velocidad mínima para no anular el caudal.
  - La ventilación automática por humedad se activa solo si el aire exterior
    puede acercar la estancia a su consigna, es decir, si su humedad específica
    es menor que la de consigna. Si el exterior está más húmedo, ventilar
    empeoraría la humedad y el control no lo hace. El caudal adicional está
    limitado por ventilation_max_ach.
  - El aire exterior aporta o retira calor según la diferencia de entalpía
    sensible y vapor según la diferencia de humedad específica. La ventilación
    nunca se trata como una pérdida de calor fija.

================================================================================
6. INTERCAMBIO ENTRE ESTANCIAS
================================================================================
Cada conexión une dos estancias y tiene un tipo:

  - open: puerta abierta. Caudal por flotabilidad (diferencia de densidad entre
    las dos estancias) más una mezcla turbulenta mínima, más la fracción del
    caudal de ventana de cualquiera de las dos estancias que induce movimiento a
    través del hueco (ventilation_transfer_factor).
  - ajar: puerta entornada, con apertura efectiva pequeña.
  - closed_gap: puerta cerrada con rendija (apertura efectiva del 1,5 %).
  - closed: puerta totalmente cerrada. No hay caudal de aire, pero sí
    conducción a través de la hoja: U_hoja · ancho · alto, con U_hoja = 2,0
    W/m²K por defecto (door_u_w_m2k). Sin este término una puerta cerrada sería
    un aislamiento perfecto, lo que no es realista.
  - custom: caudal fijo en m³/h, sin flotabilidad.

La conducción por el tabique o la hoja se aplica como un acoplamiento lineal
entre las temperaturas de aire de las dos estancias (partition_ua_w_k o, para
puertas cerradas, la hoja). El intercambio de aire se resuelve con la misma
solución exponencial exacta que el resto del modelo, de modo que un caudal muy
grande entre dos estancias no produce oscilaciones. Los caudales y las
conductancias se limitan para que ningún subpaso pueda mover más del 90 % de la
masa o de la capacidad de un nodo.

================================================================================
7. GANANCIAS, EQUIPOS Y CONTROL
================================================================================
Ganancias internas: personas (sensible_gain_per_person_w y
moisture_per_person_g_h) e internal_gain_w de aparatos. La ocupación se define
por horas 0-23 con la hora final inclusiva; si el inicio es mayor que el fin,
el horario cruza la medianoche.

Ganancias solares: la radiación que atraviesa los huecos se reparte entre aire
y masa según solar_mass_fraction. La parte que va a la masa calienta el nodo de
inercia y no eleva inmediatamente la temperatura del aire; la parte que va al
aire sí. Este reparto es la forma de representar que el sol que entra por una
ventana incide en el suelo y los muros antes de calentar el aire.

Calefacción: si la estancia tiene calefacción disponible y su temperatura está
por debajo de la consigna, aporta heater_kw hasta alcanzarla. No modula: en
cada subpaso está encendida o apagada, y el tiempo de funcionamiento se acumula
en minutos. El tipo de calefacción decide el reparto de pérdidas y el vapor
aportado: butano sin evacuación añade combustion_moisture_g_kwh por kWh
consumido; con evacuación exterior no; eléctrica y bomba de calor no añaden
vapor. La bomba de calor consume heater_kw / heat_pump_cop.

Deshumidificador: extrae agua solo si la humedad específica supera la consigna
y su capacidad efectiva (dehumidifier_l_day corregida por temperatura y HR)
lo permite. Su consumo eléctrico heater se contabiliza con
dehumidifier_power_kw y su aportación térmica con dehumidifier_heat_factor; el
calor latente de la condensación se suma aparte.

Consignas de humedad: la consigna es de humedad relativa a la temperatura
objetivo (target_rh a target_temperature), no a la temperatura real. Se
convierte una sola vez en humedad específica de referencia. La razón es que la
humedad absoluta es la magnitud que se conserva y la que determina el confort y
el riesgo de moho al calentar; una consigna de HR a la temperatura real haría
que una estancia fría pidiera deshumidificación permanente aunque su aire
estuviera seco. Como protección adicional existe max_rh_actual: un techo de HR
medido a la temperatura real, que activa la deshumidificación si, aun siendo
correcta la humedad absoluta, la estancia está tan fría que su HR real es
excesiva. Con 0 se desactiva.

================================================================================
8. CONDESACIÓN SUPERFICIAL
================================================================================
Para cada cerramiento se calcula T_si y se compara la humedad específica del
aire con la de saturación a T_si. Si w > w_sat(T_si), se estima un flujo de
condensación por difusión con la analogía de Lewis:

    m_cond = beta · A · (w - w_sat(T_si)),  beta = 0,003 kg/m²s

La masa condensada se limita para no llevar el aire por debajo de la saturación
de la superficie más fría. El calor latente liberado se reparte entre masa y
aire según surface_latent_mass_fraction. La condensación se acumula por hora y
se muestra como gramos y como proporción del total diario. El modelo detecta
condensación, no la cantidad exacta: beta es una constante de ingeniería y la
difusión real depende del material y de la película superficial.

================================================================================
9. PERFILES HORARIOS POR ESTANCIA
================================================================================
Cada estancia puede definir, para cada hora 0-23, una temperatura objetivo, una
HR objetivo y la disponibilidad de calefacción, deshumidificador y ventilación.
Un valor vacío hereda el de la estancia y, si tampoco existe, el global. Así se
puede limitar la calefacción a unas horas, apagar el deshumidificador de noche o
bajar la consigna en horas sin ocupación sin duplicar estancias.

================================================================================
10. SIMPLIFICACIONES Y LÍMITES
================================================================================
- Un solo nodo de masa por estancia: no hay estratificación vertical ni
  temperatura superficial distinta por orientación.
- Conducción estacionaria en los cerramientos: no se modela el desfase térmico
  dentro del muro, solo la inercia interior.
- La humedad de la masa no se resuelve: el amortiguamiento higroscópico es un
  factor de capacidad, no una isoterma de adsorción.
- El aire anexo, si se activa, es isotermo: no se realimenta con la estancia.
- Los puentes térmicos no se modelan por separado; deben incluirse en la U.
- La radiación solar se calcula con un modelo de cielo claro corregido por
  nubosidad; no sustituye a un fichero horario medido.

IMPORTANTE:
Los valores geométricos iniciales son ejemplos heredados/adaptados, no una
caracterización validada de una vivienda real. Deben revisarse antes de usar
los resultados para tomar decisiones constructivas o energéticas.
"""

import calendar
import copy
import functools
import json
import logging
import math
import linecache
import os
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:  # Python 3.9 o posterior.
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python 3.8 con backports.zoneinfo
    try:
        from backports.zoneinfo import ZoneInfo
    except ImportError:
        ZoneInfo = None

LOGGER = logging.getLogger("perdterm")

CONFIG_FILE = "vivienda_config.json"

# Version del esquema de configuracion. Ver migrate_config().
CONFIG_VERSION = 2


def parse_iso_datetime(value):
    """
    Convierte una marca temporal ISO 8601 en datetime.

    datetime.fromisoformat de Python 3.8 no admite el sufijo Z ni fracciones
    de más de seis dígitos, que sí aparecen en perfiles descargados y en CSV
    exportados por otras herramientas. Se normaliza aquí una sola vez para
    que el programa funcione igual en Python 3.8 y en versiones posteriores.
    """

    text = str(value).strip()

    if not text:
        raise ValueError("Marca temporal vacía.")

    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"

    match = re.match(r"^(.*?\.\d{6})\d+(.*)$", text)

    if match:
        text = match.group(1) + match.group(2)

    return datetime.fromisoformat(text)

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
    "config_version": CONFIG_VERSION,
    "pressure_pa": 101325.0,
    "target_temperature": 20.0,
    "target_rh": 60.0,
    # Techo de HR a la temperatura real; 0 lo desactiva.
    "max_rh_actual": 70.0,
    "initial_temperature": 18.0,
    "initial_rh": 85.0,
    "people": 1,
    # Horas 0-23. La hora final es la ultima hora ocupada (inclusiva).
    # Si el inicio es mayor que el fin, el horario cruza la medianoche.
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
    # Absortancia solar de la cara exterior de muros y cubierta. Decide cuánto
    # sube la temperatura sol-aire con la radiación incidente (0,3 en colores
    # claros; 0,85-0,9 en superficies negras o pizarra).
    "exterior_absorptance": 0.55,
    # Temperatura del terreno a la que transfiere una solera. El terreno no
    # sigue la temperatura exterior: actúa como sumidero estable, amortiguado
    # y desfasado respecto al aire. 14 °C es un valor habitual en clima
    # templado a poca profundidad.
    "ground_temperature": 14.0,

    # --- Aire al otro lado de un forjado horizontal ----------------------
    # Una estancia que no está en contacto con el terreno (o cuyo techo da a
    # un desván) separa su aire interior de otro espacio a través de un
    # forjado. Por defecto ese espacio se asimila al aire exterior, que es la
    # hipótesis conservadora en invierno. Si adjacent_air_enabled es True, se
    # trata como un aire a temperatura fija, útil para representar el piso
    # anexo de un edificio de varias plantas o una buhardilla, que suelen
    # estar más calientes que el exterior. La temperatura es isoterma: no se
    # realimenta con la estancia ni con el clima.
    "adjacent_air_enabled": False,
    "adjacent_air_temperature": 18.0,

    # Parámetros del modelo extendido (2N + Buffering + Condensación en vidrios)
    "hygroscopic_buffer_factor": 2.5,      # Multiplicador de capacidad higroscópica (1.0 = solo aire, 2.5 = típico amueblado/yeso)
    "internal_coupling_w_m2k": 8.0,        # Coeficiente convectivo-radiativo aire <-> masa térmica (W/m²K)
    "solar_mass_fraction": 0.60,           # Fracción de ganancia solar que absorbe directamente la masa (suelo/muros)
    "surface_latent_mass_fraction": 0.65,  # Fracción del calor de condensación superficial que recibe la masa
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
            "people": 0,
            "internal_gain_w": 0.0,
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
    "timezone_name": None,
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

# ---------------------------------------------------------------------------
# PRESETS COMPARTIDOS POR EL MOTOR Y LA INTERFAZ
# ---------------------------------------------------------------------------
# Viven en el motor para que la interfaz, los tests y cualquier script de
# lotes usen exactamente los mismos valores de referencia.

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

# La solera en contacto con el terreno NO es un forjado suspendido: el
# terreno no está a la temperatura del aire y su resistencia depende del
# perímetro y de la forma en planta (ISO 13370). Por eso tiene su propia
# lista y no una copia de la del suelo expuesto.
#
# Los valores son orientativos para una vivienda de tamaño medio, con un
# factor de forma habitual B' = A / (0,5 P) entre 4 y 6 m. Cuanto mayor es
# la solera, más pesa el terreno y menor es la U equivalente; cuanto más
# alargada, más pesa el borde y mayor es la U. El usuario puede escribir
# cualquier otro valor.
U_VALUE_PRESETS["floor_ground_u"] = {
    "Solera sin aislamiento": 0.90,
    "Solera con aislamiento 4 cm": 0.50,
    "Solera con aislamiento 8 cm": 0.35,
    "Solera con aislamiento 12 cm": 0.28,
    "Solera ventilada": 0.60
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

# CONEXIONES ENTRE ESTANCIAS
# Geometría y apertura de referencia por tipo de conexión. El usuario puede
# sobrescribir ancho, alto, apertura efectiva, coeficiente de descarga y la U
# de la hoja en cada conexión desde la pestaña de conexiones; estos valores
# solo se usan cuando la conexión no trae el suyo.
DOOR_DEFAULTS = {
    "open": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 1.0,
        "discharge_coefficient": 0.62,
        "door_u_w_m2k": 2.0
    },
    "ajar": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 0.12,
        "discharge_coefficient": 0.62,
        "door_u_w_m2k": 2.0
    },
    "closed_gap": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 0.015,
        "discharge_coefficient": 0.62,
        "door_u_w_m2k": 2.0
    },
    "closed": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 0.0,
        "discharge_coefficient": 0.62,
        "door_u_w_m2k": 2.0
    },
    "custom": {
        "width_m": 0.82,
        "height_m": 2.03,
        "opening_factor": 1.0,
        "discharge_coefficient": 0.62,
        "door_u_w_m2k": 2.0
    }
}

# Transmitancia de una hoja de puerta interior cerrada (W/m²K). Una puerta
# maciza de 4 cm ronda 2,0; una puerta ligera o con hueco, 2,5-3,0. Es el
# valor de referencia de DOOR_DEFAULTS y el que se aplica si una conexión
# antigua no trae door_u_w_m2k.
DOOR_LEAF_U = 2.0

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

GRAVITY = 9.80665


def clamp(value, low, high):
    """Limita un valor al intervalo cerrado [low, high]."""
    return max(low, min(high, value))


def partition_air_temperature(config, exterior_temperature):
    """
    Temperatura del aire que hay al otro lado de un forjado horizontal.

    Se usa para el suelo de una estancia que no está en contacto con el
    terreno y para el techo de una estancia que no tiene cubierta propia
    (roof_area = 0): en ambos casos el cerramiento separa del piso de abajo,
    del piso de arriba o de una buhardilla, no directamente del clima.

    La configuración decide entre dos hipótesis:

      - adjacent_air_enabled = False (por defecto): ese espacio se asimila al
        aire exterior. Es la hipótesis conservadora en invierno y la que
        reproduce el comportamiento de una vivienda sobre un bajo sin
        calefacción.
      - adjacent_air_enabled = True: se usa adjacent_air_temperature, una
        temperatura fija. Representa un edificio de varias plantas, donde el
        piso anexo está a una temperatura intermedia, o un desván cerrado.

    El aire anexo es isotermo: no intercambia con el clima ni se realimenta
    con la estancia. Es una condición de contorno, no un nodo del modelo.
    """

    if bool(config.get("adjacent_air_enabled", False)):
        default = DEFAULT_CONFIG["adjacent_air_temperature"]
        return float(config.get("adjacent_air_temperature", default))
    return float(exterior_temperature)


def occupancy_hours(start, end):
    """
    Conjunto de horas con ocupación (0-23).

    Convención horaria: el día se numera de 0 a 23. La hora 23 abarca desde
    las 23:00 hasta las 23:59:59. La hora final es inclusiva, de modo que
    start == end ocupa exactamente una hora y 0-23 cubre el día completo.

    Si el inicio es mayor que el fin, el horario cruza la medianoche
    (por ejemplo, 22-7 ocupa de las 22:00 a las 07:59).
    """
    start = int(start) % 24
    end = int(end) % 24
    if start <= end:
        return set(range(start, end + 1))
    return set(range(start, 24)) | set(range(0, end + 1))


def occupancy_description(start, end):
    """Texto legible del horario de ocupación, para mensajes e informes."""
    hours = occupancy_hours(start, end)
    return "horas %s (%d h)" % (
        ", ".join("%02d" % hour for hour in sorted(hours)),
        len(hours),
    )


# ---------------------------------------------------------------------------
# PSICROMETRIA
# ---------------------------------------------------------------------------

class Psychrometrics:
    """Funciones psicrométricas. SI: Pa, kg/kg de aire seco, °C y kJ/kg."""
    P_ATM = 101325.0
    RHO_AIR = 1.20
    CP_AIR = 1006.0
    CP_VAPOUR = 1860.0
    MOLECULAR_RATIO = 0.621945
    r_dry = 287.055
    r_vapour = 461.495
    SECONDS_PER_HOUR = 3600.0
    # W por cada m³/h de ventilación y cada K. Igual a rho·cp/3600.
    VENT_HEAT_W_PER_M3H_K = RHO_AIR * CP_AIR / SECONDS_PER_HOUR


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
        return Psychrometrics.MOLECULAR_RATIO * pv / (pressure - pv)

    def relative_humidity(self, t_c, w, pressure=P_ATM):
        w = max(0.0, float(w))
        if self.coolprop:
            try:
                return max(0.0, min(100.0, 100.0 * float(
                    self._ha("R", "T", t_c + 273.15, "P", pressure, "W", w))))
            except Exception:
                pass
        pv = pressure * w / (Psychrometrics.MOLECULAR_RATIO + w)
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
        pv = pressure * w / (Psychrometrics.MOLECULAR_RATIO + w)
        # Inversión numérica robusta de la presión de saturación.
        lo, hi = -80.0, 80.0
        for _ in range(60):
            mid = (lo + hi) / 2.0
            if self.saturation_pressure_pa(mid) < pv:
                lo = mid
            else:
                hi = mid
        return (lo + hi) / 2.0

    @staticmethod
    def air_density(temperature, humidity_ratio, pressure):
        """Densidad aproximada del aire húmedo, kg/m³."""
        t_k = temperature + 273.15

        pv = pressure * humidity_ratio / (Psychrometrics.MOLECULAR_RATIO + humidity_ratio)
        p_dry = max(100.0, pressure - pv)

        return (
            p_dry / (Psychrometrics.r_dry * t_k) +
            pv / (Psychrometrics.r_vapour * t_k)
        )

    @staticmethod
    def dry_air_mass(volume, temperature, humidity_ratio, pressure):
        """
        Masa aproximada de aire seco de una estancia.

        Se obtiene a partir de la ecuación de gas ideal para el aire seco.
        La aproximación es suficiente para el balance de humedad del modelo.
        """
        t_k = temperature + 273.15

        pv = pressure * humidity_ratio / (Psychrometrics.MOLECULAR_RATIO + humidity_ratio)
        p_dry = max(100.0, pressure - pv)

        return max(0.01, p_dry * volume / (Psychrometrics.r_dry * t_k))

    def saturation_humidity_ratio(self, temperature, pressure):
        """Humedad específica de saturación, kg/kg aire seco."""
        return self.humidity_ratio(temperature, 100.0, pressure)

    def wet_bulb_temperature_c(self, temperature,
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

        w_sat = self.humidity_ratio(
            t,
            100.0,
            pressure
        )

        if w >= w_sat:
            return t

        # CoolProp: B representa la temperatura de bulbo húmedo.
        if getattr(self, "coolprop", False):

            try:
                return float(
                    self._ha(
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

            w_sat_wb = self.humidity_ratio(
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

    def latent_heat_vaporization_j_kg(self, temperature_c):
        """Calor latente de vaporización del agua en función de T (J/kg)."""
        return max(2200000.0, (2501.0 - 2.326 * float(temperature_c)) * 1000.0)

    @staticmethod
    def atmospheric_pressure_from_altitude(altitude_m):
        """Presión atmosférica estándar (Pa) según altitud sobre el nivel del mar (m)."""
        h = clamp(float(altitude_m), -500.0, 9000.0)
        return 101325.0 * ((1.0 - 2.25577e-5 * h) ** 5.25588)

# ---------------------------------------------------------------------------
# MODELO FISICO MULTIESTANCIA
# ---------------------------------------------------------------------------

class Room:
    R_SI = 0.13
    BETA_LEWIS = 0.0030
    H_EXT = 25.0
    INTERNAL_AREA_FACTOR = 3.5
    DEFAULT_THERMAL_MASS = 100000.0

    def __init__(self, data):
        self.data = data

    def __getitem__(self, key):
        return self.data[key]

    def __setitem__(self, key, value):
        self.data[key] = value

    def get(self, key, default=None):
        return self.data.get(key, default)

    def get_param(self, config, key, default=None):
        """Valor propio de la estancia o, si no existe, el global."""
        value = self.get(key)
        if value is not None and value != "":
            return value
        return config.get(key, default)

    def hourly_slot(self, hour):
        """
        Franja horaria propia de la estancia (0-23).

        Estructura en la configuración:
            "hourly_profile": {
                "slots": [ {...}, ... 24 elementos ... ]
            }

        Cada franja admite target_temperature, target_rh, heater_available,
        dehumidifier_available y ventilation_available. Un valor ausente o
        vacío hereda el de la estancia y, si tampoco existe, el global.
        """
        profile = self.get("hourly_profile")
        if not isinstance(profile, dict):
            return {}
        slots = profile.get("slots")
        if not isinstance(slots, list) or len(slots) != 24:
            return {}
        slot = slots[int(hour) % 24]
        return slot if isinstance(slot, dict) else {}

    def hour_param(self, config, key, hour, default=None):
        """Valor de una franja horaria con herencia estancia -> global."""
        value = self.hourly_slot(hour).get(key)
        if value is not None and value != "":
            return value
        return self.get_param(config, key, default)

    def volume(self):
        """Volumen de una estancia en m³."""
        return max(0.1, float(self["height"]) * float(self["floor_area"]))

    def window_area_total(self):
        """
        Devuelve la superficie total de los huecos acristalados.

        Si existen grupos de ventanas, suma sus superficies.
        Para configuraciones antiguas utiliza window_area.
        """

        groups = self.get("window_groups")

        if isinstance(groups, list) and groups:
            return sum(
                max(0.0, float(group.get("area_m2", 0.0)))
                for group in groups
            )
        return max(0.0, float(self.get("window_area", 0.0)))

    def floor_ground_area(self):
        """
        Superficie de suelo en contacto con el terreno (m²).

        La casilla floor_against_ground de la estancia decide el criterio:

          - marcada: el forjado es una solera y toda la superficie en planta
            transfiere con el terreno a ground_temperature;
          - desmarcada: no hay superficie en contacto con el terreno (0 m²) y
            la transferencia se resuelve con el aire del espacio anexo.

        La superficie se toma de floor_area y no de floor_exposed_area porque
        una solera ocupa necesariamente toda la planta de la estancia.
        """

        if not bool(self.get("floor_against_ground", True)):
            return 0.0
        return max(0.0, float(self.get("floor_area", 0.0) or 0.0))

    def floor_exposed_area_effective(self):
        """
        Superficie de forjado que separa del aire anexo o del exterior (m²).

        Es la superficie que se usa cuando la estancia NO está en contacto con
        el terreno. El forjado da a un espacio que, según la configuración
        general, se asimila al aire exterior (hipótesis conservadora) o a un
        aire anexo a temperatura fija (ver partition_air_temperature).

        Si el usuario ha indicado una floor_exposed_area concreta se respeta;
        si vale 0 se usa la superficie en planta completa, que es el caso
        habitual de un forjado que ocupa toda la estancia.
        """

        if bool(self.get("floor_against_ground", True)):
            return 0.0
        area = max(0.0, float(self.get("floor_exposed_area", 0.0) or 0.0))
        if area > 0.0:
            return area
        return max(0.0, float(self.get("floor_area", 0.0) or 0.0))

    def is_partition_ceiling(self):
        """
        Indica si el techo es un forjado hacia otro espacio y no una cubierta.

        Se interpreta que hay cubierta cuando roof_area > 0: la estancia tiene
        una superficie de cubierta propia y el clima actúa sobre ella. Si
        roof_area = 0 pero roof_u > 0, la estancia está bajo un forjado
        superior (desván, piso de arriba) y no bajo la cubierta: el área se
        toma de la superficie en planta y la temperatura del otro lado es la
        del aire anexo.
        """

        roof_area = float(self.get("roof_area", 0.0) or 0.0)
        roof_u = float(self.get("roof_u", 0.0) or 0.0)
        return roof_area <= 0.0 and roof_u > 0.0

    def roof_area_effective(self):
        """
        Superficie de techo que separa del exterior o del espacio anexo (m²).

        Se usa roof_area si es positiva y, si no, la superficie en planta. La
        temperatura al otro lado la decide el motor: sol-aire de la cubierta
        si hay cubierta, o aire anexo si el techo es solo un forjado.
        """

        area = max(0.0, float(self.get("roof_area", 0.0) or 0.0))
        if area > 0.0:
            return area
        return max(0.0, float(self.get("floor_area", 0.0) or 0.0))

    def wall_panels(self):
        """Devuelve las superficies de muro exterior y sus U/orientaciones."""
        groups = self.get("wall_groups")
        if isinstance(groups, list) and groups:
            panels = []
            for group in groups:
                area = max(0.0, float(group.get("area_m2", 0.0)))
                u_value = max(0.0, float(group.get("u_value", self.get("wall_u", 0.0))))
                orientation = group.get("orientation", "AVERAGE")
                if area > 0.0 and u_value > 0.0:
                    panels.append((area, u_value, orientation))
            return panels

        area = max(0.0, float(self.get("wall_area", 0.0)))
        u_value = max(0.0, float(self.get("wall_u", 0.0)))
        if area <= 0.0 or u_value <= 0.0:
            return []
        return [(area, u_value, self.get("wall_orientation", "AVERAGE"))]

    def wall_surface_external_conditions(self, config, weather, day_offset=0):
        """Devuelve (área, U, T_sol-aire) por cada paño exterior."""
        tout = float(weather["temperature"])
        ghi = max(0.0, float(weather.get("solar", 0.0)))
        hour = int(weather.get("hour", 12))
        dni = weather.get("dni")
        dhi = weather.get("dhi")
        timestamp = weather.get("timestamp")
        alpha_ext = clamp(float(config.get("exterior_absorptance", 0.55)), 0.0, 1.0)
        sky_loss_k = 2.0 if ghi < 5.0 else 0.5

        result = []
        for area, u_value, orientation in self.wall_panels():
            irradiance = solar_irradiance_on_vertical_facade(
                ghi, hour, orientation, config, day_offset, dni, dhi, timestamp
            )
            t_sol_air = tout + alpha_ext * irradiance / max(1.0, self.H_EXT) - sky_loss_k
            result.append((area, u_value, t_sol_air))
        return result

    def envelope_breakdown(self):
        """
        Desglose de la envolvente por cerramiento, para auditar el modelo.

        Devuelve un diccionario con el área, la transmitancia y la
        conductancia de cada componente, más el total. Es la misma cuenta que
        usa el balance térmico, de modo que la tabla de la interfaz y los
        resultados no pueden discrepar: envelope_ua() suma este desglose.

        Componentes:

          - Muros: suma de los paños de wall_panels(), con su U ponderada.
          - Ventanas: superficie total de huecos por su U.
          - Solera: superficie en contacto con el terreno por la U de solera.
            Si la U de solera está vacía se hereda la U del suelo expuesto,
            que es el comportamiento histórico.
          - Forjado expuesto: superficie que da al aire anexo por su U.
          - Techo: superficie de techo (o, si no hay, la superficie en planta)
            por su U. Incluye tanto la cubierta como el forjado superior.
        """

        panels = self.wall_panels()
        wall_area = sum(area for area, _u, _o in panels)
        wall_ua = sum(area * u for area, u, _o in panels)
        wall_u = (wall_ua / wall_area) if wall_area > 0.0 else 0.0

        window_area = self.window_area_total()
        window_u = max(0.0, float(self.get("window_u", 0.0)))

        floor_u_exposed = max(0.0, float(self.get("floor_u", 0.0)))
        raw_ground_u = self.get("floor_ground_u")
        floor_ground_u = (
            floor_u_exposed
            if raw_ground_u in (None, "")
            else max(0.0, float(raw_ground_u))
        )
        ground_area = self.floor_ground_area()
        exposed_area = self.floor_exposed_area_effective()

        roof_area = self.roof_area_effective()
        roof_u = max(0.0, float(self.get("roof_u", 0.0)))

        return {
            "wall_area_m2": wall_area,
            "wall_u_w_m2k": wall_u,
            "wall_ua_w_k": wall_ua,
            "window_area_m2": window_area,
            "window_u_w_m2k": window_u,
            "window_ua_w_k": window_area * window_u,
            "floor_ground_area_m2": ground_area,
            "floor_ground_u_w_m2k": floor_ground_u,
            "floor_ground_ua_w_k": ground_area * floor_ground_u,
            "floor_exposed_area_m2": exposed_area,
            "floor_exposed_u_w_m2k": floor_u_exposed,
            "floor_exposed_ua_w_k": exposed_area * floor_u_exposed,
            "roof_area_m2": roof_area,
            "roof_u_w_m2k": roof_u,
            "roof_ua_w_k": roof_area * roof_u,
            "total_ua_w_k": (
                window_area * window_u
                + wall_ua
                + roof_area * roof_u
                + ground_area * floor_ground_u
                + exposed_area * floor_u_exposed
            )
        }

    def envelope_ua(self):
        """
        Calcula la conductancia térmica de la envolvente,
        sin incluir la ventilación, en W/K.

        Se apoya en envelope_breakdown() para que exista una sola definición
        de la UA: la que se muestra en la pestaña de datos del modelo y la que
        entra en el balance son literalmente la misma suma.
        """
        return self.envelope_breakdown()["total_ua_w_k"]

    def total_capacity(self, thermal_mass_override=None):
        """Capacidad térmica efectiva de la estancia, J/K."""
        vol = self.volume()
        mass_area = (
            float(self.get("thermal_mass_j_m2k", self.DEFAULT_THERMAL_MASS))
            if thermal_mass_override is None
            else float(thermal_mass_override)
        )
        return (
            Psychrometrics.RHO_AIR * Psychrometrics.CP_AIR * vol
            + max(0.0, mass_area) * float(self["floor_area"])
        )

    def air_capacity(self, temperature, humidity_ratio, pressure):
        """Capacidad térmica exclusivamente del aire húmedo de la estancia (J/K)."""
        dry_mass = Psychrometrics.dry_air_mass(
            self.volume(), temperature, humidity_ratio, pressure
        )
        cp_moist = Psychrometrics.CP_AIR + Psychrometrics.CP_VAPOUR * max(0.0, float(humidity_ratio))
        return max(100.0, dry_mass * cp_moist)

    def mass_capacity(self, thermal_mass_override=None):
        """Capacidad térmica de la masa constructiva (muros/forjados) de la estancia (J/K)."""
        mass_area = (
            float(self.get("thermal_mass_j_m2k", self.DEFAULT_THERMAL_MASS))
            if thermal_mass_override is None
            else float(thermal_mass_override)
        )
        return max(1000.0, max(0.0, mass_area) * float(self["floor_area"]))

    def internal_coupling_ua(self, config):
        """
        Conductancia de acoplamiento convectivo-radiativo entre el aire interior
        y la masa térmica envolvente (W/K). Se estima el área interna efectiva
        como ~3.5 veces la superficie en planta (suelo + techo + tabiques).
        """
        h_int = max(
            0.5,
            float(
                self.get_param(
                    config,
                    "internal_coupling_w_m2k",
                    config.get("internal_coupling_w_m2k", 8.0)
                )
            )
        )
        internal_area = self.INTERNAL_AREA_FACTOR * float(self["floor_area"])
        return h_int * internal_area

    def occupancy(self, config, hour):
        """Número de personas presentes en la estancia a una hora dada.

        Convención horaria 0-23 con hora final inclusiva (ver occupancy_hours).
        La hora 23 representa el intervalo 23:00-23:59:59, de modo que no
        existe la hora 24: el día completo se expresa como 0-23.

        Si la hora de inicio es mayor que la de fin, el horario cruza
        la medianoche (por ejemplo, de 22 h a 7 h). Inicio igual a fin
        ocupa una única hora.
        """
        people_override = self.get("_people_override")
        if people_override is not None:
            return max(0, int(people_override))

        start = int(config.get("occupancy_start", DEFAULT_CONFIG["occupancy_start"]))
        end = int(config.get("occupancy_end", DEFAULT_CONFIG["occupancy_end"]))
        hour = int(hour) % 24

        if hour not in occupancy_hours(start, end):
            return 0

        return max(0, int(self.get("people", 0)))

    def solar_gain_w(self, weather, config, hour=None, day_offset=0):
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
            ghi = max(0.0, float(weather.get("solar", 0.0)))
            dni = weather.get("dni")
            dhi = weather.get("dhi")
            timestamp = weather.get("timestamp")
            solar_hour = int(weather.get("hour", 0 if hour is None else hour))
        else:

            # Compatibilidad con llamadas antiguas.
            ghi = max(0.0, float(weather))
            dni = None
            dhi = None
            timestamp = None
            solar_hour = 0 if hour is None else int(hour)

        groups = self.get("window_groups")
        if not isinstance(groups, list) or not groups:

            # Compatibilidad con estancias configuradas anteriormente.
            groups = [
                {
                    "orientation": "AVERAGE",
                    "area_m2": self.get("window_area", 0.0),
                    "g_factor": config.get("solar_factor", 0.55),
                    "shade_factor": config.get("solar_shading_factor", 1.0)
                }
            ]

        glazing_factor = clamp(
            float(config.get("solar_glazing_area_factor", 0.90)), 0.0, 1.0
        )

        total_solar_w = 0.0

        for group in groups:
            area = max(0.0, float(group.get("area_m2", 0.0)))
            g_factor = clamp(
                float(group.get("g_factor", config.get("solar_factor", 0.55))),
                0.0, 1.0
            )
            shade_factor = clamp(
                float(group.get("shade_factor", config.get("solar_shading_factor", 1.0))),
                0.0, 1.0
            )
            orientation = group.get("orientation", "AVERAGE")

            facade_irradiance = solar_irradiance_on_vertical_facade(
                ghi, solar_hour, orientation, config, day_offset, dni, dhi, timestamp
            )
            effective_glazing_area = area * glazing_factor
            total_solar_w += (
                effective_glazing_area * g_factor * shade_factor * facade_irradiance
            )

        return max(0.0, total_solar_w)

    def effective_base_ach(self, t_indoor, tout, wind_speed):
        """
        Infiltración base variable con el tiro térmico (|ΔT|) y la velocidad del viento,
        anclada al ACH nominal en condiciones de referencia (ΔT = 10 K, v = 2.5 m/s).
        """
        ach_nom = max(0.0, float(self.get("air_changes_h", 0.0)))
        if ach_nom <= 0.0:
            return 0.0

        delta_t = abs(float(t_indoor) - float(tout))
        v = max(0.0, float(wind_speed))

        # Modelo de cuadratura Sherman-Grimsrud normalizado
        ref_term = math.sqrt(0.015 * 10.0 + 0.025 * (2.5 ** 2))
        curr_term = math.sqrt(0.015 * delta_t + 0.025 * (v ** 2))
        factor = clamp(curr_term / max(1e-6, ref_term), 0.35, 2.5)

        return ach_nom * factor

    def window_airflow(self, weather, t_indoor=None):
        """
        Caudal de ventilación natural por ventanas (m³/h) usando las claves nativas
        de la estancia (windows_open, window_area / grupos windows,
        window_discharge_coefficient) y el modelo de hueco único de Phaff y De Gids.

        Si existe un caudal personalizado, tiene prioridad.

        En caso contrario, calcula el caudal a partir de la superficie efectiva
        de apertura, la velocidad del viento y el tiro térmico, sin factores
        auxiliares desconectados de la interfaz.

        Es una aproximación simplificada. No resuelve presiones de fachada
        ni diferencias de presión por altura.

        - Modo 'single_sided' (defecto): fórmula empírica de Phaff y De Gids
          combinando viento y tiro térmico en cuadratura, con la altura
          efectiva de apertura h = window_open_height * window_open_ratio.
        - Modo 'cross': ventilación cruzada simplificada si hay huecos en
          fachadas opuestas.
        """
        if not self.get("windows_open", False):
            return 0.0

        custom_flow = self.get("window_airflow_m3_h")
        if custom_flow is not None:
            return max(0.0, float(custom_flow))

        total_win_area = self.window_area_total()
        open_ratio = clamp(float(self.get("window_open_ratio", 0.5)), 0.0, 1.0)
        area = total_win_area * open_ratio
        if area <= 0.0:
            return 0.0

        wind_speed = max(0.0, float(weather.get("wind_speed_m_s", 0.0)))

        tout = float(weather.get("temperature", 15.0))
        tin = float(t_indoor) if t_indoor is not None else tout
        delta_t = abs(tin - tout)

        # Altura efectiva: la fracción de apertura reduce tanto la superficie
        # como la altura libre del hueco (el marco superior no se abre).
        open_height = max(0.2, float(self.get("window_open_height", 1.2)))
        effective_height = max(0.1, open_height * open_ratio)
        vent_mode = self.get("window_ventilation_mode", "single_sided")

        if vent_mode == "cross":
            cd = clamp(float(self.get("window_discharge_coefficient", 0.60)), 0.05, 1.0)
            q_m3_s = cd * area * wind_speed * 0.5
        else:
            # Phaff & De Gids: viento y tiro térmico en cuadratura
            c1, c2, c3 = 0.001, 0.0035, 0.01
            v_eff = math.sqrt(
                c1 * (wind_speed ** 2) + c2 * effective_height * delta_t + c3
            )
            q_m3_s = 0.5 * area * v_eff

        return max(0.0, q_m3_s * 3600.0)

    def envelope_conductance_and_equivalent_temp(self, config, weather,
                                                 day_offset=0,
                                                 wall_conditions=None):
        """
        Calcula UA de la envolvente (W/K), su temperatura exterior equivalente
        ponderada por conductancia y las temperaturas de contorno de cada tipo
        de cerramiento.

        El motor no resuelve cada cerramiento por separado en el balance
        térmico: agrupa todos los flujos en una sola conductancia UA y una sola
        temperatura equivalente T_eq tal que UA · (T_aire - T_eq) reproduzca
        exactamente la suma de flujos. Eso mantiene el sistema de dos nodos
        lineal y permite integrarlo de forma analítica.

        Temperaturas de contorno empleadas:

          - Muros: sol-aire de cada paño, ponderada por área · U.
          - Cubierta con roof_area > 0: sol-aire de la cubierta.
          - Techo sin cubierta propia (roof_area = 0, roof_u > 0): es un
            forjado hacia un espacio anexo. Su temperatura es la del aire
            anexo si adjacent_air_enabled está activo y, si no, la sol-aire de
            la cubierta, que es la hipótesis anterior.
          - Suelo con floor_against_ground: ground_temperature, un sumidero
            estable que no sigue el clima.
          - Suelo sin contacto con el terreno: temperatura del aire anexo
            (exterior por defecto), vía partition_air_temperature.
          - Ventanas: temperatura seca exterior, sin sol-aire, porque su
            ganancia solar se contabiliza como ganancia interna.

        wall_conditions permite reutilizar las condiciones de los paños ya
        calculadas en el mismo subpaso (el cálculo solar es el más caro).
        """
        tout = float(weather["temperature"])
        ghi = max(0.0, float(weather.get("solar", 0.0)))
        alpha_ext = clamp(float(config.get("exterior_absorptance", 0.55)), 0.0, 0.95)
        sky_loss_k = 2.0 if ghi < 5.0 else 0.5

        # La cubierta puede ser horizontal o inclinada; su azimut solo afecta
        # cuando tilt_deg es distinto de cero.
        roof_irradiance = solar_irradiance_on_tilted_plane(
            ghi, int(weather.get("hour", 12)),
            float(self.get("roof_tilt_deg", 0.0)),
            float(self.get("roof_azimuth_deg", 180.0)),
            config, day_offset, weather.get("dni"), weather.get("dhi"), weather.get("timestamp")
        )
        t_sol_air_roof = tout + alpha_ext * roof_irradiance / max(1.0, self.H_EXT) - sky_loss_k

        if wall_conditions is None:
            wall_conditions = self.wall_surface_external_conditions(
                config, weather, day_offset
            )
        ua_wall = sum(area * u_value for area, u_value, _ in wall_conditions)
        weighted_wall_t = sum(area * u_value * t_sa for area, u_value, t_sa in wall_conditions)
        t_sol_air_wall = weighted_wall_t / ua_wall if ua_wall > 1e-9 else tout

        # Temperatura del terreno. Es una condición de contorno estable: el
        # terreno a poca profundidad no sigue la temperatura del aire, sino su
        # media anual amortiguada y desfasada.
        t_ground = float(config.get("ground_temperature", 0.65 * 14.0 + 0.35 * tout))
        t_floor_ground = t_ground

        # Temperatura del espacio que hay al otro lado de un forjado
        # horizontal: aire exterior por defecto, o aire anexo a temperatura
        # fija si el usuario lo ha declarado. Se aplica al suelo sin contacto
        # con el terreno y al techo cuando es solo un forjado (sin cubierta).
        t_adjacent = partition_air_temperature(config, tout)
        t_floor_exposed = t_adjacent
        if self.is_partition_ceiling() and bool(config.get("adjacent_air_enabled", False)):
            t_roof_ext = t_adjacent
        else:
            # Sin aire anexo declarado se conserva la hipótesis de cubierta
            # sol-aire, incluso cuando el área se toma de la superficie en
            # planta, para no alterar los resultados ya documentados.
            t_roof_ext = t_sol_air_roof

        floor_u = max(0.0, float(self.get("floor_u", 0.0)))
        ground_u_raw = self.get("floor_ground_u")
        ground_u = floor_u if ground_u_raw in (None, "") else max(0.0, float(ground_u_raw))
        ua_floor_ground = self.floor_ground_area() * ground_u
        ua_floor_exposed = self.floor_exposed_area_effective() * floor_u
        ua_roof = self.roof_area_effective() * max(0.0, float(self.get("roof_u", 0.0)))
        ua_win = self.window_area_total() * max(0.0, float(self.get("window_u", 0.0)))

        ua_env = ua_wall + ua_roof + ua_floor_ground + ua_floor_exposed + ua_win
        if ua_env <= 1e-9:
            return 0.0, tout, t_sol_air_wall, t_roof_ext, t_floor_ground

        weighted_t = weighted_wall_t + ua_roof * t_roof_ext
        weighted_t += ua_floor_ground * t_floor_ground + ua_floor_exposed * t_floor_exposed
        weighted_t += ua_win * tout
        t_env_eq = weighted_t / ua_env
        return ua_env, t_env_eq, t_sol_air_wall, t_roof_ext, t_floor_ground

    def compute_surface_condensation(self, state, config, weather, psych,
                                    pressure, dt_s, day_offset=0,
                                    envelope=None, wall_conditions=None):
        """
        Evalúa T_si = T_in - U · R_si · (T_in - T_ext_superficie) para cada
        cerramiento de la estancia (vidrios, muros, cubierta y suelo) con
        R_si = 0.13 m²K/W y extrae vapor por difusión (analogía de Lewis,
        beta = 0.003 kg/m²s) en todas las superficies que están por debajo del
        punto de rocío.

        La temperatura exterior de cada superficie es la misma que usa el
        balance térmico, para que la condensación sea coherente con las
        pérdidas: sol-aire en muros y cubierta, terreno en solera, y aire
        exterior o anexo en el forjado sin contacto con el terreno y en el
        techo que es solo un forjado.

        Devuelve:
          - condensed_kg: masa total condensada en el subpaso (kg)
          - glass_condensed_kg: masa condensada específicamente en vidrios (kg)
          - latent_heat_w: potencia térmica latente liberada al interior (W)
          - min_surface_temp: temperatura superficial interior más fría (°C)
        """
        t_air = float(state["temperature"])
        w = max(0.0, float(state["w"]))
        tout = float(weather["temperature"])

        if envelope is None:
            envelope = self.envelope_conductance_and_equivalent_temp(
                config, weather, day_offset,
                wall_conditions=wall_conditions,
            )
        t_roof_ext = envelope[3]
        t_floor_ext = envelope[4]

        if wall_conditions is None:
            wall_conditions = self.wall_surface_external_conditions(
                config, weather, day_offset
            )

        # Misma condición de contorno que en el balance térmico: el forjado sin
        # contacto con el terreno separa del aire anexo o del exterior.
        t_floor_exposed = partition_air_temperature(config, tout)

        surfaces = [
            ("glass", self.window_area_total(), max(0.0, float(self.get("window_u", 0.0))), tout),
            ("roof", self.roof_area_effective(), max(0.0, float(self.get("roof_u", 0.0))), t_roof_ext)
        ]
        for wall_area, wall_u, wall_t_ext in wall_conditions:
            surfaces.append(("wall", wall_area, wall_u, wall_t_ext))

        floor_u_exposed = max(0.0, float(self.get("floor_u", 0.0)))
        ground_u_raw = self.get("floor_ground_u")
        floor_u_ground = floor_u_exposed if ground_u_raw in (None, "") else max(0.0, float(ground_u_raw))
        ground_area = self.floor_ground_area()
        if ground_area > 0.0:
            surfaces.append(("floor_ground", ground_area, floor_u_ground, t_floor_ext))
        exposed_area = self.floor_exposed_area_effective()
        if exposed_area > 0.0:
            surfaces.append(("floor_exposed", exposed_area, floor_u_exposed, t_floor_exposed))

        min_t_si = t_air
        total_cond_rate_kg_s = 0.0
        glass_cond_rate_kg_s = 0.0

        for surf_type, area, u_val, t_ext_s in surfaces:
            if area <= 0.0 or u_val <= 0.0:
                continue

            # Resistencia total mínima >= R_si para evitar T_si < T_ext en U muy altos
            u_eff = min(u_val, 1.0 / self.R_SI)
            t_si = t_air - u_eff * self.R_SI * (t_air - t_ext_s)

            if t_si < min_t_si:
                min_t_si = t_si

            if surf_type == "glass":
                state["glass_temperature"] = t_si

            w_sat_si = psych.saturation_humidity_ratio(t_si, pressure)
            if w > w_sat_si:
                rate = self.BETA_LEWIS * area * (w - w_sat_si)
                total_cond_rate_kg_s += rate
                if surf_type == "glass":
                    glass_cond_rate_kg_s += rate

        # Conservar el mínimo de toda la hora (el acumulador se reinicia
        # al comenzar cada hora en simulate y simulate_with_assimilation).
        previous_min_surface = float(
            state.get("min_surface_temperature", float("inf"))
        )
        state["min_surface_temperature"] = min(previous_min_surface, min_t_si)

        # Punto de rocío calculado con el mismo T_air y w que se han usado
        # para calcular min_t_si en este subpaso.
        surface_dewpoint = psych.dew_point(t_air, w, pressure)
        surface_margin = min_t_si - surface_dewpoint

        if min_t_si < previous_min_surface:
            state["surface_air_temperature_at_min_surface"] = t_air
            state["surface_humidity_ratio_at_min_surface"] = w
            state["surface_dewpoint_at_min_surface"] = surface_dewpoint

        if surface_margin < float(
            state.get("min_surface_dewpoint_margin", float("inf"))
        ):
            state["min_surface_dewpoint_margin"] = surface_margin
            state["surface_temperature_at_min_margin"] = min_t_si
            state["surface_air_temperature_at_min_margin"] = t_air
            state["surface_humidity_ratio_at_min_margin"] = w
            state["surface_dewpoint_at_min_margin"] = surface_dewpoint

        if total_cond_rate_kg_s <= 0.0:
            return 0.0, 0.0, 0.0, min_t_si

        buffer_factor = max(
            1.0,
            float(
                self.get_param(
                    config, "hygroscopic_buffer_factor",
                    config.get("hygroscopic_buffer_factor", 2.5)
                )
            )
        )
        effective_mass = max(0.01, float(state["dry_air_kg"]) * buffer_factor)

        # Limitar extracción para no caer por debajo de la saturación de la superficie más fría
        w_sat_min = psych.saturation_humidity_ratio(min_t_si, pressure)
        max_extractable = max(0.0, (w - w_sat_min) * effective_mass)

        condensed_kg = min(max_extractable, total_cond_rate_kg_s * dt_s)
        ratio_glass = glass_cond_rate_kg_s / total_cond_rate_kg_s
        glass_condensed_kg = condensed_kg * ratio_glass

        h_fg_local = psych.latent_heat_vaporization_j_kg(t_air)
        latent_heat_w = (condensed_kg * h_fg_local) / max(1e-6, dt_s)

        return condensed_kg, glass_condensed_kg, latent_heat_w, min_t_si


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

    hourly_variables = ",".join((
        "temperature_2m",
        "relative_humidity_2m",
        "shortwave_radiation",
        "direct_normal_irradiance",
        "diffuse_radiation",
        "wind_speed_10m",
        "wind_direction_10m"
    ))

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
            dt = parse_iso_datetime(timestamp)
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

@functools.lru_cache(maxsize=32)
def _zoneinfo_cached(name):
    """Resuelve una zona IANA una sola vez (ZoneInfo es costoso de crear)."""

    try:
        return ZoneInfo(name)
    except Exception as exc:  # ZoneInfoNotFoundError o tzdata ausente
        LOGGER.warning(
            "Zona horaria desconocida %r (%s); se aplica el desfase solar.",
            name,
            exc,
        )
        return None


def resolve_timezone(name):
    """Devuelve un tzinfo de la base IANA, o None si no puede resolverse."""

    name = str(name or "").strip()

    if not name or ZoneInfo is None:
        return None

    return _zoneinfo_cached(name)


def solar_timezone(day, config):
    """
    Zona horaria aplicada al instante solar.

    Prioridad:
        1. timezone_name (IANA, con horario de verano automático).
        2. solar_utc_offset_hours (desfase fijo).
        3. Regla española de solar_utc_offset (UTC+1 / UTC+2).
    """

    tz = resolve_timezone(config.get("timezone_name"))

    if tz is not None:
        return tz

    return timezone(timedelta(hours=solar_utc_offset(day, config)))


def solar_utc_offset(day, config):
    """
    Desfase horario respecto a UTC en horas.

    Se usa como respaldo cuando no hay zona horaria IANA configurada:
    horario de España peninsular (UTC+1 en invierno, UTC+2 en verano)
    o el valor fijo de solar_utc_offset_hours.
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

@functools.lru_cache(maxsize=1)
def _solarposition_backend():
    """
    Carga perezosa de pvlib.

    Devuelve (pandas, get_solarposition) o None si pvlib no está instalado.
    Se memoriza para no repetir el import en cada hora simulada.
    """

    try:
        import pandas as pd
        from pvlib.solarposition import get_solarposition

    except ImportError as exc:
        LOGGER.info(
            "pvlib no disponible (%s); se usa la aproximación NOAA.", exc
        )
        return None

    return pd, get_solarposition


@functools.lru_cache(maxsize=8192)
def _spa_position(when_iso, latitude, longitude, altitude):
    """
    Posición solar NREL SPA memorizada.

    Una simulación de 24 h con paso de 1 h repite el mismo instante para
    cada estancia y cada fachada, de modo que la caché elimina miles de
    llamadas idénticas a pvlib.
    """

    backend = _solarposition_backend()

    if backend is None:
        raise RuntimeError("pvlib no disponible")

    pd, get_solarposition = backend

    position = get_solarposition(
        pd.DatetimeIndex([parse_iso_datetime(when_iso)]),
        latitude=latitude,
        longitude=longitude,
        altitude=altitude,
        method="nrel_numpy",
    )

    elevation = float(position["elevation"].iloc[0])
    azimuth = float(position["azimuth"].iloc[0]) % 360.0
    cos_zenith = math.sin(math.radians(elevation))

    return elevation, azimuth, clamp(cos_zenith, -1.0, 1.0)


def clear_solar_cache():
    """Vacía las cachés de posición solar (tests y cambios de emplazamiento)."""

    _solar_position_cached.cache_clear()
    _spa_position.cache_clear()
    _solarposition_backend.cache_clear()


def solar_position(hour, config, day_offset=0,
                   timestamp=None):
    """
    Calcula la posición solar.

    Prioridad:
        1. pvlib, algoritmo NREL SPA (memorizado).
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
            solar_dt = parse_iso_datetime(timestamp)

        except ValueError:
            raise ValueError(
                "Timestamp solar no válido: %s" % timestamp
            )

        if solar_dt.tzinfo is None:

            if config.get("timezone_name") or (
                config.get("solar_utc_offset_hours") is not None
            ):
                # Configuración explícita: zona IANA o desfase fijo elegido
                # por el usuario, con horario de verano automático.
                tz = solar_timezone(solar_dt.date(), config)

            else:
                offset_seconds = config.get(
                    "weather_utc_offset_seconds"
                )

                if offset_seconds is None:
                    offset_seconds = (
                        solar_utc_offset(solar_dt.date(), config) * 3600.0
                    )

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

        tz = solar_timezone(current_date, config)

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

    altitude_value = (
        None if altitude is None
        else float(altitude)
    )

    # --------------------------------------------------------------
    # 2. CÁLCULO MEMORIZADO (pvlib SPA o NOAA)
    # --------------------------------------------------------------

    return _solar_position_cached(
        solar_dt.isoformat(),
        latitude,
        longitude,
        altitude_value,
    )


@functools.lru_cache(maxsize=8192)
def _solar_position_cached(when_iso, latitude, longitude, altitude):
    """
    Posición solar memorizada, independientemente del motor de cálculo.

    La clave es el instante con su zona horaria y el emplazamiento, de modo
    que estancias y fachadas reutilizan el mismo resultado dentro de una hora
    simulada. Se guarda también el resultado NOAA para no repetir el
    intento de importar pvlib en cada llamada.
    """

    try:
        return _spa_position(when_iso, latitude, longitude, altitude)

    except RuntimeError:
        # pvlib no está instalado: se pasa a NOAA sin ruido en el log.
        pass

    except Exception as exc:
        # Error interno de pvlib: no debe detener la simulación.
        LOGGER.warning(
            "pvlib no pudo calcular la posición solar de %s (%s); "
            "se usa la aproximación NOAA.",
            when_iso,
            exc,
        )

    return _noaa_position(when_iso, latitude, longitude)


def _noaa_position(when_iso, latitude, longitude):
    """Aproximación NOAA, sin dependencias externas."""

    solar_dt = parse_iso_datetime(when_iso)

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
            dt = parse_iso_datetime(timestamp)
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

def solar_irradiance_on_tilted_plane(ghi, hour, tilt_deg, azimuth_deg, config,
                                    day_offset=0, dni=None, dhi=None, timestamp=None):
    """Irradiancia global sobre un plano inclinado (W/m²), modelo isotrópico."""
    ghi = max(0.0, float(ghi))
    if ghi <= 0.0:
        return 0.0

    elevation, sun_azimuth, cos_zenith = solar_position(
        hour, config, day_offset, timestamp
    )
    if elevation <= 0.0 or cos_zenith <= 0.0:
        return 0.0

    if dni is None or dhi is None:
        if timestamp:
            day_number = parse_iso_datetime(timestamp).timetuple().tm_yday
        else:
            base_date = date.fromisoformat(str(config.get("solar_date", date.today().isoformat()))[:10])
            day_number = (base_date + timedelta(days=int(day_offset))).timetuple().tm_yday
        i0_normal = 1367.0 * (1.0 + 0.033 * math.cos(2.0 * math.pi * day_number / 365.0))
        i0_horizontal = i0_normal * cos_zenith
        kt = clamp(ghi / max(1.0, i0_horizontal), 0.0, 1.2)
        if kt <= 0.22:
            diffuse_fraction = 1.0 - 0.09 * kt
        elif kt <= 0.80:
            diffuse_fraction = 0.9511 - 0.1604 * kt + 4.388 * kt ** 2 - 16.638 * kt ** 3 + 12.336 * kt ** 4
        else:
            diffuse_fraction = 0.165
        dhi = ghi * clamp(diffuse_fraction, 0.0, 1.0)
        dni = min(max(0.0, ghi - dhi) / max(0.065, cos_zenith), i0_normal)
    else:
        dni = max(0.0, float(dni))
        dhi = max(0.0, float(dhi))

    tilt = math.radians(clamp(float(tilt_deg), 0.0, 180.0))
    azimuth = math.radians(float(azimuth_deg) % 360.0)
    elevation_rad = math.radians(elevation)
    cos_incidence = (
        math.sin(elevation_rad) * math.cos(tilt)
        + math.cos(elevation_rad) * math.sin(tilt)
        * math.cos(math.radians(sun_azimuth) - azimuth)
    )
    direct = dni * max(0.0, cos_incidence)
    diffuse = dhi * (1.0 + math.cos(tilt)) * 0.5
    albedo = clamp(float(config.get("solar_ground_reflectance", 0.20)), 0.0, 1.0)
    reflected = ghi * albedo * (1.0 - math.cos(tilt)) * 0.5
    return max(0.0, direct + diffuse + reflected)


# ---------------------------------------------------------------------------
# PSICROMETRIA AUXILIAR
# ---------------------------------------------------------------------------

def resolve_pressure_pa(config):
    """Devuelve pressure_pa, calculándola desde altitude_m si no se fijó manualmente."""
    alt = config.get("altitude_m")
    p_cfg = float(config.get("pressure_pa", 101325.0))
    if alt is not None and abs(p_cfg - 101325.0) < 1.0:
        return Psychrometrics.atmospheric_pressure_from_altitude(alt)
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
    if conn_type == "closed":
        return 0.0

    defaults = DOOR_DEFAULTS.get(conn_type, DOOR_DEFAULTS["open"])
    open_fraction = clamp(
        float(connection.get("opening_factor", defaults.get("opening_factor", 1.0))),
        0.0, 1.0
    )
    width = max(0.0, float(connection.get("width_m", defaults["width_m"])))
    height = max(0.0, float(connection.get("height_m", defaults["height_m"])))
    cd = clamp(
        float(connection.get("discharge_coefficient", defaults["discharge_coefficient"])),
        0.05, 1.0
    )
    area = width * height * open_fraction

    if area <= 0.0:
        return 0.0

    rho_a = Psychrometrics.air_density(state_a["temperature"], state_a["w"], pressure)
    rho_b = Psychrometrics.air_density(state_b["temperature"], state_b["w"], pressure)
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

    No se interpreta como un flujo neto a través de la puerta. Una puerta
    totalmente cerrada no deja pasar aire, así que devuelve 0 aunque el factor
    de transferencia sea positivo: por esa puerta solo hay conducción de calor
    a través de la hoja.
    """
    if connection.get("type", "open") == "closed":
        return 0.0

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
    q_win_a = max(0.0, float(state_a.get("_external_ventilation_m3_h", state_a.get("_window_airflow", 0.0))))
    q_win_b = max(0.0, float(state_b.get("_external_ventilation_m3_h", state_b.get("_window_airflow", 0.0))))

    # Se usa el máximo flujo de ventana que empuja aire a través de la conexión
    q_induced = connection_ventilation_exchange(
        connection, max(q_win_a, q_win_b)
    )

    return q_base + q_induced

# ---------------------------------------------------------------------------
# VENTILACION EXTERIOR
# ---------------------------------------------------------------------------

def exact_2node_thermal_step(t_air0, t_mass0, tout, ua_env_vent, ua_int,
                             c_air, c_mass, q_air, q_mass, dt_s):
    """Integra exactamente el sistema acoplado aire-masa, incluso sin pérdidas exteriores."""
    if dt_s <= 0.0:
        return float(t_air0), float(t_mass0)

    ca = max(1e-9, float(c_air))
    cm = max(1e-9, float(c_mass))
    ua_ext = max(0.0, float(ua_env_vent))
    ua_couple = max(0.0, float(ua_int))

    # Transformación y = sqrt(C) * T: la matriz resultante es simétrica.
    a = -(ua_ext + ua_couple) / ca
    d = -ua_couple / cm
    b = ua_couple / math.sqrt(ca * cm)

    y0_air = math.sqrt(ca) * float(t_air0)
    y0_mass = math.sqrt(cm) * float(t_mass0)
    f_air = (ua_ext * float(tout) + float(q_air)) / math.sqrt(ca)
    f_mass = float(q_mass) / math.sqrt(cm)

    trace_half = 0.5 * (a + d)
    radius = math.sqrt(max(0.0, (0.5 * (a - d)) ** 2 + b * b))
    lam1 = trace_half + radius
    lam2 = trace_half - radius

    def phi(lam):
        x = lam * dt_s
        if abs(x) < 1e-8:
            return dt_s * (1.0 + 0.5 * x + x * x / 6.0)
        return math.expm1(x) / lam

    def exp_factor(lam):
        return math.exp(max(-745.0, min(700.0, lam * dt_s)))

    if radius < 1e-14:
        # Matriz prácticamente escalar; para un sistema simétrico la parte
        # no escalar es despreciable y se aplica la solución modal común.
        e = exp_factor(trace_half)
        ph = phi(trace_half)
        y_air = e * y0_air + ph * f_air
        y_mass = e * y0_mass + ph * f_mass
    else:
        # Proyectores espectrales P1=(A-lambda2 I)/(lambda1-lambda2), P2=I-P1.
        den = lam1 - lam2
        p11 = (a - lam2) / den
        p12 = b / den
        p22 = (d - lam2) / den
        # P1*v y P2*v, por separado, para estado inicial y fuente.
        p1_y_air = p11 * y0_air + p12 * y0_mass
        p1_y_mass = p12 * y0_air + p22 * y0_mass
        p1_f_air = p11 * f_air + p12 * f_mass
        p1_f_mass = p12 * f_air + p22 * f_mass

        e1, e2 = exp_factor(lam1), exp_factor(lam2)
        ph1, ph2 = phi(lam1), phi(lam2)
        y_air = e1 * p1_y_air + ph1 * p1_f_air + e2 * (y0_air - p1_y_air) + ph2 * (f_air - p1_f_air)
        y_mass = e1 * p1_y_mass + ph1 * p1_f_mass + e2 * (y0_mass - p1_y_mass) + ph2 * (f_mass - p1_f_mass)

    return y_air / math.sqrt(ca), y_mass / math.sqrt(cm)

def humidity_control_target(psych, room, config, t_air, pressure, hour=0):
    """
    Humedad absoluta de consigna para el control de equipos (kg/kg).

    La consigna de HR se define a la temperatura objetivo: es la humedad que
    debe tener el aire cuando la estancia alcanza su temperatura de consigna.
    Así, una estancia fría conserva la misma humedad absoluta y su HR relativa
    sube, que es lo que ocurre físicamente al enfriar un volumen cerrado.

    Sobre esa consigna se aplica un techo de HR a la temperatura real
    (max_rh_actual, 70 % por defecto) para limitar el riesgo de moho y
    condensación cuando la estancia no alcanza su temperatura objetivo.
    Se toma el criterio más exigente de los dos.
    """
    target_t = float(room.hour_param(
        config, "target_temperature", hour, config.get("target_temperature", 20.0)
    ))
    target_rh = float(room.hour_param(
        config, "target_rh", hour, config.get("target_rh", 60.0)
    ))
    w_target = psych.humidity_ratio(target_t, target_rh, pressure)

    ceiling_rh = config.get("max_rh_actual", DEFAULT_CONFIG.get("max_rh_actual", 70.0))
    try:
        ceiling_rh = float(ceiling_rh)
    except (TypeError, ValueError):
        ceiling_rh = 0.0
    if ceiling_rh > 0.0:
        w_ceiling = psych.humidity_ratio(t_air, min(100.0, ceiling_rh), pressure)
        if w_ceiling < w_target:
            w_target = w_ceiling
    return w_target


def rh_equivalent_at(w_target, t_air, psych, pressure):
    """HR relativa (%) que corresponde a una humedad absoluta a T real."""
    w_sat = psych.saturation_humidity_ratio(t_air, pressure)
    if w_sat <= 1e-9:
        return 100.0
    return max(0.0, min(100.0, 100.0 * w_target / w_sat))


def ventilation_control_ach(w_inside, w_outside, w_target,
                            ach_already_applied, ach_max, enabled):
    """ACH automático adicional; el máximo no recorta la ventilación natural de ventana."""
    if not enabled or w_inside <= w_target or w_outside >= w_inside:
        return 0.0
    # Ventilar solo sirve si el aire exterior es más seco que la consigna.
    # Si no puede alcanzarla, abrir la ventana únicamente enfriaría la estancia.
    if w_outside >= w_target:
        return 0.0
    # Sin diferencia apreciable de humedad absoluta la ventilación no seca.
    if (w_inside - w_outside) < 5e-4:
        return 0.0
    return max(0.0, float(ach_max) - max(0.0, float(ach_already_applied)))


def calculate_room_ventilation(room, state, config, weather, psych, pressure):
    """Calcula ventilación base, ventanas físicas y ventilación automática aplicada."""
    tin = float(state["temperature"])
    win = max(0.0, float(state["w"]))
    tout = float(weather["temperature"])
    wout = psych.humidity_ratio(tout, float(weather["rh"]), pressure)
    hour = int(weather.get("hour", 0))
    target_w = humidity_control_target(psych, room, config, tin, pressure, hour)
    volume = max(0.1, float(state.get("volume", room.volume())))
    ach_base = room.effective_base_ach(
        tin, tout, float(weather.get("wind_speed_m_s", 0.0))
    )
    q_window = room.window_airflow(weather, t_indoor=tin)
    ach_window = q_window / volume
    ventilation_available = bool(room.hour_param(
        config, "ventilation_available", hour, True
    ))
    ach_auto = ventilation_control_ach(
        win, wout, target_w, ach_base + ach_window,
        max(0.0, float(config.get("ventilation_max_ach", 2.0))),
        bool(config.get("ventilation_control", True)) and ventilation_available
    )
    ach_total = ach_base + ach_window + ach_auto
    return {
        "ach_base": ach_base,
        "q_window_m3_h": q_window,
        "ach_window": ach_window,
        "ach_auto": ach_auto,
        "ach_total": ach_total,
        "external_m3_h": ach_total * volume
    }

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
    first = list(weather_rows[0])
    second = weather_rows[1]
    # Extrapolación lineal de media hora hacia atrás para que la primera
    # fila represente también el centro de su intervalo de radiación.
    for idx in (1, 2, 4):
        if len(first) > idx and len(second) > idx:
            try:
                first[idx] = float(first[idx]) - 0.5 * (float(second[idx]) - float(first[idx]))
            except (TypeError, ValueError):
                pass
    aligned.append(first)

    for i in range(1, len(weather_rows)):
        curr = list(weather_rows[i])
        prev = weather_rows[i - 1]
        # T, HR y viento se evalúan al centro de la hora; la radiación
        # permanece como promedio de la hora correspondiente.
        for idx in (1, 2, 4):
            if len(curr) > idx and len(prev) > idx:
                try:
                    curr[idx] = 0.5 * (float(prev[idx]) + float(curr[idx]))
                except (TypeError, ValueError):
                    pass
        aligned.append(curr)

    return aligned

def build_weather_timeline(weather_rows, weather_times, hours):
    """
    Empareja cada hora simulada con su fila meteorológica y su marca temporal.

    Si el perfil dura menos que la simulación se repite cíclicamente, pero la
    marca temporal avanza con el reloj: la hora h usa primera_marca + h horas.
    Así una simulación de varios días no reutiliza la fecha del primer día ni
    evalúa la posición solar del día equivocado.
    """

    return [
        weather_timeline_entry(weather_rows, weather_times, hour)
        for hour in range(int(hours))
    ]


def weather_timeline_entry(weather_rows, weather_times, hour):
    """Fila meteorológica y marca temporal correspondientes a una hora."""

    count = len(weather_rows)

    if count <= 0:
        raise ValueError("El perfil meteorológico está vacío.")

    index = int(hour) % count
    times = list(weather_times or [])

    if times and len(times) == count:
        try:
            first_dt = parse_iso_datetime(times[0])
        except ValueError:
            first_dt = None
        if first_dt is not None:
            return (
                weather_rows[index],
                (first_dt + timedelta(hours=int(hour))).isoformat(),
            )

    if index < len(times):
        return weather_rows[index], times[index]

    return weather_rows[index], None


# ---------------------------------------------------------------------------
# EQUIPOS
# ---------------------------------------------------------------------------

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

def heater_efficiency(heating_type, cop=3.0, flued=False):
    """
    Rendimiento útil: calor entregado por unidad de energía consumida.

    - heat_pump: COP (calor por kWh eléctrico).
    - electric: 1.0, toda la electricidad acaba como calor en la estancia.
    - butane (y combustibles): 1.0 si el aparato no tiene salida de humos,
      porque toda la energía del gas se cede al local; 0.90 si es estanco,
      ya que las pérdidas de la chimenea abandonan la vivienda.

    El valor 1.0 del aparato no estanco no implica mayor rendimiento real:
    el PCI se entrega íntegro al local, pero una parte lo hace como vapor
    de agua que después hay que ventilar o deshumidificar.
    """
    if heating_type == "heat_pump":
        return max(1.0, float(cop))
    if heating_type == "electric":
        return 1.0
    return 0.90 if flued else 1.0


def heater_energy_kwh(thermal_kwh, heating_type, cop=3.0, flued=False):
    """Energía de combustible o electricidad consumida para un calor útil."""

    efficiency = heater_efficiency(heating_type, cop, flued=flued)
    return max(0.0, float(thermal_kwh)) / max(0.1, efficiency)


def heater_butane_kg(thermal_kwh, heating_type, flued=False):
    """Kilogramos de butano consumidos (PCI 12.8 kWh/kg)."""

    if heating_type != "butane":
        return 0.0

    return heater_energy_kwh(thermal_kwh, heating_type, flued=flued) / 12.8

# ---------------------------------------------------------------------------
# ESTADO DE LAS ESTANCIAS
# ---------------------------------------------------------------------------

# 2. ESTADO INICIAL: Sincronizar capacidad térmica con propiedades reales del aire húmedo

def update_room_thermal_properties(room, state, pressure):
    """Actualiza masa de aire seco y capacidades térmicas separadas (aire y masa)."""
    t = float(state["temperature"])
    w = max(0.0, float(state["w"]))
    vol = float(state["volume"])

    dry_mass = Psychrometrics.dry_air_mass(vol, t, w, pressure)
    c_air = room.air_capacity(t, w, pressure)
    c_mass = room.mass_capacity()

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
    volume = room.volume()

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
        "ua_envelope": room.envelope_ua(),
        "ua_internal": room.internal_coupling_ua(config),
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

# ---------------------------------------------------------------------------
# BALANCES DE MASA Y ENERGIA
# ---------------------------------------------------------------------------

def exchange_air_between_rooms(room_map, states, connections, pressure, dt_s, config=None):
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

    La energía intercambiada se incorpora a la capacidad térmica
    efectiva de cada estancia, que representa conjuntamente
    el aire y la masa térmica equivalente del recinto.

    Límites numéricos (explícitos y con el mismo criterio para todas
    las conexiones de un nodo):

      - Caudal: la suma de caudales que atraviesa una estancia se limita
        al 90 % de su masa de aire seco por subpaso (flow_scale).
      - Conducción por tabiques y puertas cerradas: la suma de UA de las
        conexiones de una estancia se limita al 90 % de su capacidad
        térmica por subpaso (conduction_scale). El 90 % deja margen para
        que la solución exponencial siga siendo monótona y no sobrepase
        nunca el equilibrio con el nodo vecino.

    Ambos factores se aplican por igual a todas las aristas de la estancia,
    de modo que el reparto entre conexiones se mantiene y la solución sigue
    siendo independiente del orden de las conexiones. El transporte de
    energía usa una solución exponencial exacta por arista; los topes
    evitan que la acumulación de muchas conexiones vacíe un nodo en un
    solo subpaso cuando el caudal configurado es desproporcionado.
    """

    dt_s = max(0.0, float(dt_s))
    if dt_s <= 0.0 or not states or not connections:
        return

    # Fotografía inmutable de los estados que participan en este subpaso.
    snapshot = {}
    for name, state in states.items():
        snapshot[name] = {
            "temperature": float(state["temperature"]),
            "w": max(0.0, float(state["w"])),
            "dry_air_kg": max(0.01, float(state["dry_air_kg"])),
            "volume": max(0.1, float(state["volume"])),
            "air_capacity": max(100.0, float(state["air_capacity"])),
            "_window_airflow": max(0.0, float(state.get("_window_airflow", 0.0))),
            # Caudal total realmente aplicado al exterior (base + ventana + auto).
            # La conexión debe leer esta magnitud, no solo el caudal de ventana.
            "_external_ventilation_m3_h": max(
                0.0, float(state.get("_external_ventilation_m3_h", state.get("_window_airflow", 0.0)))
            )
        }

    edges = []
    total_mdot = {name: 0.0 for name in states}
    total_partition_ua = {name: 0.0 for name in states}

    # Calcular todos los flujos sin modificar ningún estado.
    for conn in connections:
        a_name = conn.get("room_a")
        b_name = conn.get("room_b")
        if (a_name not in snapshot or b_name not in snapshot
                or a_name == b_name):
            continue

        a = snapshot[a_name]
        b = snapshot[b_name]
        r_a = room_map[a_name]
        r_b = room_map[b_name]

        q_m3_h = connection_exchange_m3_h(
            conn, a, b, r_a, r_b, pressure
        )
        m_dot = 0.0
        # 1. Intercambio convectivo de aire (solución analítica exacta 2 zonas)
        if q_m3_h > 0.0:
            q_m3_s = q_m3_h / 3600.0
            rho_dry_a = a["dry_air_kg"] / a["volume"]
            rho_dry_b = b["dry_air_kg"] / b["volume"]
            m_dot = q_m3_s * 0.5 * (rho_dry_a + rho_dry_b)
            total_mdot[a_name] += m_dot
            total_mdot[b_name] += m_dot

        ua_part = max(0.0, float(conn.get("partition_ua_w_k", 0.0)))

        # Una puerta cerrada no tiene caudal de aire (door_buoyancy_exchange
        # devuelve 0 y connection_ventilation_exchange también), pero sí
        # conduce calor a través de la hoja. Sin este término una puerta
        # cerrada sería un aislamiento perfecto: dos estancias a 20 y 10 °C
        # quedarían indefinidamente así, lo que no es realista. Se usa la U de
        # la hoja, el ancho y el alto de la conexión, con 2,0 W/m²K como valor
        # de referencia para una puerta maciza de 4 cm. Si la conexión trae
        # partition_ua_w_k se respeta ese valor, porque entonces el usuario ha
        # caracterizado el tabique completo y no solo la hoja.
        if ua_part <= 0.0 and conn.get("type") == "closed":
            door_defaults = DOOR_DEFAULTS["closed"]
            door_width = max(0.0, float(conn.get("width_m", door_defaults["width_m"])))
            door_height = max(0.0, float(conn.get("height_m", door_defaults["height_m"])))
            door_u = max(0.0, float(conn.get("door_u_w_m2k", DOOR_LEAF_U)))
            ua_part = door_u * door_width * door_height
        total_partition_ua[a_name] += ua_part
        total_partition_ua[b_name] += ua_part

        if m_dot > 0.0 or ua_part > 0.0:
            edges.append((a_name, b_name, m_dot, ua_part))

    if not edges:
        return

    # Factores comunes por arista. Mantienen conservativos los intercambios
    # entre dos estancias y limitan la suma de todas las conexiones de cada nodo.
    flow_scale = {}
    conduction_scale = {}
    for name, st in snapshot.items():
        if total_mdot[name] > 0.0:
            flow_scale[name] = min(
                1.0,
                0.90 * st["dry_air_kg"] / (total_mdot[name] * dt_s)
            )
        else:
            flow_scale[name] = 1.0

        if total_partition_ua[name] > 0.0:
            conduction_scale[name] = min(
                1.0,
                0.90 * st["air_capacity"] /
                (total_partition_ua[name] * dt_s)
            )
        else:
            conduction_scale[name] = 1.0

    delta_w = {name: 0.0 for name in states}
    delta_t = {name: 0.0 for name in states}

    for a_name, b_name, m_dot, ua_part in edges:
        a = snapshot[a_name]
        b = snapshot[b_name]

        # Intercambio de vapor. La capacidad efectiva incluye el buffer
        # higroscópico: el agua transferida sale de un nodo y entra en el otro.
        if m_dot > 0.0:
            scale = min(flow_scale[a_name], flow_scale[b_name])
            m_dot_eff = m_dot * scale
            buffer_a = max(1.0, float(room_map[a_name].get_param(
                config or {}, "hygroscopic_buffer_factor",
                (config or {}).get("hygroscopic_buffer_factor", 2.5)
            )))
            buffer_b = max(1.0, float(room_map[b_name].get_param(
                config or {}, "hygroscopic_buffer_factor",
                (config or {}).get("hygroscopic_buffer_factor", 2.5)
            )))
            moisture_capacity_a = a["dry_air_kg"] * buffer_a
            moisture_capacity_b = b["dry_air_kg"] * buffer_b

            # Transporte de vapor con solución exacta de dos nodos: el
            # resultado es una mezcla exponencial, no un incremento lineal.
            k_a = m_dot_eff / moisture_capacity_a
            k_b = m_dot_eff / moisture_capacity_b
            k_sum = k_a + k_b
            decay_w = -math.expm1(-k_sum * dt_s) if k_sum > 1e-12 else 0.0
            delta_w[a_name] += (b["w"] - a["w"]) * k_a / k_sum * decay_w
            delta_w[b_name] -= (b["w"] - a["w"]) * k_b / k_sum * decay_w

            # Transporte de calor sensible asociado al aire intercambiado.
            w_mean = 0.5 * (a["w"] + b["w"])
            cp_moist = (
                Psychrometrics.CP_AIR
                + Psychrometrics.CP_VAPOUR * w_mean
            )
            c_a = a["air_capacity"]
            c_b = b["air_capacity"]
            k_a = m_dot_eff * cp_moist / c_a
            k_b = m_dot_eff * cp_moist / c_b
            k_sum = k_a + k_b
            decay_t = -math.expm1(-k_sum * dt_s) if k_sum > 1e-12 else 0.0
            delta_t[a_name] += (b["temperature"] - a["temperature"]) * k_a / k_sum * decay_t
            delta_t[b_name] -= (b["temperature"] - a["temperature"]) * k_b / k_sum * decay_t

        # Conducción térmica a través del tabique interior compartido: también se acumula sobre la fotografía.
        if ua_part > 0.0:
            scale = min(
                conduction_scale[a_name],
                conduction_scale[b_name]
            )
            k_a = ua_part * scale / a["air_capacity"]
            k_b = ua_part * scale / b["air_capacity"]
            k_sum = k_a + k_b
            decay_c = -math.expm1(-k_sum * dt_s) if k_sum > 1e-12 else 0.0
            delta_t[a_name] += (b["temperature"] - a["temperature"]) * k_a / k_sum * decay_c
            delta_t[b_name] -= (b["temperature"] - a["temperature"]) * k_b / k_sum * decay_c

    # Aplicación simultánea: ninguna conexión ve el resultado de otra.
    for name, state in states.items():
        state["w"] = max(0.0, snapshot[name]["w"] + delta_w[name])
        state["temperature"] = (
            snapshot[name]["temperature"] + delta_t[name]
        )

    # Actualizar masas de aire y capacidades una sola vez por estancia.
    for name, state in states.items():
        update_room_thermal_properties(room_map[name], state, pressure)

def apply_condensation(state, psych, pressure, buffer_factor=1.0):
    """
    Condensación del exceso sobre saturación. Devuelve la masa condensada.

    La humedad se retira de la misma masa efectiva que usan el balance y la
    condensación superficial (aire seco por el factor higroscópico). Antes se
    usaba solo el aire seco, de modo que el mismo exceso de humedad pesaba
    menos aquí que en los otros dos consumidores.
    """

    moisture_mass = max(
        0.01,
        float(state["dry_air_kg"]) * max(1.0, float(buffer_factor))
    )
    w_sat = psych.saturation_humidity_ratio( state["temperature"], pressure)
    if state["w"] <= w_sat:
        state["condensation"] = False
        return 0.0
    excess = state["w"] - w_sat
    condensate = excess * moisture_mass
    state["w"] = w_sat
    state["condensate_kg"] += condensate
    state["condensate_hour_kg"] += condensate
    state["condensation"] = True
    return condensate

def update_dry_air_mass(state, pressure):
    """Actualiza la masa de aire seco tras el cambio de temperatura."""
    state["dry_air_kg"] = Psychrometrics.dry_air_mass(
        state["volume"],
        state["temperature"],
        state["w"],
        pressure
    )

def simulate_room_substep(room, state, config, weather, psych, hour, dt_s):
    pressure = resolve_pressure_pa(config)
    t_air = float(state["temperature"])
    t_mass = float(state.get("mass_temperature", t_air))
    w = max(0.0, float(state["w"]))
    w_initial = w

    tout = float(weather["temperature"])
    rhout = float(weather["rh"])
    solar_ghi = max(0.0, float(weather["solar"]))
    wout = psych.humidity_ratio(tout, rhout, pressure)

    volume = float(state["volume"])
    dry_mass = max(0.01, float(state["dry_air_kg"]))
    buffer_factor = max(
        1.0,
        float(
            room.get_param(
                config, "hygroscopic_buffer_factor",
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
        float(state.get("ua_internal", room.internal_coupling_ua(config)))
    )

    # Consignas de la franja horaria (herencia estancia -> global).
    target_temperature = float(room.hour_param(
        config, "target_temperature", hour, config["target_temperature"]
    ))
    # Consigna en humedad absoluta definida a la temperatura objetivo, con
    # techo de HR a la temperatura real.
    target_w = humidity_control_target(psych, room, config, t_air, pressure, hour)

    # 1. Equipos de la estancia, con disponibilidad horaria
    heater_enabled = bool(
        room.hour_param(config, "heater_enabled", hour, False)
    ) and bool(
        room.hour_param(config, "heater_available", hour, True)
    )
    dehumidifier_enabled = bool(
        room.hour_param(config, "dehumidifier_enabled", hour, False)
    ) and bool(
        room.hour_param(config, "dehumidifier_available", hour, True)
    )
    heater_kw = max(
        0.0, float(room.get_param(config, "heater_kw", 0.0))
    )
    heating_type = room.get_param(config, "heating_type", "butane")
    dehumidifier_l_day = max(
        0.0, float(room.get_param(config, "dehumidifier_l_day", 0.0))
    )
    dehumidifier_power_kw = max(
        0.0, float(room.get_param(config, "dehumidifier_power_kw", 0.0))
    )
    dehumidifier_heat_factor = clamp(
        float(
            room.get_param(
                config, "dehumidifier_heat_factor",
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
        0.0, float(room.get_param(config, "internal_gain_w", 0.0))
    )

    # 2. Ventilación: la ventana abierta aplica su caudal físico completo.
    # El límite solo restringe el caudal adicional de ventilación automática.
    ventilation = state.get("_ventilation_data")
    if not isinstance(ventilation, dict):
        ventilation = calculate_room_ventilation(
            room, state, config, weather, psych, pressure
        )
    ach_window_used = ventilation["ach_window"]
    ach_auto_used = ventilation["ach_auto"]
    ach_total = ventilation["ach_total"]

    # 3. Condensación superficial multisuperficie (T_si = T_in - U * R_si * ΔT)
    #
    # La envolvente y las condiciones sol-aire de cada paño se calculan una
    # sola vez por subpaso y se reutilizan en la condensación y en el balance
    # térmico: antes se recalculaban dos veces con el mismo resultado.
    day_offset = int(hour) // 24
    wall_conditions = room.wall_surface_external_conditions(
        config, weather, day_offset
    )
    envelope = room.envelope_conductance_and_equivalent_temp(
        config, weather, day_offset, wall_conditions=wall_conditions
    )

    surf_cond_kg, glass_cond_kg, surf_latent_w, min_t_si = (
        room.compute_surface_condensation(
            state, config, weather, psych, pressure, dt_s, day_offset,
            envelope=envelope, wall_conditions=wall_conditions
        )
    )
    if surf_cond_kg > 0.0:
        state["condensate_kg"] += surf_cond_kg
        state["condensate_hour_kg"] += surf_cond_kg
        state["glass_condensate_kg"] += glass_cond_kg
        state["glass_condensate_hour_kg"] += glass_cond_kg
        state["condensation"] = True

    # 4. Ocupación y reparto solar
    people = room.occupancy(config, int(weather.get("hour", hour)))
    moisture_per_person = max(
        0.0, float(config.get("moisture_per_person_g_h", 0.0))
    )
    sensible_gain_per_person = max(
        0.0, float(config.get("sensible_gain_per_person_w", 0.0))
    )

    moisture_rate_kg_s = (people * moisture_per_person / 1000.0) / 3600.0
    sensible_w = people * sensible_gain_per_person + internal_gain_w
    solar_w = room.solar_gain_w(weather, config, hour, day_offset)

    solar_mass_frac = clamp(
        float(
            room.get_param(
                config, "solar_mass_fraction",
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
            h_fg_local = psych.latent_heat_vaporization_j_kg(t_air)
            electric_heat_w = dehumidifier_power_kw * 1000.0 * duty_fraction
            latent_heat_w = (extracted_kg * h_fg_local) / dt_s
            dehum_heat_w = (electric_heat_w + latent_heat_w) * dehumidifier_heat_factor

    # 6. Balance térmico 2N con envolvente sol-aire/terreno y calor latente superficial
    ua_env, t_env_eq = envelope[0], envelope[1]
    state["ua_envelope"] = ua_env
    mean_w = 0.5 * (max(0.0, w_initial) + max(0.0, wout))
    cp_moist = Psychrometrics.CP_AIR + Psychrometrics.CP_VAPOUR * mean_w
    ua_vent = (dry_mass * ach_total / 3600.0) * cp_moist
    ua_total = ua_env + ua_vent

    t_ext_effective = (
        (ua_env * t_env_eq + ua_vent * tout) / ua_total
        if ua_total > 1e-9 else tout
    )

    # El calor de condensación se libera en la superficie: se reparte entre
    # el nodo constructivo y el aire, en vez de inyectarlo todo en el aire.
    latent_to_mass = clamp(
        float(config.get("surface_latent_mass_fraction", 0.65)), 0.0, 1.0
    )
    q_air_base = sensible_w + q_solar_air + dehum_heat_w + surf_latent_w * (1.0 - latent_to_mass)
    q_mass_base = q_solar_mass + surf_latent_w * latent_to_mass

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
    t_mass_substep_mean = 0.5 * (t_mass + t_mass_new)
    if 1e-9 < heater_on_seconds < dt_s - 1e-9:
        t_peak, tm_peak = states_after_heater(heater_on_seconds)
        t_air_substep_mean = (
            0.5 * (t_air + t_peak) * (heater_on_seconds / dt_s)
            + 0.5 * (t_peak + t_air_new) * ((dt_s - heater_on_seconds) / dt_s)
        )
        t_mass_substep_mean = (
            0.5 * (t_mass + tm_peak) * (heater_on_seconds / dt_s)
            + 0.5 * (tm_peak + t_mass_new) * ((dt_s - heater_on_seconds) / dt_s)
        )

    # 7. Combustión de butano coherente (121.1 g/kWh_PCI y kg de gas sobre fuel_kwh)
    combustion_g = 0.0
    heater_kwh_th = heater_power_w * heater_on_seconds / 3600000.0
    combustion_rate_kg_s = 0.0
    butane_kg_step = 0.0

    if heating_type == "butane":
        butane_flued = bool(room.get_param(config, "butane_flued", False))

        # Una sola ruta de cálculo: el consumo de gas siempre es
        # calor útil / rendimiento. El vapor de agua de la combustión solo
        # entra en el balance interior si el aparato no está estancado.
        fuel_kwh = heater_energy_kwh(
            heater_kwh_th, heating_type, cop, flued=butane_flued
        )
        butane_kg_step = fuel_kwh / 12.8

        if fuel_kwh > 0.0 and not butane_flued:
            combustion_g = fuel_kwh * float(
                config.get("combustion_moisture_g_kwh", 121.1)
            )
            combustion_rate_kg_s = (combustion_g / 1000.0) / dt_s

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
        decay_rate = mass_flow_vent_kg_s / effective_moisture_mass
        decay = math.exp(-decay_rate * dt_s)
        w = max(0.0, w_eq + (w_initial - w_eq) * decay)
        x = decay_rate * dt_s
        if abs(x) < 1e-8:
            w_substep_mean = 0.5 * (w_initial + w)
        else:
            w_substep_mean = w_eq + (w_initial - w_eq) * (-math.expm1(-x)) / x
        state["ventilation_m3"] += ach_total * volume * dt_h
    else:
        w = max(
            0.0,
            w_initial + (total_moisture_source_kg_s * dt_s) / effective_moisture_mass
        )
        w_substep_mean = 0.5 * (w_initial + w)

    if ach_window_used + ach_auto_used > 0.0:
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
    air_cond = apply_condensation(state, psych, pressure, buffer_factor)
    if air_cond > 0.0:
        # La condensación residual ocurre al final del subpaso; su efecto
        # medio sobre w y T se aproxima como una corrección de medio paso.
        w_substep_mean = max(
            0.0,
            w_substep_mean - 0.5 * air_cond / effective_moisture_mass
        )
        h_fg_local = psych.latent_heat_vaporization_j_kg(t_air_new)
        latent_air_delta_t = (air_cond * h_fg_local) / max(100.0, state["air_capacity"])
        state["temperature"] += latent_air_delta_t
        t_air_substep_mean += 0.5 * latent_air_delta_t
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
        "ventilation_auto_ach": ach_auto_used,
        "heater_kwh_th": heater_kwh_th,
        "heating_type": heating_type,
        "mass_temperature": t_mass_new,
        "t_air_substep_mean": t_air_substep_mean,
        "t_mass_substep_mean": t_mass_substep_mean,
        "w_substep_mean": w_substep_mean,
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
    dew_avg = psych.dew_point(t_avg, w_avg, pressure)
    wet_bulb = psych.wet_bulb_temperature_c(t_avg, w_avg, pressure)

    # Temperatura superficial interior más fría real y condensación acumulada
    tout = float(weather["temperature"])
    t_surface = float(state.get("min_surface_temperature", t))
    t_glass = float(state.get("glass_temperature", t_surface))
    cond_hour = float(state.get("condensate_hour_kg", 0.0))
    glass_cond_hour = float(state.get("glass_condensate_hour_kg", 0.0))

    surface_margin = float(
        state.get("min_surface_dewpoint_margin", float("inf"))
    )
    if not math.isfinite(surface_margin):
        surface_margin = None

    return {
        "hour": hour,
        "weather_hour": weather.get("hour"),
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
        # dew corresponde a la misma condición media que tin_avg/rh_avg;
        # dew_final conserva el punto de rocío del estado al cierre de hora.
        "dew": dew_avg,
        "dew_avg": dew_avg,
        "dew_final": dew,
        # Temperatura superficial interior más baja registrada en la hora
        # (mínimo de todos los subpasos y de todos los cerramientos).
        # No es una media: es el valor que gobierna el riesgo de condensación.
        "surface": t_surface,
        "glass_temperature": t_glass,
        "surface_air_temperature_at_min_surface": state.get(
            "surface_air_temperature_at_min_surface"
        ),
        "surface_dewpoint_at_min_surface": state.get(
            "surface_dewpoint_at_min_surface"
        ),
        "surface_dewpoint_margin_min": surface_margin,
        "surface_temperature_at_min_margin": state.get(
            "surface_temperature_at_min_margin"
        ),
        "surface_air_temperature_at_min_margin": state.get(
            "surface_air_temperature_at_min_margin"
        ),
        "surface_dewpoint_at_min_margin": state.get(
            "surface_dewpoint_at_min_margin"
        ),
        "surface_humidity_ratio_at_min_margin_g_kg": (
            None if state.get("surface_humidity_ratio_at_min_margin") is None
            else float(state["surface_humidity_ratio_at_min_margin"]) * 1000.0
        ),
        "condensation_risk": (
            surface_margin is not None and surface_margin <= 0.0
        ),
        "condensation": (
            (surface_margin is not None and surface_margin <= 0.0)
            or cond_hour > 0.0
        ),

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

WEATHER_ROW_KEYS = (
    "hour",
    "temperature",
    "rh",
    "solar",
    "wind_speed_m_s",
    "wind_direction_deg",
    "dni",
    "dhi"
)


def weather_row_editable(row):
    """
    Campos editables de una fila meteorológica.

    Acepta tanto el formato de lista ([hora, T, HR, GHI, viento, dirección,
    DNI, DHI]) como el de diccionario, para que la interfaz no dependa de la
    representación concreta.
    """

    fields = normalize_weather_row(row)

    return {key: fields[key] for key in WEATHER_ROW_KEYS}


def apply_weather_row_edit(row, **values):
    """
    Devuelve la fila con los campos indicados actualizados.

    Se conserva el formato original (lista o diccionario) y los campos no
    editados: antes la interfaz reconstruía la fila con ocho posiciones fijas
    y perdía cualquier dato adicional o rompía las filas en diccionario.
    """

    unknown = set(values) - set(WEATHER_ROW_KEYS)

    if unknown:
        raise ValueError(
            "Campos meteorológicos desconocidos: %s" %
            ", ".join(sorted(unknown))
        )

    if isinstance(row, dict):
        updated = copy.deepcopy(row)
        for key, value in values.items():
            updated[key] = value
        return updated

    updated = list(row)

    while len(updated) < len(WEATHER_ROW_KEYS):
        updated.append(None)

    for position, key in enumerate(WEATHER_ROW_KEYS):
        if key in values:
            updated[position] = values[key]

    return updated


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
        conn_type = item.get("type", "open")
        defaults = DOOR_DEFAULTS.get(conn_type, DOOR_DEFAULTS["open"])
        item.setdefault("opening_factor", defaults.get("opening_factor", 1.0))

        connections.append(item)

    return connections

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

    # Toda la normalización y preparación se realiza sobre una copia privada:
    # la configuración viva de la interfaz nunca se modifica en una simulación.
    config = normalize_config(config)
    hours = int(hours)
    validate_config(config, hours=hours)

    psych = Psychrometrics()

    rooms_cfg = [Room(r) for r in copy.deepcopy(config.get("rooms", []))]

    if not rooms_cfg:
        raise ValueError(
            "No hay estancias configuradas."
        )

    pressure = resolve_pressure_pa(config)

    # La alineación se realiza sobre una copia privada. No se debe modificar
    # config["weather"], porque el usuario puede volver a simular con el mismo
    # perfil y obtendría una segunda interpolación distinta.
    raw_weather_rows = config.get("weather", [])
    weather_rows = align_weather_midpoint(
        copy.deepcopy(raw_weather_rows)
    )

    if len(weather_rows) < min(hours, 24):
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

    timeline = build_weather_timeline(
        weather_rows,
        weather_times,
        hours
    )

    for hour, (wx_row, timestamp) in enumerate(timeline):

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
            state["min_surface_temperature"] = float("inf")
            state["min_surface_dewpoint_margin"] = float("inf")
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
                ventilation = calculate_room_ventilation(
                    room, states[r_name], config, weather, psych, pressure
                )
                states[r_name]["_ventilation_data"] = ventilation
                states[r_name]["_window_airflow"] = ventilation["q_window_m3_h"]
                states[r_name]["_external_ventilation_m3_h"] = ventilation["external_m3_h"]

            # B. Intercambio entre estancias.
            #
            # Se utilizan todos los estados simultáneamente.
            exchange_air_between_rooms(
                room_map, states, connections, pressure, dt_s, config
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

                hour_data[name]["mass_temperature_sum"] += data.get(
                    "t_mass_substep_mean", states[name].get("mass_temperature", states[name]["temperature"])
                )

                hour_data[name]["humidity_ratio_sum"] += data.get(
                    "w_substep_mean", states[name]["w"]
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
        mean_dew_avg = psych.dew_point(
            mean_t_avg,
            mean_w_avg,
            pressure
        )

        mean_wet_bulb = psych.wet_bulb_temperature_c(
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
            "weather_hour": room_rows[0].get("weather_hour"),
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

            "dew": mean_dew_avg,
            "dew_avg": mean_dew_avg,
            "dew_final": mean_dew,
            # Media de los mínimos horarios de cada estancia. El riesgo
            # global se marca si cualquier estancia lo presenta.
            "surface": mean_surface,

            # Agregados de riesgo: la hora se marca en riesgo si cualquier
            # estancia lo está; el margen es el de la estancia más expuesta.
            "surface_dewpoint_margin_min": min(
                (
                    float(row["surface_dewpoint_margin_min"])
                    for row in room_rows
                    if row.get("surface_dewpoint_margin_min") is not None
                ),
                default=None,
            ),
            "glass_temperature": min(
                float(row.get("glass_temperature", row.get("surface", 0.0)))
                for row in room_rows
            ),
            "condensation_risk": any(
                row.get("condensation_risk", False)
                for row in room_rows
            ),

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
            "window_airflow_m3_h",
            None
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
        room.setdefault("floor_ground_u", None)
        room.setdefault("wall_orientation", "AVERAGE")
        room.setdefault("roof_tilt_deg", 0.0)
        room.setdefault("roof_azimuth_deg", 180.0)
        room.setdefault("wall_groups", [])
        room.setdefault("butane_flued", None)
        room.setdefault("window_open_ratio", 0.5)
        room.setdefault("window_open_height", 1.2)
        room.setdefault("window_ventilation_mode", "single_sided")
        room.setdefault("hourly_profile", {"slots": [{} for _ in range(24)]})

ROOM_NUMERIC_KEYS = (
    "height", "floor_area", "window_area", "wall_area", "roof_area",
    "floor_exposed_area", "window_u", "wall_u", "roof_u", "floor_u",
    "floor_ground_u", "air_changes_h", "thermal_mass_j_m2k",
    "people", "internal_gain_w", "heater_kw", "dehumidifier_l_day",
    "dehumidifier_power_kw", "window_airflow_m3_h",
    "window_discharge_coefficient", "window_open_ratio",
    "window_open_height", "hygroscopic_buffer_factor",
    "internal_coupling_w_m2k", "solar_mass_fraction",
    "roof_tilt_deg", "roof_azimuth_deg",
)

ROOM_BOOLEAN_KEYS = (
    "windows_open", "heater_enabled", "dehumidifier_enabled",
    "floor_against_ground", "butane_flued",
)


def _to_number(value):
    """
    Convierte un valor a número admitiendo coma decimal.

    Los JSON editados a mano y los CSV en español usan "15,5"; aceptarlo aquí
    evita que la carga falle por un detalle de formato.
    """

    if isinstance(value, str):
        value = value.strip().replace(",", ".")
        if value == "":
            raise ValueError("valor vacío")

    return float(value)


HOURLY_NUMERIC_KEYS = ("target_temperature", "target_rh")
HOURLY_BOOLEAN_KEYS = (
    "heater_available", "dehumidifier_available", "ventilation_available",
)


def normalize_hourly_profile(profile):
    """
    Normaliza el perfil horario de una estancia a 24 franjas.

    Cada franja es un diccionario con cero o más de estas claves:
    target_temperature, target_rh, heater_available,
    dehumidifier_available y ventilation_available. Los valores vacíos se
    eliminan para que la herencia estancia -> global funcione.
    """
    slots = []
    if isinstance(profile, dict):
        raw = profile.get("slots")
        if isinstance(raw, list):
            slots = raw
    elif isinstance(profile, list):
        slots = profile

    clean = []
    for index in range(24):
        slot = slots[index] if index < len(slots) else {}
        item = {}
        if isinstance(slot, dict):
            for key in HOURLY_NUMERIC_KEYS:
                value = slot.get(key)
                if value in (None, ""):
                    continue
                try:
                    item[key] = _to_number(value)
                except (TypeError, ValueError):
                    raise ValueError(
                        "Franja horaria %d con valor no numérico en %s: %r"
                        % (index, key, value)
                    )
            for key in HOURLY_BOOLEAN_KEYS:
                value = slot.get(key)
                if value in (None, ""):
                    continue
                if isinstance(value, str):
                    item[key] = value.strip().lower() in ("1", "true", "si", "sí", "yes", "x")
                else:
                    item[key] = bool(value)
        clean.append(item)
    return {"slots": clean}


def normalize_room(room):
    """
    Devuelve una copia normalizada de una estancia.

    - Completa los valores por defecto que el motor espera encontrar.
    - Convierte a número los campos numéricos que lleguen como texto (por
      ejemplo, desde un JSON editado a mano o desde la interfaz).
    - Elimina claves heredadas que el motor ya no utiliza y migra las que
      tienen sustituto (window_opening_area_m2 -> window_open_ratio).

    No valida rangos físicos: de eso se encarga validate_config.
    """

    data = copy.deepcopy(dict(room))

    # Claves heredadas.
    data.pop("wind_factor", None)
    data.pop("window_opening_area_m2", None)
    data.pop("_people_override", None)

    for key in ROOM_BOOLEAN_KEYS:
        if key in data and data[key] is not None:
            data[key] = bool(data[key])

    for key in ROOM_NUMERIC_KEYS:
        value = data.get(key)
        if value in (None, ""):
            continue
        try:
            data[key] = _to_number(value)
        except (TypeError, ValueError):
            raise ValueError(
                "La estancia %r tiene un valor no numérico en %s: %r"
                % (data.get("name"), key, value)
            )

    groups = data.get("wall_groups")
    if isinstance(groups, list):
        clean_groups = []
        for group in groups:
            if not isinstance(group, dict):
                continue
            item = dict(group)
            for key in ("area_m2", "u_value"):
                if item.get(key) not in (None, ""):
                    try:
                        item[key] = _to_number(item[key])
                    except (TypeError, ValueError):
                        raise ValueError(
                            "Grupo de muro no numérico en %s: %r"
                            % (key, item[key])
                        )
            item.setdefault("orientation", "AVERAGE")
            clean_groups.append(item)
        data["wall_groups"] = clean_groups

    window_groups = data.get("window_groups")
    if isinstance(window_groups, list):
        data["window_groups"] = [
            dict(group) for group in window_groups if isinstance(group, dict)
        ]

    data["hourly_profile"] = normalize_hourly_profile(
        data.get("hourly_profile")
    )

    _ensure_room_defaults([data])
    return data


def migrate_config(data):
    """
    Migra una configuración de una versión anterior del esquema.

    Devuelve (configuración migrada, lista de cambios aplicados). No modifica
    el diccionario recibido. La migración es idempotente: aplicarla dos veces
    no produce cambios adicionales.
    """

    config = copy.deepcopy(dict(data))
    changes = []

    version = config.get("config_version")
    try:
        version = 1 if version is None else int(version)
    except (TypeError, ValueError):
        version = 1

    # v1 -> v2: la hora de ocupación se expresa de 0 a 23.
    # 24 significaba "hasta el final del día", que es exactamente la hora 23
    # en la convención actual (23 abarca de 23:00 a 23:59:59).
    if int(config.get("occupancy_end", 0) or 0) == 24:
        config["occupancy_end"] = 23
        changes.append(
            "occupancy_end 24 -> 23 (la hora 23 ya incluye hasta las 23:59:59)"
        )

    # v1 -> v2: window_opening_area_m2 se sustituye por window_open_ratio.
    for room in config.get("rooms", []) or []:
        if not isinstance(room, dict):
            continue

        if "wind_factor" in room:
            room.pop("wind_factor", None)
            changes.append(
                "%s: se elimina wind_factor (no intervenía en el cálculo)"
                % room.get("name")
            )

        opening_area = room.pop("window_opening_area_m2", None)
        if opening_area not in (None, ""):
            try:
                opening_area = float(opening_area)
                window_area = float(room.get("window_area", 0.0) or 0.0)
            except (TypeError, ValueError):
                opening_area = 0.0
                window_area = 0.0

            if window_area > 0.0:
                ratio = clamp(opening_area / window_area, 0.0, 1.0)
                room["window_open_ratio"] = round(ratio, 4)
                changes.append(
                    "%s: window_opening_area_m2 %g -> window_open_ratio %g"
                    % (room.get("name"), opening_area, room["window_open_ratio"])
                )

    if config.get("timezone_name") is None and config.get("weather_timezone"):
        config["timezone_name"] = config["weather_timezone"]
        changes.append(
            "timezone_name toma el valor del perfil meteorológico (%s)"
            % config["timezone_name"]
        )

    config["config_version"] = CONFIG_VERSION

    return config, changes


def normalize_config(config):
    """
    Devuelve una configuración completa y coherente con el esquema actual.

    Se aplica al cargar un JSON, al recibirlo desde la interfaz y en los
    tests. Nunca modifica el diccionario original, de modo que la
    configuración viva de la interfaz no se altera al simular.
    """

    config, changes = migrate_config(config)

    for key, value in DEFAULT_CONFIG.items():
        if key not in config or config[key] is None and value is not None:
            if key == "rooms":
                continue
            config[key] = copy.deepcopy(value)

    # Convención horaria 0-23: el motor no puede representar la hora 24, de
    # modo que cualquier valor fuera de rango se acota aquí. validate_config
    # sigue avisando de los valores inválidos que lleguen sin normalizar.
    for key in ("occupancy_start", "occupancy_end"):
        try:
            value = int(config.get(key, 0))
        except (TypeError, ValueError):
            value = 0
        config[key] = max(0, min(23, value))

    config.setdefault("connections", [])
    config.setdefault("weather", [])

    rooms = config.get("rooms") or []
    config["rooms"] = [normalize_room(room) for room in rooms if isinstance(room, dict)]

    connections = []
    for connection in config.get("connections") or []:
        if not isinstance(connection, dict):
            continue
        item = dict(connection)
        item.setdefault("type", "open")
        defaults = DOOR_DEFAULTS.get(item["type"], DOOR_DEFAULTS["open"])
        for key, value in defaults.items():
            item.setdefault(key, value)
        connections.append(item)
    config["connections"] = connections

    if changes:
        LOGGER.info("Configuración migrada: %s", "; ".join(changes))

    return config


def load_config(path=CONFIG_FILE):
    """
    Carga un JSON de configuración y lo devuelve normalizado.

    Si el fichero no existe se devuelve la configuración por defecto. Los
    ficheros de versiones anteriores se migran automáticamente.
    """

    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        if not isinstance(data, dict):
            raise ValueError(
                "El fichero de configuración %s no contiene un objeto JSON." % path
            )

        return normalize_config(data)

    return normalize_config(DEFAULT_CONFIG)


def save_config(config, path=CONFIG_FILE):
    """Guarda la configuración normalizada, con su versión de esquema."""

    data = normalize_config(config)

    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def validate_config(config, hours=None):
    """Valida parámetros físicos y el número de horas requerido por la simulación."""
    positive = (
        "pressure_pa",
        "thermal_mass_j_m2k"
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

    # Rangos de los parámetros globales que consume el modelo. Se comprueban
    # aquí, en un solo sitio, para que interfaz, JSON y tests compartan límites.
    ranges = (
        ("target_temperature", -20.0, 40.0, "La temperatura de consigna"),
        ("initial_temperature", -20.0, 40.0, "La temperatura inicial"),
        ("exterior_absorptance", 0.0, 1.0, "La absortancia exterior"),
        ("solar_ground_reflectance", 0.0, 1.0, "El albedo del terreno"),
        ("surface_latent_mass_fraction", 0.0, 1.0,
         "La fracción de calor latente a la masa"),
        ("solar_mass_fraction", 0.0, 1.0, "La fracción solar a la masa"),
        ("dehumidifier_heat_factor", 0.0, 1.0,
         "El factor de calor del deshumidificador"),
        ("hygroscopic_buffer_factor", 1.0, 20.0,
         "El factor de amortiguación higroscópica"),
    )

    for key, low, high, label in ranges:
        value = config.get(key)
        if value in (None, ""):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError("%s debe ser un número (%s)." % (label, key))
        if not low <= number <= high:
            raise ValueError(
                "%s debe estar entre %g y %g (%s = %g)."
                % (label, low, high, key, number)
            )

    version = config.get("config_version")
    if version is not None:
        try:
            version = int(version)
        except (TypeError, ValueError):
            raise ValueError("config_version debe ser un entero.")
        if version > CONFIG_VERSION:
            raise ValueError(
                "La configuración usa el esquema v%d, más reciente que el "
                "soportado por este motor (v%d). Actualice el programa."
                % (version, CONFIG_VERSION)
            )

    weather = config.get("weather") or []
    required_weather_hours = 1 if hours is None else max(1, min(24, int(hours)))
    if len(weather) < required_weather_hours:
        raise ValueError(
            "El perfil meteorológico contiene %d horas; se necesitan al menos %d."
            % (len(weather), required_weather_hours)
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

        if room.get("heater_enabled", False):
            room_heater_kw = room.get("heater_kw", config.get("heater_kw", 0.0))
            if room_heater_kw is None or float(room_heater_kw) <= 0.0:
                raise ValueError(
                    "%s: la calefacción está habilitada, pero su potencia no es positiva." % name
                )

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
            "roof_u", "floor_u", "floor_ground_u", "air_changes_h",
            "thermal_mass_j_m2k", "window_discharge_coefficient"
        ):
            value = room.get(key)
            # None en floor_ground_u significa heredar floor_u.
            if value not in (None, "") and float(value) < 0:
                raise ValueError(
                    "%s: %s no puede ser negativo." % (name, key)
                )

        custom_flow = room.get("window_airflow_m3_h")

        if custom_flow is not None and float(custom_flow) < 0:
            raise ValueError(
                "%s: el caudal de ventana no puede ser negativo." % name
            )

        roof_tilt = float(room.get("roof_tilt_deg", 0.0))
        roof_azimuth = float(room.get("roof_azimuth_deg", 180.0))
        if not 0.0 <= roof_tilt <= 90.0:
            raise ValueError("%s: roof_tilt_deg debe estar entre 0 y 90 grados." % name)
        if not 0.0 <= roof_azimuth <= 360.0:
            raise ValueError("%s: roof_azimuth_deg debe estar entre 0 y 360 grados." % name)

        orientation = str(room.get("wall_orientation", "AVERAGE")).strip().upper()
        if orientation not in set(SOLAR_ORIENTATIONS) | {"AVERAGE", "MEDIA", "DESCONOCIDA"}:
            raise ValueError("%s: orientación de muro no válida: %s" % (name, orientation))

        for wall_group in room.get("wall_groups", []) or []:
            if float(wall_group.get("area_m2", 0.0)) < 0.0 or float(wall_group.get("u_value", room.get("wall_u", 0.0))) < 0.0:
                raise ValueError("%s: área o U de un grupo de muro no puede ser negativa." % name)
            orient = str(wall_group.get("orientation", "AVERAGE")).strip().upper()
            if orient not in set(SOLAR_ORIENTATIONS) | {"AVERAGE", "MEDIA", "DESCONOCIDA"}:
                raise ValueError("%s: orientación de grupo de muro no válida: %s" % (name, orient))

        open_ratio = room.get("window_open_ratio")
        if open_ratio is not None and not 0.0 <= float(open_ratio) <= 1.0:
            raise ValueError(
                "%s: window_open_ratio debe estar entre 0 y 1." % name
            )

        open_height = room.get("window_open_height")
        if open_height is not None and not 0.0 < float(open_height) <= 5.0:
            raise ValueError(
                "%s: window_open_height debe estar entre 0 y 5 m." % name
            )

        vent_mode = str(
            room.get("window_ventilation_mode", "single_sided")
        ).strip().lower()
        if vent_mode not in ("single_sided", "cross"):
            raise ValueError(
                "%s: modo de ventilación no válido: %s "
                "(use single_sided o cross)." % (name, vent_mode)
            )

        cd_window = room.get("window_discharge_coefficient")
        if cd_window is not None and not 0.0 <= float(cd_window) <= 1.0:
            raise ValueError(
                "%s: window_discharge_coefficient debe estar entre 0 y 1."
                % name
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

        conn_type = connection.get("type", "open")
        if conn_type not in DOOR_DEFAULTS:
            raise ValueError(
                "Tipo de conexión no válido: %s (admitidos: %s)."
                % (conn_type, ", ".join(sorted(DOOR_DEFAULTS)))
            )

        for key in ("width_m", "height_m"):
            value = connection.get(key)
            if value not in (None, "") and float(value) <= 0.0:
                raise ValueError(
                    "La %s de la conexión entre %s y %s debe ser positiva."
                    % (key, a, b)
                )

        cd_conn = connection.get("discharge_coefficient")
        if cd_conn not in (None, "") and not 0.0 <= float(cd_conn) <= 1.0:
            raise ValueError(
                "El coeficiente de descarga de la conexión entre %s y %s "
                "debe estar entre 0 y 1." % (a, b)
            )

        partition_ua = connection.get("partition_ua_w_k")
        if partition_ua not in (None, "") and float(partition_ua) < 0.0:
            raise ValueError(
                "La transmitancia del tabique entre %s y %s no puede ser "
                "negativa." % (a, b)
            )

        door_u = connection.get("door_u_w_m2k")
        if door_u not in (None, "") and not 0.0 < float(door_u) <= 10.0:
            raise ValueError(
                "La U de la hoja de puerta entre %s y %s debe estar entre 0 y "
                "10 W/m²K." % (a, b)
            )

        factor = float(
            connection.get("ventilation_transfer_factor", 0.0)
        )
        opening_factor = float(connection.get(
            "opening_factor",
            DOOR_DEFAULTS.get(connection.get("type", "open"), DOOR_DEFAULTS["open"]).get("opening_factor", 1.0)
        ))

        if not 0.0 <= factor <= 1.0:
            raise ValueError(
                "El factor de transferencia debe estar entre 0 y 1."
            )
        if not 0.0 <= opening_factor <= 1.0:
            raise ValueError("El factor de apertura debe estar entre 0 y 1.")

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

    # Convención horaria 0-23 con hora final inclusiva. No existe la hora 24:
    # el día completo se expresa 0-23. Si inicio es mayor que fin, el horario
    # cruza la medianoche; si coinciden, la ocupación dura una hora.
    occupancy_start = config.get(
        "occupancy_start", DEFAULT_CONFIG["occupancy_start"]
    )
    occupancy_end = config.get("occupancy_end", DEFAULT_CONFIG["occupancy_end"])

    for label, value in (
        ("inicio", occupancy_start),
        ("fin", occupancy_end),
    ):
        try:
            hour_value = int(value)
        except (TypeError, ValueError):
            raise ValueError(
                "La hora de %s de ocupación debe ser un número entero de 0 a 23."
                % label
            )
        if not 0 <= hour_value <= 23:
            raise ValueError(
                "La hora de %s de ocupación debe estar entre 0 y 23 "
                "(la hora 23 abarca hasta las 23:59:59; no se usa la hora 24)."
                % label
            )

    for key, low, high, label in (
        ("latitude_deg", -90.0, 90.0, "La latitud"),
        ("longitude_deg", -180.0, 180.0, "La longitud"),
        ("altitude_m", -500.0, 9000.0, "La altitud"),
    ):
        value = config.get(key)
        if value in (None, ""):
            continue
        try:
            number = float(value)
        except (TypeError, ValueError):
            raise ValueError("%s debe ser un número (%s)." % (label, key))
        if not low <= number <= high:
            raise ValueError(
                "%s debe estar entre %g y %g (%s = %g)."
                % (label, low, high, key, number)
            )

    tz_name = config.get("timezone_name")

    if tz_name not in (None, ""):
        if ZoneInfo is None:
            # Python 3.8 sin zoneinfo ni backports: la zona IANA no puede
            # resolverse, pero el programa sigue siendo utilizable con el
            # desfase solar. Se avisa y no se rechaza la configuración.
            LOGGER.warning(
                "Sin soporte de zona horaria IANA en este Python; "
                "se ignora timezone_name=%r y se aplica el desfase solar.",
                tz_name,
            )
        elif resolve_timezone(tz_name) is None:
            raise ValueError(
                "Zona horaria no válida: %s. Use un identificador IANA, "
                "por ejemplo Europe/Madrid." % tz_name
            )

    if not 0.0 <= float(config.get("surface_latent_mass_fraction", 0.65)) <= 1.0:
        raise ValueError("surface_latent_mass_fraction debe estar entre 0 y 1.")

    # Aire anexo: si está activado, su temperatura debe ser un número realista.
    # No se exige que sea mayor o menor que el exterior, porque el usuario
    # puede querer simular un sótano frío o un piso superior caliente.
    if bool(config.get("adjacent_air_enabled", False)):
        try:
            t_adjacent = float(config.get("adjacent_air_temperature"))
        except (TypeError, ValueError):
            raise ValueError(
                "La temperatura del aire anexo debe ser un número en °C."
            )
        if not -30.0 <= t_adjacent <= 60.0:
            raise ValueError(
                "La temperatura del aire anexo debe estar entre -30 y 60 °C."
            )

    if float(config.get("ventilation_max_ach", 0.0)) < 0:
        raise ValueError(
            "La ventilación máxima no puede ser negativa."
        )

def wall_group_effective_area(room):
    """Área de grupos de muro con U activa; usa wall_area si no hay grupos."""
    groups = room.get("wall_groups")
    if isinstance(groups, list) and groups:
        fallback_u = float(room.get("wall_u", 0.0) or 0.0)
        total_area = 0.0
        for group in groups:
            area = max(0.0, float(group.get("area_m2", 0.0) or 0.0))
            raw_u = group.get("u_value", fallback_u)
            u_value = max(
                0.0,
                float(fallback_u if raw_u in (None, "") else raw_u)
            )
            if area > 0.0 and u_value > 0.0:
                total_area += area
        return total_area

    return max(0.0, float(room.get("wall_area", 0.0) or 0.0))


def wall_u_equivalent(room):
    """U media de los grupos de muro, ponderada por superficie (W/m²K)."""
    groups = room.get("wall_groups")
    if isinstance(groups, list) and groups:
        fallback_u = float(room.get("wall_u", 0.0) or 0.0)
        total_area = 0.0
        total_ua = 0.0

        for group in groups:
            area = max(0.0, float(group.get("area_m2", 0.0) or 0.0))
            raw_u = group.get("u_value", fallback_u)
            u_value = max(
                0.0,
                float(fallback_u if raw_u in (None, "") else raw_u)
            )
            if area > 0.0 and u_value > 0.0:
                total_area += area
                total_ua += area * u_value

        if total_area > 0.0:
            return total_ua / total_area

    return max(0.0, float(room.get("wall_u", 0.0) or 0.0))


def set_wall_u_equivalent(room, target_u):
    """
    Ajusta la U equivalente escalando todos los grupos activos por el mismo
    factor. Conserva las proporciones relativas y sincroniza wall_u agregado.
    """
    target = clamp(float(target_u), 0.15, 4.5)
    groups = room.get("wall_groups")

    if isinstance(groups, list) and groups:
        fallback_u = float(room.get("wall_u", 0.0) or 0.0)
        active_groups = []
        total_area = 0.0
        total_ua = 0.0

        for group in groups:
            area = max(0.0, float(group.get("area_m2", 0.0) or 0.0))
            raw_u = group.get("u_value", fallback_u)
            u_value = max(
                0.0,
                float(fallback_u if raw_u in (None, "") else raw_u)
            )
            if area > 0.0 and u_value > 0.0:
                active_groups.append((group, area, u_value))
                total_area += area
                total_ua += area * u_value

        if active_groups and total_area > 0.0 and total_ua > 0.0:
            scale = target / (total_ua / total_area)
            updated_ua = 0.0

            for group, area, old_u in active_groups:
                new_u = round(clamp(old_u * scale, 0.15, 4.5), 4)
                group["u_value"] = new_u
                updated_ua += area * new_u

            room["wall_u"] = round(updated_ua / total_area, 4)
            return room["wall_u"]

        # Hay grupos definidos pero ninguno con U activa: si al menos tienen
        # superficie, se les asigna la U objetivo. Escribir solo room["wall_u"]
        # no tendría efecto, porque con grupos el motor ignora ese campo.
        area_groups = [
            (group, max(0.0, float(group.get("area_m2", 0.0) or 0.0)))
            for group in groups
        ]
        area_groups = [(group, area) for group, area in area_groups if area > 0.0]

        if area_groups:
            for group, _ in area_groups:
                group["u_value"] = round(target, 4)

            room["wall_u"] = round(target, 4)
            return room["wall_u"]

        raise ValueError(
            "La estancia no tiene superficie de muro con U definida; "
            "no es posible ajustar la U equivalente."
        )

    room["wall_u"] = round(target, 4)
    return room["wall_u"]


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
        y devuelve el error medio por estancia en T (°C) y w (kg/kg),
        comparando cada observación con la predicción de su misma frontera horaria.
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

        # La hora de una observación identifica una frontera temporal. El
        # calibrador debe comparar la medición con tin_pred/rh_pred guardados
        # en esa misma frontera, no con el final de la hora siguiente.
        sim_cfg = copy.deepcopy(current_cfg)
        pressure = resolve_pressure_pa(sim_cfg)
        sim_cfg["pressure_pa"] = pressure

        sim_res = simulate_with_assimilation(
            sim_cfg,
            observations=observations,
            selected_room=None,
            hours=hours_to_sim,
            substep_minutes=5,
            auto_calibrate=False
        )
        rooms_sim = sim_res.get("rooms", {})

        residuals = {}
        for obs in observations:
            r_name = obs["room"]
            h = int(obs["hour"])
            if r_name not in rooms_sim or h >= len(rooms_sim[r_name]):
                continue

            pred_row = rooms_sim[r_name][h]
            if pred_row.get("tin_pred") is None or pred_row.get("rh_pred") is None:
                continue

            t_meas = float(obs["tin"])
            rh_meas = float(obs["rh"])
            w_meas = self.psych.humidity_ratio(t_meas, rh_meas, pressure)

            t_pred = float(pred_row["tin_pred"])
            rh_pred = float(pred_row["rh_pred"])
            w_pred = self.psych.humidity_ratio(t_pred, rh_pred, pressure)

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

                # 2. Ajuste de pérdidas de envolvente (U equivalente de muros)
                t_out_avg = sum(
                    float(w_row[1]) for w_row in self.cfg.get("weather", [])[:12]
                ) / max(1, min(12, len(self.cfg.get("weather", []))))
                delta_t_ext = float(self.cfg["initial_temperature"]) - t_out_avg

                if (
                    abs(delta_t_ext) > 2.0
                    and wall_group_effective_area(room) > 0.0
                ):
                    u_old = wall_u_equivalent(room)
                    # Se escalan las U de todos los grupos por el mismo factor.
                    u_step = -self.lr * (mean_err_t / delta_t_ext) * 0.4
                    set_wall_u_equivalent(
                        room,
                        clamp(u_old + u_step, 0.15, 4.5)
                    )

                # 3. Ajuste de amortiguamiento higroscópico (hygroscopic_buffer_factor)
                # Si la amplitud de oscilación real de humedad es menor que la predicha -> subir buffer
                rmse_w = sum(base_res[r_name]["abs_err_w"]) / len(base_res[r_name]["abs_err_w"])
                if rmse_w > 0.0005:
                    buf_old = float(
                        Room(room).get_param(
                            self.cfg, "hygroscopic_buffer_factor",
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

            # Convención 0-23: un CSV exportado con 24 (medianoche del día
            # siguiente) se interpreta como la hora 0, igual que 0-24 h.
            hour_val %= 24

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
            # Override temporal y exclusivo de esta estancia.
            room["_people_override"] = max(0, int(round(r_obs["people"])))

    return step_cfg


def build_result_from_room_records(config, hourly_records, states, hours,
                                   psych, pressure):
    """Agrega los resultados asimilados de las estancias sin simular de nuevo."""
    room_order = list(hourly_records.keys())
    room_summary = {}

    total_volume = sum(float(states[name]["volume"]) for name in room_order)
    total_capacity = sum(float(states[name]["capacity"]) for name in room_order)

    for name in room_order:
        rows = hourly_records[name]
        if not rows:
            continue
        last = rows[-1]
        room_summary[name] = {
            "tin": last["tin"],
            "mass_temperature": last.get("mass_temperature", last["tin"]),
            "rh": last["rh"],
            "w_g_kg": last["w_g_kg"],
            "wet_bulb_c": last.get("wet_bulb_c", last["tin"]),
            "condensate_kg": sum(r.get("condensate_kg", 0.0) for r in rows),
            "glass_condensate_kg": sum(r.get("glass_condensate_kg", 0.0) for r in rows),
            "volume": float(states[name]["volume"]),
            "capacity": float(states[name]["capacity"]),
            "ua": sum(r.get("ua", 0.0) for r in rows) / len(rows)
        }

    global_results = []
    for index in range(int(hours)):
        room_rows = [hourly_records[name][index] for name in room_order
                     if index < len(hourly_records[name])]
        if not room_rows:
            continue

        masses = [max(0.01, float(r.get("dry_air_kg", 0.0)))
                  for r in room_rows]
        total_dry_mass = sum(masses)

        def weighted(key, fallback="tin"):
            return sum(
                float(row.get(key, row.get(fallback, 0.0))) * mass
                for row, mass in zip(room_rows, masses)
            ) / max(0.01, total_dry_mass)

        total_mass_capacity = sum(
            max(0.001, float(r.get("mass_capacity_mj_k", 0.0)))
            for r in room_rows
        )
        mean_mass_t = sum(
            float(r.get("mass_temperature", r["tin"]))
            * max(0.001, float(r.get("mass_capacity_mj_k", 0.0)))
            for r in room_rows
        ) / total_mass_capacity
        mean_mass_t_avg = sum(
            float(r.get("mass_temperature_avg", r.get("tin_avg", r["tin"])))
            * max(0.001, float(r.get("mass_capacity_mj_k", 0.0)))
            for r in room_rows
        ) / total_mass_capacity

        mean_t = weighted("tin")
        mean_w = weighted("w_g_kg") / 1000.0
        mean_t_avg = weighted("tin_avg")
        mean_w_avg = weighted("w_g_kg_avg") / 1000.0
        mean_surface = weighted("surface")
        mean_rh = psych.relative_humidity(mean_t, mean_w, pressure)
        mean_rh_avg = psych.relative_humidity(mean_t_avg, mean_w_avg, pressure)
        mean_dew = psych.dew_point(mean_t, mean_w, pressure)
        mean_dew_avg = psych.dew_point(mean_t_avg, mean_w_avg, pressure)
        mean_wet_bulb = psych.wet_bulb_temperature_c(
            mean_t_avg, mean_w_avg, pressure
        )

        def sum_key(key):
            return sum(float(row.get(key, 0.0)) for row in room_rows)

        diag_rows = [r for r in room_rows if r.get("tin_meas") is not None]
        diag_mass = [max(0.01, float(r.get("dry_air_kg", 0.0))) for r in diag_rows]
        diag_mass_total = sum(diag_mass)

        def weighted_diag(key):
            if not diag_rows:
                return None
            return sum(float(row[key]) * mass for row, mass in zip(diag_rows, diag_mass)) / max(0.01, diag_mass_total)

        global_results.append({
            "hour": index,
            "weather_hour": room_rows[0].get("weather_hour"),
            "time": room_rows[0].get("time"),
            "tin": mean_t,
            "rh": mean_rh,
            "w_g_kg": mean_w * 1000.0,
            "tin_avg": mean_t_avg,
            "rh_avg": mean_rh_avg,
            "w_g_kg_avg": mean_w_avg * 1000.0,
            "wet_bulb_c": mean_wet_bulb,
            "hygrothermal_index_c": mean_wet_bulb,
            "dew": mean_dew_avg,
            "dew_avg": mean_dew_avg,
            "dew_final": mean_dew,
            # Media de los mínimos horarios de cada estancia. El riesgo
            # global se marca si cualquier estancia lo presenta.
            "surface": mean_surface,

            # Agregados de riesgo: la hora se marca en riesgo si cualquier
            # estancia lo está; el margen es el de la estancia más expuesta.
            "surface_dewpoint_margin_min": min(
                (
                    float(row["surface_dewpoint_margin_min"])
                    for row in room_rows
                    if row.get("surface_dewpoint_margin_min") is not None
                ),
                default=None,
            ),
            "glass_temperature": min(
                float(row.get("glass_temperature", row.get("surface", 0.0)))
                for row in room_rows
            ),
            "condensation_risk": any(
                row.get("condensation_risk", False)
                for row in room_rows
            ),
            "condensation": any(r.get("condensation", False) for r in room_rows),
            "tout": room_rows[0]["tout"],
            "rhout": room_rows[0]["rhout"],
            "solar": room_rows[0]["solar"],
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
            "assimilation_time_hour": index if diag_rows else None,
            "tin_pred": weighted_diag("tin_pred"),
            "tin_meas": weighted_diag("tin_meas"),
            "rh_pred": weighted_diag("rh_pred"),
            "rh_meas": weighted_diag("rh_meas"),
            "glass_condensate_kg": sum_key("glass_condensate_kg")
        })

    total_ua = sum(data["ua"] for data in room_summary.values())
    return {
        "room": "TODA LA VIVIENDA",
        "results": global_results,
        "global_results": global_results,
        "rooms": hourly_records,
        "room_results": room_summary,
        "room_order": room_order,
        "ua": total_ua,
        "volume": total_volume,
        "capacity": total_capacity
    }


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

    working_cfg = normalize_config(config)
    validate_config(working_cfg, hours=hours)

    working_cfg["pressure_pa"] = resolve_pressure_pa(working_cfg)

    psych = Psychrometrics()
    pressure = float(working_cfg["pressure_pa"])
    lr = 0.05  # Tasa de aprendizaje online por hora observada

    # Agrupar observaciones por índice horario
    obs_by_hour = {}
    for obs in observations:
        h = int(obs["hour"])
        obs_by_hour.setdefault(h, []).append(obs)

    # Inicializar estados de las estancias
    rooms_map = {r["name"]: Room(r) for r in working_cfg["rooms"]}
    states = {
        name: create_room_state(room_obj, working_cfg, psych)
        for name, room_obj in rooms_map.items()
    }

    # Diagnósticos de asimilación separados de los estados predichos.
    # Cada entrada representa la frontera temporal indicada por su hora.
    assimilation_diagnostics = {}

    # Si hay observación en hora 0, conservar la predicción inicial antes de corregirla.
    if 0 in obs_by_hour:
        for obs in obs_by_hour[0]:
            r_name = obs["room"]
            if r_name in states:
                t_pred0 = float(states[r_name]["temperature"])
                w_pred0 = float(states[r_name]["w"])
                rh_pred0 = psych.relative_humidity(t_pred0, w_pred0, pressure)
                t_m = float(obs["tin"])
                rh_m = float(obs["rh"])
                assimilation_diagnostics[(0, r_name)] = {
                    "assimilation_time_hour": 0,
                    "tin_pred": t_pred0,
                    "tin_meas": t_m,
                    "rh_pred": rh_pred0,
                    "rh_meas": rh_m
                }
                w_m = psych.humidity_ratio(t_m, rh_m, pressure)
                states[r_name]["temperature"] = t_m
                states[r_name]["mass_temperature"] = t_m
                states[r_name]["w"] = w_m
                update_room_thermal_properties(
                    rooms_map[r_name], states[r_name], pressure
                )

    hourly_records = {name: [] for name in states}
    calibration_log = []

    substep_minutes = float(substep_minutes)
    if substep_minutes <= 0.0:
        raise ValueError("El subpaso debe ser positivo.")
    substeps_float = 60.0 / substep_minutes
    if abs(substeps_float - round(substeps_float)) > 1e-9:
        raise ValueError("El subpaso debe dividir exactamente una hora.")
    substeps = int(round(substeps_float))
    dt_s = 3600.0 / substeps

    for h in range(hours):
        obs_this_hour = obs_by_hour.get(h, [])
        step_cfg = _apply_hourly_overrides(working_cfg, h, obs_this_hour)
        step_rooms = {r["name"]: Room(r) for r in step_cfg["rooms"]}

        # Aplica la misma alineación temporal y normalización que la simulación
        # ordinaria. Así se conservan también las claves wind_speed_m_s y
        # wind_direction_deg que consumen los cálculos de ventilación.
        aligned_step_weather = align_weather_midpoint(
            copy.deepcopy(step_cfg["weather"])
        )
        w_row, timestamp = weather_timeline_entry(
            aligned_step_weather,
            step_cfg.get("weather_times", []),
            h
        )
        weather = normalize_weather_row(
            w_row,
            timestamp,
            step_cfg.get("weather_utc_offset_seconds")
        )
        w_out = psych.humidity_ratio(
            weather["temperature"], weather["rh"], pressure
        )

        # Reinicio de contadores horarios
        for st in states.values():
            st["condensate_hour_kg"] = 0.0
            st["glass_condensate_hour_kg"] = 0.0
            st["min_surface_temperature"] = float("inf")
            st["min_surface_dewpoint_margin"] = float("inf")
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
                ventilation = calculate_room_ventilation(
                    r_def, states[name], step_cfg, weather, psych, pressure
                )
                states[name]["_ventilation_data"] = ventilation
                states[name]["_window_airflow"] = ventilation["q_window_m3_h"]
                states[name]["_external_ventilation_m3_h"] = ventilation["external_m3_h"]

            exchange_air_between_rooms(
                step_rooms,
                states,
                step_cfg.get("connections", []),
                pressure,
                dt_s,
                step_cfg
            )

            for name, r_def in step_rooms.items():
                sub_info = simulate_room_substep(
                    r_def, states[name], step_cfg, weather, psych, h, dt_s
                )
                hour_data[name]["ua"] += sub_info["ua"] / substeps
                hour_data[name]["solar_w"] += sub_info["solar_w"] / substeps
                hour_data[name]["people"] = sub_info["people"]
                hour_data[name]["temperature_sum"] += sub_info.get(
                    "t_air_substep_mean", states[name]["temperature"]
                )
                hour_data[name]["mass_temperature_sum"] += sub_info.get(
                    "t_mass_substep_mean", states[name].get("mass_temperature", states[name]["temperature"])
                )
                hour_data[name]["humidity_ratio_sum"] += sub_info.get(
                    "w_substep_mean", states[name]["w"]
                )
                hour_data[name]["samples"] += 1

        # Registrar el estado correspondiente al final de la hora h ANTES
        # de asimilar la observación de h+1. De lo contrario se etiqueta como
        # hora h una medición que pertenece a la hora siguiente.
        for name, r_def in step_rooms.items():
            result_row = room_hour_result(
                r_def,
                states[name],
                step_cfg,
                psych,
                weather,
                h,
                hour_data[name]
            )
            # Los campos *_pred y *_meas describen la frontera al inicio
            # de esta hora; tin/rh/tin_avg/rh_avg describen su evolución.
            diagnostic = assimilation_diagnostics.get((h, name), {})
            result_row.update({
                "assimilation_time_hour": diagnostic.get("assimilation_time_hour"),
                "tin_pred": diagnostic.get("tin_pred"),
                "tin_meas": diagnostic.get("tin_meas"),
                "rh_pred": diagnostic.get("rh_pred"),
                "rh_meas": diagnostic.get("rh_meas")
            })
            hourly_records[name].append(result_row)

        # Asimilación y reajuste al final de la hora si existe medición en h + 1
        next_obs_list = obs_by_hour.get(h + 1, [])
        if next_obs_list:
            for obs in next_obs_list:
                r_name = obs["room"]
                if r_name not in states:
                    continue

                st = states[r_name]
                real_room = rooms_map[r_name]

                t_pred = float(st["temperature"])
                w_pred = float(st["w"])
                rh_pred = psych.relative_humidity(t_pred, w_pred, pressure)

                t_meas = float(obs["tin"])
                rh_meas = float(obs["rh"])
                w_meas = psych.humidity_ratio(
                    t_meas, rh_meas, pressure
                )
                assimilation_diagnostics[(h + 1, r_name)] = {
                    "assimilation_time_hour": h + 1,
                    "tin_pred": t_pred,
                    "tin_meas": t_meas,
                    "rh_pred": rh_pred,
                    "rh_meas": rh_meas
                }

                err_t = t_meas - t_pred
                err_w = w_meas - w_pred

                # Salvaguarda contra eventos extremos no registrados
                if auto_calibrate and abs(err_t) <= 3.0 and abs(err_w) <= 0.004:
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

                    # 2. Ajuste de transmitancia equivalente de los muros.
                    delta_t_ext = t_pred - weather["temperature"]
                    if (
                        abs(delta_t_ext) > 2.0
                        and wall_group_effective_area(real_room) > 0.0
                    ):
                        u_old = wall_u_equivalent(real_room)
                        u_new = clamp(
                            u_old - lr * (err_t / delta_t_ext) * 0.35,
                            0.15,
                            4.5
                        )
                        set_wall_u_equivalent(real_room, u_new)

                    # 3. Ajuste de amortiguamiento higroscópico
                    if abs(err_w) > 0.0004:
                        buf_old = float(
                            real_room.get_param(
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

    # Agregar directamente la trayectoria asimilada. No ejecutar una segunda
    # simulación independiente, que produciría resultados globales distintos
    # de los registros por estancia.
    base_view = build_result_from_room_records(
        working_cfg, hourly_records, states, hours, psych, pressure
    )
    base_view["calibrated_config"] = working_cfg
    base_view["calibration_log"] = calibration_log
    return select_simulation_view(base_view, selected_room)
