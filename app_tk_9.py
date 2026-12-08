# -*- coding: utf-8 -*-
"""
SIMULADOR HIGROTERMICO SIMPLIFICADO DE VIVIENDA
Interfaz Tkinter; gráficos Matplotlib opcionales.
"""
import copy
import csv
import hashlib
import json
import logging
import os
import platform
import queue
import sys
import threading
import tkinter as tk
from datetime import date
from tkinter import ttk, messagebox, filedialog

from engine_9 import (
    AdaptiveCalibrator,
    CONFIG_FILE,
    DOOR_DEFAULTS,
    ROOM_FINISH_PRESETS,
    Room,
    SOLAR_ORIENTATIONS,
    THERMAL_MASS_PRESETS,
    U_VALUE_PRESETS,
    fetch_open_meteo_weather,
    load_config,
    load_observations_csv,
    normalize_config,
    normalize_room,
    weather_row_editable,
    apply_weather_row_edit,
    save_config,
    set_wall_u_equivalent,
    select_simulation_view,
    simulate,
    simulate_with_assimilation,
    validate_config,
)

APP_TITLE = "Simulador higrotérmico simplificado"

# Registro de la aplicación. Los mensajes van a consola y, si se puede,
# al fichero de registro del usuario (ver main()).
LOGGER = logging.getLogger("simulador_2n")

PARAMETER_TIPS = {
    # ------------------------------------------------------------------
    # Condiciones psicrométricas y consignas
    # ------------------------------------------------------------------
    "pressure_pa":
        "Presión absoluta del aire en Pa. Determina las relaciones "
        "psicrométricas entre temperatura, humedad y presión de vapor: a la "
        "misma humedad relativa, una presión menor implica más vapor por kg "
        "de aire. 101325 Pa es la presión al nivel del mar; a 600 m de "
        "altitud ronda 94000 Pa. Solo es necesario cambiarla si la vivienda "
        "está a una altitud apreciable.",

    "initial_temperature":
        "Temperatura seca del aire de cada estancia al comenzar la "
        "simulación. Se usa como estado inicial de todos los nodos: si no se "
        "indica otra cosa, la masa constructiva arranca a esta misma "
        "temperatura.",

    "initial_rh":
        "Humedad relativa inicial del aire. Junto con la temperatura inicial "
        "define la humedad específica de partida (gramos de vapor por kg de "
        "aire seco), que es la magnitud que el modelo conserva.",

    "target_temperature":
        "Temperatura de consigna de la estancia. La calefacción se enciende "
        "cuando el aire está por debajo y se apaga al alcanzarla; no modula. "
        "También es la temperatura de referencia para convertir la consigna "
        "de humedad relativa en humedad específica.",

    "target_rh":
        "Humedad relativa de consigna MEDIDA A LA TEMPERATURA OBJETIVO, no a "
        "la temperatura real. Se convierte una sola vez en humedad específica "
        "(60 % a 20 °C son 8,7 g/kg). Si la estancia está más fría que su "
        "consigna, su humedad relativa real será mayor aunque su humedad "
        "absoluta sea correcta: eso es física, no un fallo del control. La "
        "razón de definirla así es que la humedad absoluta es lo que se "
        "conserva al calentar y lo que determina el confort y el riesgo de "
        "moho; una consigna de HR a la temperatura real pediría "
        "deshumidificación permanente en una estancia fría aunque su aire "
        "estuviera seco.",

    "max_rh_actual":
        "Techo de humedad relativa medido a la temperatura REAL. Actúa como "
        "protección: si la estancia está tan fría que, aun teniendo una "
        "humedad absoluta correcta, su HR real supera este valor, el "
        "deshumidificador se enciende y la ventilación puede ayudar. Evita "
        "que una estancia sin calefacción se quede al 80-100 % sin que el "
        "modelo haga nada. 0 desactiva el techo y deja actuar solo la "
        "consigna en humedad absoluta.",

    # ------------------------------------------------------------------
    # Ocupación y ganancias
    # ------------------------------------------------------------------
    "occupancy_start":
        "Primera hora ocupada, de 0 a 23. La hora final es inclusiva: 8-23 "
        "son 16 horas, de las 8:00 a las 23:59. Si el inicio es mayor que el "
        "fin, el horario cruza la medianoche (22-7).",

    "occupancy_end":
        "Última hora ocupada, de 0 a 23. En esta convención no existe la "
        "hora 24: el día completo es 0-23. Inicio y fin iguales ocupan una "
        "sola hora.",

    "moisture_per_person_g_h":
        "Vapor de agua generado por persona y hora. Una persona sentada "
        "produce 40-60 g/h; con actividad doméstica ligera, 80-120 g/h. Es "
        "la fuente de humedad interior más importante en una vivienda "
        "ocupada.",

    "sensible_gain_per_person_w":
        "Calor sensible aportado por cada persona presente (W). Una persona "
        "sentada aporta unos 70-80 W; de pie o moviéndose, 100-150 W.",

    "internal_gain_w":
        "Aporte térmico medio de aparatos, iluminación y otras fuentes "
        "internas que no se modelizan una a una (W). Es un valor medio "
        "constante mientras la estancia está en uso; no incluye la "
        "calefacción ni el deshumidificador, que se calculan aparte.",

    # ------------------------------------------------------------------
    # Ventilación
    # ------------------------------------------------------------------
    "air_changes_h":
        "Renovaciones de aire por hora de la ventilación base (infiltración "
        "y ventilación permanente). No es la apertura de ventanas. El motor "
        "la modula con el viento y la diferencia de temperatura mediante una "
        "correlación tipo Sherman-Grimsrud, con un factor entre 0,35 y 2,5. "
        "En una vivienda sin ventilación mecánica, 0,3-0,5 1/h es lo "
        "habitual.",

    "ventilation_max_ach":
        "Techo de renovaciones totales por hora, incluida la base. Limita "
        "cuánto puede abrir la ventilación automática y también el caudal de "
        "las ventanas abiertas. Evita que el control de humedad ventile de "
        "forma desproporcionada.",

    "ventilation_control":
        "Activa la ventilación automática por humedad. Solo ventila si el "
        "aire exterior tiene menos humedad específica que la consigna; si "
        "fuera está más húmedo, ventilar empeoraría la situación y el motor "
        "no lo hace. El caudal se limita con ventilation_max_ach.",

    # ------------------------------------------------------------------
    # Equipos
    # ------------------------------------------------------------------
    "dehumidifier_l_day":
        "Capacidad nominal de extracción de agua en litros por día, medida "
        "en condiciones de catálogo (unos 27-30 °C y 80 % HR). La capacidad "
        "real se reduce con la temperatura y la humedad: a 14 °C y 60 % un "
        "equipo de 12 L/día extrae del orden de 0,1 kg/h, y por debajo de "
        "5 °C o con HR inferior al 35 % el modelo lo considera nulo.",

    "dehumidifier_power_kw":
        "Potencia eléctrica nominal del deshumidificador (kW). Se usa para "
        "el consumo y, junto con el factor de aportación térmica, para el "
        "calor que cede al aire.",

    "dehumidifier_heat_factor":
        "Fracción de la potencia eléctrica del deshumidificador que se cede "
        "al aire como calor sensible. Un equipo que trabaja dentro de la "
        "estancia convierte toda su electricidad en calor (1,0), además del "
        "calor latente de la condensación, que se contabiliza aparte. Un "
        "valor menor representa un equipo con el compresor o el depósito "
        "fuera del recinto.",

    "heater_kw":
        "Potencia térmica útil de la calefacción cuando está encendida (kW). "
        "El motor no la modula: en cada subpaso aporta esta potencia o "
        "ninguna, y acumula los minutos de funcionamiento. En la pestaña de "
        "estancias es la potencia de esa estancia; en Configuración general "
        "es el valor de referencia para estancias que no la indican.",

    "heating_type":
        "Tipo de calefacción: butano, eléctrica o bomba de calor. Decide el "
        "consumo de combustible, el vapor aportado y las pérdidas. El butano "
        "sin evacuación exterior añade vapor y CO2 al aire de la estancia; "
        "con chimenea, no.",

    "heat_pump_cop":
        "Coeficiente de rendimiento de la bomba de calor: calor entregado por "
        "cada kWh eléctrico consumido. 3,0 significa que por cada kWh de "
        "electricidad se aportan 3 kWh de calor. El consumo se calcula como "
        "potencia útil dividida por el COP.",

    "combustion_moisture_g_kwh":
        "Gramos de vapor de agua que añade al aire cada kWh de combustible "
        "quemado sin evacuar. Depende del combustible: el butano ronda 120 "
        "g/kWh y el gas natural 160 g/kWh. Solo se aplica al butano sin "
        "chimenea; con evacuación exterior el vapor sale fuera.",

    # ------------------------------------------------------------------
    # Envolvente
    # ------------------------------------------------------------------
    "exterior_absorptance":
        "Absortancia solar de la cara exterior de muros y cubierta. Decide "
        "cuánto sube la temperatura sol-aire con la radiación: 0,3 en "
        "superficies claras, 0,55 en tonos medios, 0,85-0,9 en pizarra o "
        "pintura oscura. No afecta a las ventanas.",

    "ground_temperature":
        "Temperatura del terreno a la que transfiere una solera. El terreno "
        "no sigue la temperatura del aire: a poca profundidad se aproxima a "
        "la media anual del lugar, amortiguada y desfasada. En clima "
        "templado, 12-15 °C. Solo se usa cuando la estancia tiene marcada la "
        "casilla de suelo en contacto con el terreno.",

    "adjacent_air_enabled":
        "Decide qué hay al otro lado de un forjado horizontal que no da al "
        "exterior: el suelo de una estancia sin contacto con el terreno y el "
        "techo de una estancia sin cubierta propia (roof_area = 0). "
        "Desactivado, ese espacio se asimila al aire exterior, que es la "
        "hipótesis conservadora en invierno. Activado, se trata como un aire "
        "a temperatura fija, útil para un edificio de varias plantas (el piso "
        "anexo suele estar más caliente que la calle) o para una buhardilla.",

    "adjacent_air_temperature":
        "Temperatura del aire anexo cuando adjacent_air_enabled está "
        "activado (°C). Es una condición de contorno isoterma: no varía con "
        "el clima ni se realimenta con la estancia. Para el piso inferior de "
        "un edificio, un valor entre 15 y 19 °C es razonable; para una "
        "buhardilla, entre 10 y 15 °C.",

    "hygroscopic_buffer_factor":
        "Amortiguamiento higroscópico: multiplica la masa de aire seco para "
        "definir la capacidad efectiva de vapor de la estancia. Los "
        "materiales porosos (yeso, madera, textiles, papel) adsorben y ceden "
        "vapor, de modo que una misma ganancia de humedad produce menos salto "
        "de humedad específica que en aire desnudo. Con 1,0 el recinto se "
        "comporta como aire puro; 1,2-1,5 en superficies alicatadas o "
        "impermeables; 2,0-2,5 en yeso pintado con mobiliario; 3,0-3,5 con "
        "abundante madera, textiles o revoco de arcilla. El factor no cambia "
        "la humedad generada: cambia cuánto se nota en el aire y cuánto "
        "tarda en desaparecer.",

    "internal_coupling_w_m2k":
        "Acoplamiento aire-masa: coeficiente convectivo-radiativo entre el "
        "aire y la masa constructiva (W/m²K), aplicado sobre un área interna "
        "efectiva de 3,5 veces la superficie en planta (suelo, techo y "
        "tabiques). Valores típicos 7-9 W/m²K: suma de convección natural "
        "(2-4) y radiación de onda larga (5-6). Cuanto mayor es, más rápido "
        "sigue la masa a la temperatura del aire y más se amortigua el pico; "
        "cuanto menor, más lenta es la respuesta y más se separa la "
        "temperatura de la masa de la del aire.",

    "solar_mass_fraction":
        "Fracción de la ganancia solar que entra por las ventanas y se "
        "absorbe directamente en la masa (suelo y muros) en lugar de calentar "
        "el aire. El sol que entra por un hueco incide primero en superficies "
        "pesadas; parte se acumula y se libera después. Valores típicos "
        "0,5-0,7. Un valor alto suaviza el pico de temperatura del aire y "
        "retrasa la liberación; uno bajo hace que el sol eleve el aire de "
        "inmediato. La suma con la fracción que va al aire siempre es 1.",

    "surface_latent_mass_fraction":
        "Fracción del calor latente liberado por la condensación superficial "
        "que se asigna al nodo de masa; el resto se asigna al aire. La "
        "condensación calienta la superficie donde ocurre, que suele ser un "
        "vidrio o un rincón frío en contacto con la masa. 0,65 es un reparto "
        "razonable entre ambos.",

    # ------------------------------------------------------------------
    # Sol
    # ------------------------------------------------------------------
    "solar_enabled":
        "Activa o desactiva por completo las ganancias solares. Al "
        "desactivarlas se mantiene el resto del modelo, lo que permite "
        "comparar un escenario con y sin sol.",

    "solar_factor":
        "Factor solar g del acristalamiento: fracción de la radiación "
        "incidente que atraviesa el hueco. Vidrio simple 0,85; doble "
        "convencional 0,75; doble bajo emisivo 0,5-0,6; triple 0,4. No "
        "incluye persianas ni cortinas, que van en el factor de sombra.",

    "solar_glazing_area_factor":
        "Fracción de la superficie del hueco que es vidrio. 0,90 supone un "
        "10 % ocupado por marco. Se aplica al área de ventanas para obtener "
        "la superficie acristalada efectiva.",

    "solar_shading_factor":
        "Reducción de la ganancia solar por persianas, cortinas, aleros, "
        "vegetación u obstáculos. 1 no reduce nada; 0,5 deja pasar la mitad. "
        "Es un factor global de la estancia, no por orientación.",

    "solar_ground_reflectance":
        "Reflectancia solar del terreno (albedo). 0,20 para hierba, asfalto "
        "o suelo urbano; 0,6-0,8 con nieve. Afecta a la radiación difusa que "
        "llega a las fachadas.",

    "latitude_deg":
        "Latitud geográfica decimal, positiva al norte del ecuador. Se usa "
        "para calcular la posición del sol y la irradiancia sobre cada "
        "fachada.",

    "longitude_deg":
        "Longitud geográfica decimal, positiva al este de Greenwich y "
        "negativa al oeste. En España es negativa (Vigo, -8,7).",

    "altitude_m":
        "Altitud de la vivienda sobre el nivel del mar, en metros. Puede "
        "dejarse vacía para usar la elevación del modelo meteorológico. "
        "Influye en la presión atmosférica y en la irradiancia.",

    "solar_date":
        "Fecha de referencia (AAAA-MM-DD) para perfiles meteorológicos "
        "antiguos que solo traen horas y no una marca temporal completa. Con "
        "perfiles descargados no es necesario.",

    "solar_hour_reference":
        "Indica a qué instante del intervalo horario corresponde la marca del "
        "perfil exterior: interval_end (final de la hora, habitual en las "
        "series horarias), interval_start (inicio) o instant (instante "
        "central). Solo desplaza 30 minutos la posición del sol, pero evita "
        "que la radiación vaya desfasada media hora.",

    # ------------------------------------------------------------------
    # Geometría y cerramientos de la estancia
    # ------------------------------------------------------------------
    "height":
        "Altura libre de la estancia (m). Con la superficie en planta define "
        "el volumen de aire y, por tanto, su capacidad térmica y de vapor. "
        "No se modela estratificación vertical: el aire es un nodo único.",

    "floor_area":
        "Superficie en planta de la estancia (m²). Es la referencia de casi "
        "todo: volumen, masa térmica, área interna de acoplamiento y, si no "
        "se indican otras, superficie de suelo y de techo.",

    "wall_u":
        "Transmitancia térmica equivalente de los muros exteriores "
        "(W/m²K). Si la estancia tiene paños por orientación, cada paño puede "
        "tener su propia U; este valor es el de referencia y el que se usa "
        "cuando no hay paños definidos. Incluye puentes térmicos si se "
        "quieren contabilizar.",

    "wall_orientation":
        "Orientación media del muro para el cálculo solar cuando no hay paños "
        "definidos: N, NE, E, SE, S, SO, O, NO o AVERAGE. Con paños "
        "individuales, cada uno lleva su orientación.",

    "roof_area":
        "Superficie de cubierta en contacto con el exterior (m²). Si vale 0 "
        "se interpreta que la estancia no tiene cubierta propia: su techo es "
        "un forjado hacia un desván o hacia el piso de arriba, y la "
        "superficie pasa a ser la superficie en planta. En ese caso la "
        "temperatura del otro lado es la del aire anexo si está activado.",

    "roof_u":
        "Transmitancia de la cubierta o del forjado superior (W/m²K). Con "
        "roof_area = 0 sigue siendo necesario si existe techo: indica que hay "
        "un forjado y con qué U transfiere.",

    "roof_tilt_deg":
        "Inclinación de la cubierta respecto a la horizontal, en grados. 0 es "
        "una cubierta plana; 30-45, una inclinada habitual. Solo afecta al "
        "cálculo de la irradiancia solar sobre la cubierta.",

    "roof_azimuth_deg":
        "Azimut de la cubierta en grados desde el norte (0 = norte, 90 = "
        "este, 180 = sur, 270 = oeste). Solo influye cuando la inclinación es "
        "distinta de cero.",

    "floor_exposed_area":
        "Superficie del forjado que separa del espacio anexo o del exterior "
        "(m²), cuando la estancia no está en contacto con el terreno. Si vale "
        "0 se usa la superficie en planta completa. El destino de esa "
        "transferencia lo decide la casilla de suelo en contacto con el "
        "terreno y, si está desmarcada, la configuración de aire anexo.",

    "floor_u":
        "Transmitancia del forjado que separa del espacio anexo o del "
        "exterior (W/m²K). Es también la U de referencia de la solera cuando "
        "no se indica una específica.",

    "floor_ground_u":
        "Transmitancia de la solera en contacto con el terreno (W/m²K). "
        "Puede ser distinta de la del forjado expuesto porque el terreno no "
        "es aire y el flujo es multidimensional. Si se deja vacía se usa "
        "floor_u.",

    "floor_against_ground":
        "Decide el destino de las pérdidas por el suelo. Marcada: la estancia "
        "tiene solera y transfiere con el terreno a la temperatura del "
        "terreno configurada. Desmarcada: no hay contacto con el terreno y el "
        "forjado transfiere con el aire que haya al otro lado, que por "
        "defecto es el aire exterior y, si se activa el aire anexo en "
        "Configuración general, es ese aire a temperatura fija (piso inferior "
        "de un edificio de varias plantas, sótano, buhardilla).",

    "window_u":
        "Transmitancia de las ventanas (W/m²K). 5,7 vidrio simple; 2,7 doble "
        "convencional; 1,6 doble bajo emisivo; 0,9 triple. La ganancia solar "
        "se contabiliza aparte con el factor solar y el área acristalada.",

    "window_area":
        "Superficie total de huecos acristalados (m²). Si existen grupos de "
        "ventanas por orientación, la suma de sus áreas prevalece sobre este "
        "valor.",

    "window_open_ratio":
        "Fracción de la ventana que se abre (0-1). Reduce tanto la superficie "
        "de paso como la altura libre efectiva del hueco.",

    "window_open_height":
        "Altura libre del hueco abierto (m). Junto con la fracción de "
        "apertura define la altura efectiva que usa el modelo de tiro "
        "térmico. Una ventana de 1,2 m abierta al 50 % se trata como un hueco "
        "de 0,6 m de alto.",

    "window_discharge_coefficient":
        "Coeficiente de descarga del hueco (0-1). 0,6 es un valor habitual "
        "para una ventana practicable; 0,62 para una puerta. Cuanto mayor, "
        "más caudal para la misma apertura.",

    "window_ventilation_mode":
        "Modo de ventilación natural. single_sided: un solo hueco, con la "
        "fórmula de Phaff y De Gids que combina viento y tiro térmico. cross: "
        "huecos en fachadas opuestas, con un caudal proporcional al viento y "
        "a la superficie.",

    "windows_open":
        "Indica que las ventanas están abiertas durante toda la simulación. "
        "Para abrirlas solo en ciertas horas, usa el perfil horario de la "
        "estancia (columna Ventilación).",

    "window_airflow_m3_h":
        "Caudal fijo de ventilación por ventana (m³/h). Si se indica, "
        "prevalece sobre el cálculo a partir de la apertura. Vacío: el caudal "
        "se calcula con el modelo de hueco.",

    "people":
        "Número de personas habituales en la estancia. Aportan calor "
        "sensible y vapor según los valores por persona de la configuración "
        "general, y solo en las horas de ocupación.",

    "heater_enabled":
        "Indica que la estancia dispone de calefacción. Sin esta casilla, la "
        "calefacción no actúa aunque haya consigna y potencia definidas. En "
        "el perfil horario se puede limitar además a ciertas horas.",

    "butane_flued":
        "Butano con evacuación exterior (chimenea). Si está marcada, los "
        "productos de combustión salen fuera: no añaden vapor ni CO2 al aire "
        "de la estancia y las pérdidas por renovación asociadas son menores. "
        "Sin evacuar, todo el vapor de la combustión queda dentro.",

    "dehumidifier_enabled":
        "Indica que la estancia dispone de deshumidificador. Sin esta casilla "
        "no actúa, aunque haya consigna de humedad. El perfil horario permite "
        "limitarlo a ciertas horas.",

    "wall_area":
        "Superficie total de muro exterior (m²). Se usa cuando no hay paños "
        "por orientación; con paños, la suma de sus áreas es la que manda.",

    # ------------------------------------------------------------------
    # Conexiones entre estancias
    # ------------------------------------------------------------------
    "connection_type":
        "Tipo de conexión. open: puerta abierta, con flotabilidad y mezcla "
        "turbulenta. ajar: entornada, con apertura efectiva pequeña. "
        "closed_gap: cerrada con rendija (1,5 % de apertura), deja pasar algo "
        "de aire. closed: cerrada del todo, sin caudal de aire pero con "
        "conducción de calor a través de la hoja. custom: caudal fijo en m³/h, "
        "sin flotabilidad.",

    "connection_width":
        "Ancho de la puerta (m). Con el alto define la superficie de paso y, "
        "en una puerta cerrada, la superficie por la que conduce la hoja. "
        "0,82 m es una puerta interior habitual.",

    "connection_height":
        "Alto de la puerta (m). Una puerta estándar mide 2,03 m de hoja. "
        "Influye en el caudal por flotabilidad (a más alto, más tiro) y en la "
        "conducción de una puerta cerrada.",

    "connection_discharge":
        "Coeficiente de descarga de la puerta (0-1). 0,62 es habitual. "
        "Reduce el caudal teórico por pérdidas en el hueco y en los bordes.",

    "connection_door_u":
        "Transmitancia de la hoja de puerta cerrada (W/m²K). Una puerta "
        "maciza de 4 cm ronda 2,0; una ligera o hueca, 2,5-3,0. Solo actúa "
        "con tipo closed y si no se ha indicado una transmitancia de tabique "
        "partition_ua_w_k, que tiene prioridad.",

    "connection_transfer":
        "Fracción del caudal de ventilación de cualquiera de las dos "
        "estancias que arrastra aire a través de la conexión (0-1). Con 0,5, "
        "la mitad del caudal de ventana de una estancia se considera "
        "transferido a la otra. No es un flujo neto: es mezcla inducida.",

    "connection_opening":
        "Apertura efectiva de la puerta (0-1): fracción del hueco que queda "
        "libre. open usa 1,0; ajar, 0,12; closed_gap, 0,015; closed, 0. El "
        "caudal por flotabilidad es proporcional a esta fracción, no al "
        "estado abierto/cerrado.",

    "connection_flow":
        "Caudal fijo de la conexión (m³/h) para el tipo custom. Sustituye al "
        "cálculo por flotabilidad; úsalo cuando conozcas el caudal por otra "
        "vía (medición, fabricante de una rejilla, etc.).",

    # ------------------------------------------------------------------
    # Perfil horario de la estancia
    # ------------------------------------------------------------------
    "hourly_profile":
        "Perfil de 24 franjas horarias de la estancia. Cada franja puede "
        "fijar su propia consigna de temperatura, de humedad y la "
        "disponibilidad de calefacción, deshumidificador y ventilación. Una "
        "franja vacía hereda el valor de la estancia y, si tampoco existe, el "
        "global. El equipo tiene que estar instalado además de disponible.",

    "hourly_hour":
        "Hora de la franja, de 00 a 23. La franja representa la hora "
        "completa: la 00 va de las 00:00 a las 00:59.",

    "hourly_target_temperature":
        "Consigna de temperatura de esa hora (°C). Vacío: se usa la consigna "
        "de la estancia.",

    "hourly_target_rh":
        "Consigna de humedad relativa de esa hora (%). Vacío: se usa la de la "
        "estancia. Igual que la consigna general, se interpreta como humedad "
        "absoluta a la temperatura objetivo.",

    "hourly_available":
        "Disponibilidad del equipo en esa franja. Desmarcado, el equipo no "
        "puede actuar aunque esté instalado y la consigna no se cumpla. "
        "Marcado, puede actuar si hace falta; no obliga a que esté encendido.",

}

# ---------------------------------------------------------------------------
# INTERFAZ GRAFICA
# ---------------------------------------------------------------------------

class ToolTip:
    """Globo descriptivo posicionado exactamente bajo el cursor del ratón."""

    def __init__(self, widget, text, delay_ms=550):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self.after_id = None
        self.popup = None
        self._last_x = 0
        self._last_y = 0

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
            wraplength=420, padding=8, relief="solid"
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


class TableCellEditor:
    """
    Edición directa de celdas en un ttk.Treeview.

    Doble clic abre un campo sobre la celda; Return o perder el foco
    confirman el valor y Escape lo cancela. Las columnas incluidas en
    combos se editan con una lista desplegable en lugar de texto libre.
    """

    def __init__(self, tree, on_commit, combos=None, editable=None):
        self.tree = tree
        self.on_commit = on_commit
        self.combos = combos if combos is not None else {}
        self.editable = editable
        self._editor = None
        self._target = None
        tree.bind("<Double-1>", self._on_double_click, add="+")

    # -- eventos -----------------------------------------------------------

    def _on_double_click(self, event):
        if self.tree.identify("region", event.x, event.y) not in ("cell", "tree"):
            return
        row = self.tree.identify_row(event.y)
        column_id = self.tree.identify_column(event.x)

        if not row or not column_id:
            return

        try:
            index = int(column_id.replace("#", "")) - 1
        except ValueError:
            return

        columns = tuple(self.tree["columns"])

        if not 0 <= index < len(columns):
            return

        self.edit(row, columns[index])

    # -- edición -----------------------------------------------------------

    def _choices(self, column):
        combos = self.combos

        if callable(combos):
            return combos(column)

        return combos.get(column)

    def edit(self, row, column):
        self.cancel()

        if self.editable is not None and column not in self.editable:
            return

        bbox = self.tree.bbox(row, column)

        if not bbox:
            return

        x, y, width, height = bbox
        columns = tuple(self.tree["columns"])
        values = self.tree.item(row, "values")

        try:
            current = str(values[columns.index(column)])
        except (ValueError, IndexError):
            current = ""

        choices = self._choices(column)
        parent = self.tree

        if choices:
            editor = ttk.Combobox(parent, values=tuple(choices), state="readonly")
            editor.set(current)
        else:
            editor = ttk.Entry(parent)
            editor.insert(0, current)

        editor.place(x=x, y=y, width=width, height=height)
        editor.focus_set()

        if isinstance(editor, ttk.Entry):
            editor.select_range(0, "end")
            editor.icursor("end")

        self._editor = editor
        self._target = (row, column)

        editor.bind("<Return>", lambda event: self.commit())
        editor.bind("<KP_Enter>", lambda event: self.commit())
        editor.bind("<Escape>", lambda event: self.cancel())
        editor.bind("<FocusOut>", lambda event: self.commit())

        if choices:
            editor.bind("<<ComboboxSelected>>", lambda event: self.commit())

    def commit(self):
        editor = self._editor
        target = self._target

        if editor is None or target is None:
            return

        text = editor.get()

        # El estado se anula antes de destruir: al destruir el widget se
        # dispara FocusOut, que volvería a entrar en commit().
        self._editor = None
        self._target = None

        try:
            editor.destroy()
        except tk.TclError:
            pass

        row, column = target
        self.on_commit(row, column, text)

    def cancel(self):
        editor = self._editor
        self._editor = None
        self._target = None

        if editor is not None:
            try:
                editor.destroy()
            except tk.TclError:
                pass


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
        self.root.geometry("1100x780")
        self.root.minsize(600, 520)

        self.cfg = load_config()
        self.last_simulation = None
        self.full_simulation = None
        self._simulation_valid = False
        self._simulation_cache_signature = None
        self._suspend_invalidation = False
        self._connection_base = {}
        self._simulation_thread = None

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
        self.tab_model = ttk.Frame(self.nb)

        self.nb.add(self.tab_sim, text="Simulación")
        self.nb.add(self.tab_general, text="Configuración general")
        self.nb.add(self.tab_rooms, text="Estancias")
        self.nb.add(self.tab_connections, text="Conexiones")
        self.nb.add(self.tab_weather, text="Perfil exterior")
        self.nb.add(self.tab_model, text="Datos del modelo")

        self._build_sim_tab()
        self._build_general_tab()
        self._build_rooms_tab()
        self._build_connections_tab()
        self._build_weather_tab()
        self._build_model_tab()

    def _ajustar_ventana_windows(self):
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

        # Ventana amplia pero siempre dentro del área de trabajo. El límite
        # inferior evita que los paneles con muchas columnas se solapen.
        ancho = max(760, min(1100, ancho_disponible - 40))
        alto = max(520, min(900, alto_disponible - 60))

        ancho = min(ancho, ancho_disponible - 40)
        alto = min(alto, alto_disponible - 60)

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

    def _sim_hours(self):
        """Número de horas a simular, según el control de la pestaña Simulación."""
        try:
            value = int(float(str(self.hours_var.get()).replace(",", ".")))
        except (AttributeError, TypeError, ValueError):
            value = 24
        return max(1, min(168, value))

    def _sim_substep(self):
        """Subpaso de integración en minutos (debe dividir exactamente 1 h)."""
        try:
            value = float(str(self.substep_var.get()).replace(",", "."))
        except (AttributeError, TypeError, ValueError):
            value = 5.0
        if value <= 0 or abs((3600.0 / (value * 60.0)) - round(3600.0 / (value * 60.0))) > 1e-9:
            raise ValueError(
                "El subpaso debe ser un divisor exacto de una hora "
                "(1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30 o 60 minutos)."
            )
        return value

    def _btn_text(self):
        return "Simular %d h" % self._sim_hours()

    def _normalise_config(self):
        """
        Normaliza la configuración y establece los indicadores
        de disponibilidad de equipos en cada estancia.

        Las configuraciones anteriores que no contienen estos
        indicadores se interpretan como estancias sin equipos.
        """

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

    def _sync_general_vars(self):
        """
        Copia la configuración a los controles de la pestaña general.

        Sin esto, tras cargar un JSON o calibrar, la pantalla seguiría
        mostrando los valores anteriores y cualquier edición los
        reescribiría en la configuración.
        """

        for key, var in self.general_vars.items():
            value = self.cfg.get(key, "")
            if key in ("occupancy_start", "occupancy_end") and value is not None:
                var.set(str(int(value)))
            else:
                var.set("" if value is None else str(value))

        for key, var in self.general_bool_vars.items():
            var.set(bool(self.cfg.get(key, False)))

        self.general_thermal_profile_var.set(
            self.cfg.get("thermal_mass_profile", "Personalizado")
        )

        if hasattr(self, "_sync_adjacent_state"):
            self._sync_adjacent_state()

        if hasattr(self, "hours_var") and self.cfg.get("simulation_hours"):
            self.hours_var.set(str(int(self.cfg["simulation_hours"])))

        if hasattr(self, "substep_var") and self.cfg.get("substep_minutes"):
            self.substep_var.set(str(self.cfg["substep_minutes"]))

    def _adopt_config(self, config, reset_results=True):
        """
        Adopta una configuración completa y sincroniza la interfaz.

        Se usa al cargar un fichero, tras descargar el perfil exterior y tras
        calibrar con datos reales. normalize_config aplica las migraciones
        necesarias antes de tocar los controles.
        """

        self.cfg = normalize_config(config)

        if not self.cfg.get("rooms"):
            raise ValueError("La configuración no contiene estancias.")

        self._current_room_index = max(
            0,
            min(
                getattr(self, "_current_room_index", 0),
                len(self.cfg["rooms"]) - 1
            )
        )

        self._sync_general_vars()

        if reset_results:
            self.last_simulation = None
            self.full_simulation = None
            self._simulation_valid = False
            self._simulation_cache_signature = None

        self._refresh_all()
        self._load_room_form()

        return self.cfg

    def _refresh_all(self):
        self._normalise_config()
        self._refresh_rooms()
        self._refresh_connections()
        self._refresh_weather()
        self._refresh_model_data()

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

        # Contenedor de grupos en rejilla: dos columnas cuando hay ancho
        # suficiente y una sola en ventanas estrechas o Android.
        self.general_groups_container = ttk.Frame(inner)
        self.general_groups_container.pack(fill="both", expand=True)
        self.general_groups = []

        self.general_vars = {}
        self.general_bool_vars = {}
        # Widget de cada clave, para poder activar o desactivar campos que
        # dependen de otro (por ejemplo, la temperatura del aire anexo).
        self.general_controls = {}

        self.general_thermal_profile_var = tk.StringVar()

        # --------------------------------------------------------------
        # CONSTRUCTOR DE GRUPOS
        # --------------------------------------------------------------

        def add_group(title, fields):

            group = ttk.LabelFrame(
                self.general_groups_container,
                text=title
            )

            self.general_groups.append(group)
            self._layout_general_groups()

            group.grid_columnconfigure(
                0,
                weight=1
            )

            group.grid_columnconfigure(
                1,
                minsize=150
            )

            for row, field in enumerate(fields):

                key, label_text, kind = field[0], field[1], field[2]
                choices = field[3] if len(field) > 3 else None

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

                    self.general_controls[key] = control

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

                        values = choices or (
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
                    self.general_controls[key] = control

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
                ("target_rh", "Consigna de humedad relativa (%)", "float"),
                ("max_rh_actual", "Techo de HR a la temperatura real (%; 0 = sin techo)", "float")
            ]
        )

        # --------------------------------------------------------------
        # OCUPACIÓN Y GANANCIAS
        # --------------------------------------------------------------

        add_group(
            "Ocupación y ganancias internas",
            [
                ("occupancy_start",
                 "Hora de inicio de ocupación (0-23; fin inclusivo)", "float"),
                ("occupancy_end",
                 "Hora final de ocupación (0-23; 23 = hasta las 23:59)", "float"),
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
        # AIRE ANEXO EN FORJADOS HORIZONTALES
        # --------------------------------------------------------------

        add_group(
            "Forjados sin contacto con el exterior",
            [
                ("adjacent_air_enabled",
                 "Usar un aire anexo a temperatura fija (no el exterior)",
                 "bool"),
                ("adjacent_air_temperature",
                 "Temperatura del aire anexo (°C)", "float")
            ]
        )

        adjacent_var = self.general_bool_vars["adjacent_air_enabled"]
        adjacent_entry = self.general_controls["adjacent_air_temperature"]

        def sync_adjacent_state(*_args):
            state = "normal" if adjacent_var.get() else "disabled"
            try:
                adjacent_entry.configure(state=state)
            except tk.TclError:
                pass

        adjacent_var.trace_add("write", sync_adjacent_state)
        self._sync_adjacent_state = sync_adjacent_state

        # Aplica el estado inicial: si el aire anexo está desactivado, el
        # campo de temperatura aparece bloqueado para dejar claro que el
        # modelo usa el aire exterior.
        sync_adjacent_state()

        # --------------------------------------------------------------
        # EQUIPOS: VALORES DE REFERENCIA
        # --------------------------------------------------------------

        add_group(
            "Equipos: valores de referencia",
            [
                ("heater_kw", "Potencia de calefacción (kW)", "float"),
                ("heating_type", "Tipo de calefacción", "choice",
                 ("butane", "electric", "heat_pump")),
                ("heat_pump_cop", "COP de la bomba de calor (-)", "float"),
                ("combustion_moisture_g_kwh",
                 "Vapor de la combustión (g/kWh)", "float"),
                ("dehumidifier_l_day",
                 "Capacidad nominal del deshumidificador (L/día)", "float"),
                ("dehumidifier_power_kw",
                 "Potencia eléctrica del deshumidificador (kW)", "float"),
                ("dehumidifier_heat_factor",
                 "Fracción de esa potencia que se cede como calor (0-1)",
                 "float")
            ]
        )

        # --------------------------------------------------------------
        # ENVOLVENTE
        # --------------------------------------------------------------

        add_group(
            "Envolvente",
            [
                ("exterior_absorptance",
                 "Absortancia solar exterior de muros y cubierta (0-1)",
                 "float"),
                ("ground_temperature",
                 "Temperatura del terreno bajo la solera (°C)", "float")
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
                ("solar_ground_reflectance", "Reflectancia del terreno", "float"),
                ("solar_hour_reference",
                 "Instante del intervalo al que se refiere la hora del perfil",
                 "choice",
                 ("interval_end", "interval_start", "instant"))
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

        add_group(
            "Reparto del calor latente de condensación",
            [
                ("surface_latent_mass_fraction", "Fracción del calor de condensación dirigida a la masa (0-1)", "float")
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

        self._layout_general_groups()
        self.general_groups_container.bind(
            "<Configure>", self._on_general_groups_configure
        )

    def _general_group_columns(self):
        """Columnas de la pestaña general según el ancho disponible."""

        try:
            width = self.general_groups_container.winfo_width()
        except tk.TclError:
            width = 0

        if width <= 1:
            width = int(self.root.winfo_width())

        return 2 if width >= 700 else 1

    def _layout_general_groups(self, columns=None):
        """
        Coloca los grupos de configuración general en una o dos columnas.

        La rejilla se recalcula al cambiar el ancho: en pantallas anchas los
        grupos cortos comparten fila y en pantallas estrechas se apilan.
        """

        if not getattr(self, "general_groups", None):
            return

        if columns is None:
            columns = self._general_group_columns()

        container = self.general_groups_container

        for frame in self.general_groups:
            frame.grid_forget()

        for column in range(2):
            container.grid_columnconfigure(column, weight=0)

        for column in range(columns):
            container.grid_columnconfigure(
                column, weight=1, uniform="general"
            )

        for index, frame in enumerate(self.general_groups):
            frame.grid(
                row=index // columns,
                column=index % columns,
                sticky="nsew",
                padx=4,
                pady=4
            )

        self._general_layout_columns = columns

    def _on_general_groups_configure(self, event=None):
        """Recoloca los grupos cuando cambia el ancho de la ventana."""

        columns = self._general_group_columns()

        if columns != getattr(self, "_general_layout_columns", None):
            self._layout_general_groups(columns)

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

        # Duración y resolución temporal de la simulación.
        time_box = ttk.LabelFrame(frame, text="Duración y paso de integración")
        time_box.pack(fill="x", padx=8, pady=(0, 4))

        ttk.Label(time_box, text="Horas a simular:").pack(side="left", padx=(8, 4), pady=6)

        self.hours_var = tk.StringVar(value="24")
        hours_control = ttk.Spinbox(
            time_box,
            from_=1,
            to=168,
            increment=1,
            width=5,
            textvariable=self.hours_var,
            command=self._on_time_settings_changed,
        )
        hours_control.pack(side="left", padx=4, pady=6)
        hours_control.bind("<FocusOut>", self._on_time_settings_changed)

        ttk.Label(time_box, text="Subpaso (min):").pack(side="left", padx=(12, 4), pady=6)

        self.substep_var = tk.StringVar(value="5")
        substep_control = ttk.Combobox(
            time_box,
            textvariable=self.substep_var,
            values=("1", "2", "3", "4", "5", "6", "10", "12", "15", "20", "30", "60"),
            width=4,
            state="readonly",
        )
        substep_control.pack(side="left", padx=4, pady=6)
        substep_control.bind("<<ComboboxSelected>>", self._on_time_settings_changed)

        ttk.Label(
            time_box,
            text="El perfil exterior se repite cíclicamente si dura menos que la simulación."
        ).pack(side="left", padx=12, pady=6)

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
    def _on_time_settings_changed(self, event=None):
        """Actualiza el botón y marca los resultados como obsoletos."""

        try:
            self._sim_hours()
            self._sim_substep()
        except ValueError as exc:
            messagebox.showwarning("Duración de la simulación", str(exc))
            return

        if hasattr(self, "btn_simulate"):
            if self._simulation_valid:
                self.btn_simulate.configure(text=self._btn_text())
            else:
                self.btn_simulate.configure(text=self._btn_text() + " (pendiente)*")

        self._invalidate_simulation()

    def _detect_mobile(self):
        """
        Indica si la aplicación se ejecuta en un entorno de pantalla estrecha.

        Android se reconoce por sus variables de entorno y por la plataforma;
        el ancho real se comprueba además al colocar los grupos, de modo que
        una ventana estrecha en Windows también usa una sola columna.
        """

        if "ANDROID_ROOT" in os.environ or "ANDROID_STORAGE" in os.environ:
            return True

        try:
            return "android" in platform.platform().lower()
        except Exception:
            return False

    def _build_rooms_tab(self):
        frame = self.tab_rooms
        self._is_mobile = self._detect_mobile()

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

        ttk.Label(
            nav,
            text="Los campos se guardan con el botón inferior."
        ).pack(side="right", padx=8)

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
        # GRUPOS DE PARÁMETROS
        #
        # Cada grupo reúne parámetros afines en un LabelFrame. La colocación
        # es responsiva: una columna en Android y pantallas estrechas, dos
        # columnas cuando hay ancho suficiente.
        # ------------------------------------------------------------------

        self._room_groups_container = ttk.Frame(inner)
        self._room_groups_container.pack(fill="both", expand=True, padx=2, pady=2)

        self._room_groups = []
        self._room_form_fields = []
        self.room_form_vars = {}
        self.room_u_vars = {}
        self.room_u_profile_vars = {}

        entry_width = 14 if self._is_mobile else 16

        # ------------------------- Identificación y geometría -------------
        group = self._add_room_group("Identificación y geometría", wide=False)

        self._add_room_field(
            group, "Nombre", "name", str, width=entry_width
        )
        self._add_room_field(
            group, "Altura libre (m)", "height", float, width=entry_width
        )
        self._add_room_field(
            group, "Superficie de suelo (m²)", "floor_area", float,
            width=entry_width
        )

        # ------------------------- Cerramientos opacos --------------------
        group = self._add_room_group("Cerramientos opacos", wide=False)

        # La U de los muros y su orientación ya no viven aquí: cada paño de
        # fachada las aporta en la tabla "Fachadas: muros y ventanas".
        self._add_room_field(
            group, "Cubierta exterior (m²)", "roof_area", float,
            width=entry_width
        )
        self._add_u_row(
            group, "roof_u", "U de cubierta (W/m²K)", entry_width
        )
        self._add_room_field(
            group, "Inclinación de cubierta (°)", "roof_tilt_deg", float,
            width=entry_width
        )
        self._add_room_field(
            group, "Azimut de cubierta (°)", "roof_azimuth_deg", float,
            width=entry_width
        )
        self._add_room_field(
            group, "Suelo expuesto al exterior (m²)", "floor_exposed_area",
            float, width=entry_width
        )
        self._add_u_row(
            group, "floor_u", "U de suelo expuesto (W/m²K)", entry_width
        )
        self._add_u_row(
            group, "floor_ground_u", "U de solera en terreno (W/m²K)",
            entry_width,
            tooltip="Vacío: se usa la U del suelo expuesto al exterior."
        )

        self.room_floor_ground_var = tk.BooleanVar(value=True)
        self._add_room_check(
            group,
            "Suelo en contacto con el terreno",
            self.room_floor_ground_var,
            tooltip=PARAMETER_TIPS["floor_against_ground"]
        )

        # ------------------------- Ventanas y renovaciones ----------------
        group = self._add_room_group("Ventanas y renovaciones de aire", wide=False)

        # La U de cada hueco se define en la tabla de fachadas.
        self._add_room_field(
            group, "Fracción de apertura (0-1)", "window_open_ratio", float,
            width=entry_width
        )
        self._add_room_field(
            group, "Altura de apertura (m)", "window_open_height", float,
            width=entry_width
        )
        self._add_room_field(
            group, "Coeficiente de descarga", "window_discharge_coefficient",
            float, width=entry_width
        )

        self.room_vent_mode_var = tk.StringVar(value="single_sided")
        self._add_room_combo(
            group,
            "Modo de ventilación",
            self.room_vent_mode_var,
            ("single_sided", "cross"),
            tooltip=PARAMETER_TIPS["window_ventilation_mode"]
        )
        self.room_vent_mode_var.trace_add("write", self._invalidate_simulation)

        self.room_windows_open_var = tk.BooleanVar(value=False)
        self._add_room_check(
            group, "Ventanas abiertas", self.room_windows_open_var,
            tooltip=PARAMETER_TIPS["windows_open"]
        )

        self.room_manual_flow_var = tk.StringVar()
        self.room_manual_flow_var.trace_add(
            "write", self._invalidate_simulation
        )
        self._add_room_variable_row(
            group,
            "Caudal manual de ventana (m³/h)",
            self.room_manual_flow_var,
            entry_width,
            tooltip="Vacío: el caudal se calcula a partir de la apertura."
        )

        self._add_room_field(
            group, "Renovaciones base (1/h)", "air_changes_h", float,
            width=entry_width
        )

        # ------------------------- Masa térmica y acabados ----------------
        group = self._add_room_group("Masa térmica y acabados", wide=False)

        self._add_room_field(
            group, "Masa térmica (J/m²K)", "thermal_mass_j_m2k", float,
            width=entry_width
        )

        self.room_thermal_profile_var = tk.StringVar(value="Personalizada")
        self.room_thermal_profile_var.trace_add(
            "write", self._invalidate_simulation
        )
        self.room_thermal_profile_combo = self._add_room_combo(
            group,
            "Nivel de inercia térmica",
            self.room_thermal_profile_var,
            list(THERMAL_MASS_PRESETS.keys()) + ["Personalizada"],
            tooltip=(
                "Perfil de inercia: fija thermal_mass_j_m2k con valores de "
                "referencia (ligera 30 000, media 60 000, pesada 120 000, muy "
                "pesada 200 000 J/m²K). Es la capacidad térmica de la masa "
                "constructiva por m² de suelo; a mayor valor, más lenta es la "
                "respuesta de la estancia y menor el pico de temperatura."
            )
        )
        self.room_thermal_profile_combo.bind(
            "<<ComboboxSelected>>",
            self._on_room_thermal_profile_changed
        )

        self.room_finish_profile_var = tk.StringVar(value="Personalizado")
        self.room_finish_combo = self._add_room_combo(
            group,
            "Perfil de acabado / mobiliario",
            self.room_finish_profile_var,
            list(ROOM_FINISH_PRESETS.keys()) + ["Personalizado"],
            tooltip=(
                "Perfil de acabado: ajusta a la vez el amortiguamiento "
                "higroscópico, el acoplamiento aire-masa y la fracción solar "
                "directa a masa con valores típicos de cada tipo de "
                "superficie. Alicatado amortigua poco; yeso con mobiliario, "
                "bastante; madera, textiles o arcilla, mucho. Después se "
                "puede afinar cada parámetro por separado."
            )
        )
        self.room_finish_combo.bind(
            "<<ComboboxSelected>>",
            self._on_room_finish_profile_changed
        )

        self.room_hygro_buffer_var = tk.StringVar(value="")
        self._add_room_variable_row(
            group, "Amortiguamiento higroscópico",
            self.room_hygro_buffer_var, entry_width,
            tooltip=PARAMETER_TIPS["hygroscopic_buffer_factor"] +
            " Vacío: se usa el valor global de Configuración general."
        )

        self.room_coupling_h_var = tk.StringVar(value="")
        self._add_room_variable_row(
            group, "Acoplamiento aire-masa (W/m²K)",
            self.room_coupling_h_var, entry_width,
            tooltip=PARAMETER_TIPS["internal_coupling_w_m2k"] +
            " Vacío: se usa el valor global de Configuración general."
        )

        self.room_solar_mass_frac_var = tk.StringVar(value="")
        self._add_room_variable_row(
            group, "Fracción solar directa a masa",
            self.room_solar_mass_frac_var, entry_width,
            tooltip=PARAMETER_TIPS["solar_mass_fraction"] +
            " Vacío: se usa el valor global de Configuración general."
        )

        # ------------------------- Ocupación y ganancias ------------------
        group = self._add_room_group("Ocupación y ganancias internas", wide=False)

        self._add_room_field(
            group, "Personas habituales", "people", int, width=entry_width
        )
        self._add_room_field(
            group, "Ganancia interna (W)", "internal_gain_w", float,
            width=entry_width
        )

        # ------------------------- Calefacción ----------------------------
        group = self._add_room_group("Calefacción", wide=False)

        self.room_heater_enabled_var = tk.BooleanVar(value=False)
        self._add_room_check(
            group, "Calefacción disponible en esta estancia",
            self.room_heater_enabled_var,
            tooltip=PARAMETER_TIPS["heater_enabled"]
        )

        self.room_heating_type_var = tk.StringVar(value="butane")
        self._add_room_combo(
            group,
            "Tipo de calefacción",
            self.room_heating_type_var,
            ("butane", "electric", "heat_pump"),
            tooltip=PARAMETER_TIPS["heating_type"]
        )
        self.room_heating_type_var.trace_add("write", self._invalidate_simulation)

        self.room_butane_flued_var = tk.BooleanVar(value=False)
        self._add_room_check(
            group, "Butano con evacuación exterior (chimenea)",
            self.room_butane_flued_var,
            tooltip=PARAMETER_TIPS["butane_flued"]
        )

        self._add_room_field(
            group, "Potencia térmica (kW)", "heater_kw", float,
            width=entry_width
        )

        # ------------------------- Deshumidificación ----------------------
        group = self._add_room_group("Deshumidificación", wide=False)

        self.room_dehumidifier_enabled_var = tk.BooleanVar(value=False)
        self._add_room_check(
            group, "Deshumidificador disponible en esta estancia",
            self.room_dehumidifier_enabled_var,
            tooltip=PARAMETER_TIPS["dehumidifier_enabled"]
        )

        self._add_room_field(
            group, "Capacidad nominal (L/día)", "dehumidifier_l_day", float,
            width=entry_width
        )
        self._add_room_field(
            group, "Potencia eléctrica (kW)", "dehumidifier_power_kw", float,
            width=entry_width
        )

        for var in (
            self.room_heater_enabled_var,
            self.room_butane_flued_var,
            self.room_dehumidifier_enabled_var,
            self.room_floor_ground_var,
            self.room_windows_open_var,
        ):
            var.trace_add("write", self._invalidate_simulation)

        # ------------------------------------------------------------------
        # PERFIL HORARIO: CONSIGNAS Y DISPONIBILIDAD DE EQUIPOS
        #
        # Una franja por hora (0-23). Un valor vacío hereda la consigna de la
        # estancia y, si tampoco existe, la de Configuración general. Así el
        # equipo puede limitarse a las horas en que realmente se usa.
        # ------------------------------------------------------------------

        self.room_hourly_profile = [{} for _ in range(24)]

        hourly_frame = self._add_room_group(
            "Perfil horario por estancia (0-23)", wide=True
        )

        ttk.Label(
            hourly_frame,
            text=(
                "Sin valor: hereda la consigna de la estancia o, en su "
                "defecto, la general."
            )
        ).grid(row=0, column=0, columnspan=3, sticky="w", padx=6, pady=(4, 2))

        hourly_cols = ("hora", "temp", "rh", "calef", "deshum", "ventil")

        self.hourly_tree = ttk.Treeview(
            hourly_frame,
            columns=hourly_cols,
            show="headings",
            height=8,
            selectmode="browse"
        )

        for col, heading, width in [
            ("hora", "Hora", 55),
            ("temp", "T objetivo (°C)", 105),
            ("rh", "HR objetivo (%)", 105),
            ("calef", "Calefacción", 90),
            ("deshum", "Deshumidificador", 110),
            ("ventil", "Ventilación", 90),
        ]:
            self.hourly_tree.heading(col, text=heading)
            self.hourly_tree.column(
                col, width=width, anchor="center", stretch=True
            )

        self.hourly_tree.grid(
            row=1, column=0, columnspan=3, sticky="ew", padx=6, pady=4
        )
        self.hourly_tree.bind(
            "<<TreeviewSelect>>", self._on_hourly_slot_selected
        )

        self.hourly_hour_var = tk.StringVar(value="00")
        self.hourly_temp_var = tk.StringVar(value="")
        self.hourly_rh_var = tk.StringVar(value="")
        self.hourly_heater_var = tk.BooleanVar(value=False)
        self.hourly_dehum_var = tk.BooleanVar(value=False)
        self.hourly_vent_var = tk.BooleanVar(value=False)

        hourly_edit = ttk.Frame(hourly_frame)
        hourly_edit.grid(
            row=2, column=0, columnspan=3, sticky="ew", padx=6, pady=4
        )

        hour_label = ttk.Label(hourly_edit, text="Hora:")
        hour_label.pack(side="left", padx=2)
        ToolTip(hour_label, PARAMETER_TIPS["hourly_hour"])

        ttk.Combobox(
            hourly_edit,
            textvariable=self.hourly_hour_var,
            values=tuple("%02d" % h for h in range(24)),
            state="readonly",
            width=4
        ).pack(side="left", padx=3)

        temp_label = ttk.Label(hourly_edit, text="T (°C):")
        temp_label.pack(side="left", padx=2)
        ToolTip(temp_label, PARAMETER_TIPS["hourly_target_temperature"])

        ttk.Entry(
            hourly_edit, textvariable=self.hourly_temp_var, width=7
        ).pack(side="left", padx=3)

        rh_label = ttk.Label(hourly_edit, text="HR (%):")
        rh_label.pack(side="left", padx=2)
        ToolTip(rh_label, PARAMETER_TIPS["hourly_target_rh"])

        ttk.Entry(
            hourly_edit, textvariable=self.hourly_rh_var, width=7
        ).pack(side="left", padx=3)

        heater_check = ttk.Checkbutton(
            hourly_edit, text="Calef.", variable=self.hourly_heater_var
        )
        heater_check.pack(side="left", padx=3)
        ToolTip(heater_check, PARAMETER_TIPS["hourly_available"])

        dehum_check = ttk.Checkbutton(
            hourly_edit, text="Deshum.", variable=self.hourly_dehum_var
        )
        dehum_check.pack(side="left", padx=3)
        ToolTip(dehum_check, PARAMETER_TIPS["hourly_available"])

        vent_check = ttk.Checkbutton(
            hourly_edit, text="Ventil.", variable=self.hourly_vent_var
        )
        vent_check.pack(side="left", padx=3)
        ToolTip(vent_check, PARAMETER_TIPS["hourly_available"])

        ToolTip(self.hourly_tree, PARAMETER_TIPS["hourly_profile"])

        hourly_btn_row = ttk.Frame(hourly_frame)
        hourly_btn_row.grid(
            row=3, column=0, columnspan=3, sticky="ew", padx=6, pady=(2, 6)
        )

        ttk.Button(
            hourly_btn_row,
            text="Guardar franja",
            command=self._apply_hourly_slot
        ).pack(side="left", padx=3)
        ttk.Button(
            hourly_btn_row,
            text="Heredar (vaciar franja)",
            command=self._clear_hourly_slot
        ).pack(side="left", padx=3)
        ttk.Button(
            hourly_btn_row,
            text="Vaciar las 24 horas",
            command=self._clear_all_hourly_slots
        ).pack(side="left", padx=3)

        # ------------------------------------------------------------------
        # FACHADAS: MUROS Y VENTANAS EN UNA SOLA TABLA
        #
        # Un paño de fachada es una orientación con su muro y, si la tiene,
        # su ventana. Antes había dos tablas separadas (muros y ventanas) que
        # había que casar a mano por orientación; ahora cada columna es un
        # paño completo y los parámetros van en filas, que es como se lee una
        # fachada en obra.
        #
        # Se admiten hasta tres paños. Una columna con muro y ventana a cero
        # no cuenta: no genera grupo en el motor.
        # ------------------------------------------------------------------

        self.room_wall_groups = []
        self.room_window_groups = []
        self.facade_panels = []
        self.room_facade_summary_var = tk.StringVar(value="")

        facade_frame = self._add_room_group(
            "Fachadas: muros y ventanas", wide=True
        )

        ttk.Label(
            facade_frame,
            textvariable=self.room_facade_summary_var,
            justify="left",
            wraplength=640
        ).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=6, pady=(4, 2)
        )

        self.facade_matrix_frame = ttk.Frame(facade_frame)
        self.facade_matrix_frame.grid(
            row=1, column=0, columnspan=2, sticky="ew", padx=6, pady=4
        )

        facade_btn_row = ttk.Frame(facade_frame)
        facade_btn_row.grid(
            row=2, column=0, columnspan=2, sticky="ew", padx=6, pady=(2, 6)
        )

        self.facade_add_btn = ttk.Button(
            facade_btn_row, text="Añadir paño", command=self._add_facade_panel
        )
        self.facade_add_btn.pack(side="left", padx=3)

        self.facade_remove_btn = ttk.Button(
            facade_btn_row, text="Quitar último paño",
            command=self._remove_facade_panel
        )
        self.facade_remove_btn.pack(side="left", padx=3)

        ttk.Label(
            facade_btn_row,
            text="Máximo 3 paños. Deja a cero el muro o la ventana que no "
                 "exista en ese paño.",
            wraplength=420,
            justify="left"
        ).pack(side="left", padx=8)

        # ------------------------------------------------------------------
        # BOTONERA
        # ------------------------------------------------------------------

        # La botonera vive fuera del lienzo desplazable: al bajar por el
        # formulario sigue a la vista, sin tener que llegar al final.
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", padx=8, pady=6)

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

        # Primera colocación y reacción al cambio de ancho.
        self._layout_room_groups()
        self._room_groups_container.bind(
            "<Configure>", self._on_room_groups_configure
        )

    # -----------------------------------------------------------------------
    # CONSTRUCCIÓN DE GRUPOS DEL FORMULARIO DE ESTANCIA
    # -----------------------------------------------------------------------

    def _add_room_group(self, title, wide=False):
        """Crea un grupo (LabelFrame) y lo registra para la colocación."""

        group = ttk.LabelFrame(self._room_groups_container, text=title)
        group.grid_columnconfigure(0, weight=1)
        group.grid_columnconfigure(1, weight=0)
        self._room_groups.append((group, bool(wide)))
        return group

    def _next_room_row(self, group):
        """Fila libre dentro de un grupo, para no llevar la cuenta a mano."""

        rows = [
            int(widget.grid_info().get("row", 0))
            for widget in group.winfo_children()
            if widget.grid_info()
        ]
        return (max(rows) + 1) if rows else 0

    def _add_room_field(self, group, label, key, typ, width=16):
        """Etiqueta y campo numérico o de texto de la estancia.

        El globo descriptivo se toma de PARAMETER_TIPS por la clave de la
        configuración, de modo que la explicación sea la misma en la pestaña
        de estancias y en la general.
        """

        row = self._next_room_row(group)

        label_widget = ttk.Label(
            group, text=label, justify="left", wraplength=190
        )
        label_widget.grid(row=row, column=0, sticky="w", padx=6, pady=2)

        tip = PARAMETER_TIPS.get(key)
        if tip:
            ToolTip(label_widget, tip)

        var = tk.StringVar()
        self.room_form_vars[key] = var
        var.trace_add("write", self._invalidate_simulation)

        ttk.Entry(group, textvariable=var, width=width).grid(
            row=row, column=1, sticky="w", padx=6, pady=2
        )

        self._room_form_fields.append((label, key, typ))

    def _add_room_variable_row(self, group, label, var, width=16, tooltip=None):
        """Etiqueta y campo asociados a una variable ya creada."""

        row = self._next_room_row(group)

        label_widget = ttk.Label(
            group, text=label, justify="left", wraplength=190
        )
        label_widget.grid(row=row, column=0, sticky="w", padx=6, pady=2)

        if tooltip:
            ToolTip(label_widget, tooltip)

        ttk.Entry(group, textvariable=var, width=width).grid(
            row=row, column=1, sticky="w", padx=6, pady=2
        )

    def _add_room_combo(self, group, label, var, values, tooltip=None):
        """Etiqueta y lista desplegable de la estancia."""

        row = self._next_room_row(group)

        label_widget = ttk.Label(
            group, text=label, justify="left", wraplength=190
        )
        label_widget.grid(row=row, column=0, sticky="w", padx=6, pady=2)

        if tooltip:
            ToolTip(label_widget, tooltip)

        combo = ttk.Combobox(
            group, textvariable=var, values=values, state="readonly", width=20
        )
        combo.grid(row=row, column=1, sticky="w", padx=6, pady=2)

        return combo

    def _add_room_check(self, group, label, var, tooltip=None):
        """Casilla de verificación dentro de un grupo.

        La casilla es también la etiqueta: el globo se engancha al propio
        checkbutton para que aparezca al pasar el ratón por el texto.
        """

        row = self._next_room_row(group)

        control = ttk.Checkbutton(group, text=label, variable=var)
        control.grid(
            row=row, column=0, columnspan=2, sticky="w", padx=6, pady=2
        )

        if tooltip:
            ToolTip(control, tooltip)

    def _add_u_row(self, group, key, label, width=16, tooltip=None):
        """Transmitancia con su composición constructiva de referencia."""

        row = self._next_room_row(group)

        label_widget = ttk.Label(
            group, text=label, justify="left", wraplength=190
        )
        label_widget.grid(row=row, column=0, sticky="w", padx=6, pady=2)

        text = (
            "Selecciona una composición constructiva de referencia o "
            "escribe una transmitancia propia."
        )

        if tooltip:
            text = text + " " + tooltip

        ToolTip(label_widget, text)

        self.room_u_profile_vars[key] = tk.StringVar(value="Personalizado")
        self.room_u_vars[key] = tk.StringVar(
            value=str(self.cfg.get(key, 1.0))
        )
        self.room_u_vars[key].trace_add("write", self._invalidate_simulation)

        control_frame = ttk.Frame(group)
        control_frame.grid(row=row, column=1, sticky="ew", padx=6, pady=2)

        combo = ttk.Combobox(
            control_frame,
            textvariable=self.room_u_profile_vars[key],
            values=list(U_VALUE_PRESETS[key].keys()) + ["Personalizado"],
            state="readonly",
            width=22 if not self._is_mobile else 16
        )
        combo.pack(side="left", fill="x", expand=True)

        combo.bind(
            "<<ComboboxSelected>>",
            lambda event, k=key: self._on_room_u_profile_changed(k)
        )

        ttk.Entry(
            control_frame,
            textvariable=self.room_u_vars[key],
            width=8
        ).pack(side="right", padx=(6, 0))

    def _layout_room_groups(self, columns=None):
        """
        Coloca los grupos en una o dos columnas.

        Los grupos de tablas (muros y ventanas) ocupan siempre el ancho
        completo, porque las tablas necesitan más espacio horizontal.
        """

        if not getattr(self, "_room_groups", None):
            return

        if columns is None:
            columns = self._room_group_columns()

        container = self._room_groups_container

        for frame, _wide in self._room_groups:
            frame.grid_forget()

        for column in range(2):
            container.grid_columnconfigure(column, weight=0)

        for column in range(columns):
            container.grid_columnconfigure(
                column, weight=1, uniform="estancia"
            )

        row = 0
        column = 0

        for frame, wide in self._room_groups:
            span = columns if wide else 1

            if column + span > columns:
                row += 1
                column = 0

            frame.grid(
                row=row,
                column=column,
                columnspan=span,
                sticky="nsew",
                padx=6,
                pady=5
            )

            column += span

            if column >= columns:
                row += 1
                column = 0

        self._room_layout_columns = columns

    def _room_group_columns(self):
        """Número de columnas adecuado al ancho disponible."""

        if getattr(self, "_is_mobile", False):
            return 1

        try:
            width = self._room_groups_container.winfo_width()
        except tk.TclError:
            width = 0

        if width <= 1:
            width = int(self.root.winfo_width())

        return 2 if width >= 520 else 1

    def _on_room_groups_configure(self, event=None):
        """Recoloca los grupos cuando cambia el ancho de la ventana."""

        width = event.width if event is not None else None

        if width is None or width <= 1:
            columns = self._room_group_columns()
        elif getattr(self, "_is_mobile", False):
            columns = 1
        else:
            columns = 2 if width >= 520 else 1

        if columns != getattr(self, "_room_layout_columns", None):
            self._layout_room_groups(columns)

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
                "%d / %d · %s" % (
                    self._current_room_index + 1,
                    len(rooms),
                    str(room.get("name", "")).strip() or "sin nombre"
                )
            )

            types = {
                key: typ for (_, key, typ) in self._room_form_fields
            }

            for key, var in self.room_form_vars.items():

                value = room.get(key, "")
                if key == "wall_orientation" and not value:
                    value = "AVERAGE"

                if value is None:
                    value = ""

                # Las personas son un entero: se evita mostrar "1.0".
                if types.get(key) is int:
                    try:
                        number = float(value)
                    except (TypeError, ValueError):
                        pass
                    else:
                        if abs(number - round(number)) < 1e-6:
                            value = int(round(number))

                var.set(str(value))

            # Valores U y perfil constructivo.
            for key, var in self.room_u_vars.items():

                if key == "floor_ground_u":
                    raw_value = room.get("floor_ground_u")
                    if raw_value in (None, ""):
                        # Vacío significa heredar la U del suelo expuesto.
                        # Se muestra vacío, no el número heredado, para que
                        # guardar la estancia no convierta la herencia en un
                        # valor fijo sin que el usuario lo haya decidido.
                        var.set("")
                        self.room_u_profile_vars[key].set("Personalizado")
                        continue
                    value = float(raw_value)
                else:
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

            # Fachadas: muros y ventanas se cargan en una sola matriz.
            self._load_facade_matrix(room)

            profile = room.get("hourly_profile") or {}
            slots = profile.get("slots") if isinstance(profile, dict) else None

            self.room_hourly_profile = [
                dict(slots[index]) if isinstance(slots, list)
                and index < len(slots) and isinstance(slots[index], dict)
                else {}
                for index in range(24)
            ]

            self._refresh_hourly_tree()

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

            # Modo de ventilación por ventanas.
            vent_mode = str(
                room.get("window_ventilation_mode", "single_sided") or "single_sided"
            ).strip().lower()

            if vent_mode not in ("single_sided", "cross"):
                vent_mode = "single_sided"

            self.room_vent_mode_var.set(vent_mode)

            # La U equivalente mostrada debe coincidir con la media
            # ponderada de los paños realmente definidos.
            self._sync_wall_u_field()

        finally:
            self._suspend_invalidation = False

    def _refresh_hourly_tree(self):
        """Vuelca el perfil horario de la estancia en la tabla de 24 franjas."""
        if not hasattr(self, "hourly_tree"):
            return

        for item in self.hourly_tree.get_children():
            self.hourly_tree.delete(item)

        for hour, slot in enumerate(self.room_hourly_profile):
            def text(key, fmt="%.1f"):
                value = slot.get(key)
                return "" if value in (None, "") else fmt % float(value)

            def flag(key):
                if key not in slot:
                    return "Hereda"
                return "Sí" if slot.get(key) else "No"

            self.hourly_tree.insert(
                "", "end", iid=str(hour),
                values=(
                    "%02d:00" % hour,
                    text("target_temperature"),
                    text("target_rh"),
                    flag("heater_available"),
                    flag("dehumidifier_available"),
                    flag("ventilation_available"),
                )
            )

    def _on_hourly_slot_selected(self, event=None):
        selection = self.hourly_tree.selection()

        if not selection:
            return

        hour = int(selection[0])
        slot = self.room_hourly_profile[hour]

        self.hourly_hour_var.set("%02d" % hour)
        self.hourly_temp_var.set(
            "" if slot.get("target_temperature") in (None, "")
            else str(slot["target_temperature"])
        )
        self.hourly_rh_var.set(
            "" if slot.get("target_rh") in (None, "")
            else str(slot["target_rh"])
        )
        self.hourly_heater_var.set(bool(slot.get("heater_available", False)))
        self.hourly_dehum_var.set(
            bool(slot.get("dehumidifier_available", False))
        )
        self.hourly_vent_var.set(bool(slot.get("ventilation_available", False)))

    def _hourly_slot_from_fields(self, hour):
        """Construye la franja a partir de los campos del editor."""
        slot = {}

        temp_text = self.hourly_temp_var.get().strip()
        rh_text = self.hourly_rh_var.get().strip()

        if temp_text:
            temp = self._to_float(temp_text)

            if temp < -30.0 or temp > 50.0:
                raise ValueError("La temperatura objetivo está fuera de rango.")

            slot["target_temperature"] = temp

        if rh_text:
            rh = self._to_float(rh_text)

            if rh < 5.0 or rh > 100.0:
                raise ValueError("La HR objetivo debe estar entre 5 y 100 %.")

            slot["target_rh"] = rh

        slot["heater_available"] = bool(self.hourly_heater_var.get())
        slot["dehumidifier_available"] = bool(self.hourly_dehum_var.get())
        slot["ventilation_available"] = bool(self.hourly_vent_var.get())

        return slot

    def _apply_hourly_slot(self):
        try:
            hour = int(self.hourly_hour_var.get())
            self.room_hourly_profile[hour] = self._hourly_slot_from_fields(hour)
            self._refresh_hourly_tree()
            self.hourly_tree.selection_set(str(hour))
            self._invalidate_simulation()
        except Exception as exc:
            messagebox.showerror("Perfil horario", str(exc))

    def _clear_hourly_slot(self):
        hour = int(self.hourly_hour_var.get())
        self.room_hourly_profile[hour] = {}
        self.hourly_temp_var.set("")
        self.hourly_rh_var.set("")
        self.hourly_heater_var.set(False)
        self.hourly_dehum_var.set(False)
        self.hourly_vent_var.set(False)
        self._refresh_hourly_tree()
        self._invalidate_simulation()

    def _clear_all_hourly_slots(self):
        self.room_hourly_profile = [{} for _ in range(24)]
        self._refresh_hourly_tree()
        self._invalidate_simulation()

    def _sync_wall_u_field(self):
        """Refleja en el formulario la U media ponderada de los paños."""

        if not hasattr(self, "room_u_vars") or "wall_u" not in self.room_u_vars:
            return

        groups = getattr(self, "room_wall_groups", [])
        total_area = sum(float(g.get("area_m2", 0.0) or 0.0) for g in groups)

        if total_area <= 0.0:
            return

        weighted = sum(
            float(g.get("area_m2", 0.0) or 0.0) * float(g.get("u_value", 0.0) or 0.0)
            for g in groups
        ) / total_area

        var = self.room_u_vars["wall_u"]

        try:
            current = self._to_float(var.get())
        except Exception:
            current = None

        if current is None or abs(current - weighted) > 1e-6:
            previous = self._suspend_invalidation
            self._suspend_invalidation = True
            try:
                var.set(str(round(weighted, 4)))
            finally:
                self._suspend_invalidation = previous

    # -----------------------------------------------------------------------
    # MATRIZ DE FACHADAS (PAÑOS EN COLUMNAS, PARÁMETROS EN FILAS)
    # -----------------------------------------------------------------------

    FACADE_MAX_PANELS = 3

    FACADE_ROWS = (
        ("orientation", "Orientación", "combo", "wall_orientation"),
        ("wall_area", "Muro (m²)", "entry", "wall_area"),
        ("wall_u", "U del muro (W/m²K)", "entry", "wall_u"),
        ("win_area", "Ventana (m²)", "entry", "window_area"),
        ("win_u", "U de la ventana (W/m²K)", "entry", "window_u"),
        ("g", "Factor solar g (-)", "entry", "solar_factor"),
        ("shade", "Sombreado (-)", "entry", "solar_shading_factor"),
    )

    def _new_facade_panel(self, wall=None, window=None):
        """
        Crea las variables de un paño a partir de un grupo de muro y otro de
        ventana. Los valores que faltan toman los agregados de la estancia.
        """

        wall = wall or {}
        window = window or {}

        orientation = wall.get("orientation") or window.get("orientation") or "S"

        wall_u = wall.get("u_value")
        if wall_u in (None, ""):
            wall_u = self.cfg.get("wall_u", 1.1)

        win_u = self.cfg.get("window_u", 2.4)

        return {
            "orientation": tk.StringVar(value=str(orientation).upper()),
            "wall_area": tk.StringVar(value=str(wall.get("area_m2", 0.0))),
            "wall_u": tk.StringVar(value=str(wall_u if wall_u not in (None, "") else 1.1)),
            "win_area": tk.StringVar(value=str(window.get("area_m2", 0.0))),
            "win_u": tk.StringVar(value=str(win_u)),
            "g": tk.StringVar(value=str(window.get("g_factor", 0.55))),
            "shade": tk.StringVar(value=str(window.get("shade_factor", 1.0))),
        }

    def _load_facade_matrix(self, room):
        """
        Rellena la matriz de fachadas desde la estancia.

        Los JSON antiguos sin grupos se convierten en un único paño con los
        totales wall_area/window_area y la orientación predominante. Muros y
        ventanas se emparejan por orden; si una estancia tiene más muros que
        ventanas (o al revés), las columnas sobrantes quedan con el otro
        campo a cero.
        """

        walls = copy.deepcopy(room.get("wall_groups") or [])
        if not walls and float(room.get("wall_area", 0.0) or 0.0) > 0.0:
            walls = [{
                "orientation": room.get("wall_orientation", "AVERAGE"),
                "area_m2": float(room.get("wall_area", 0.0)),
                "u_value": float(room.get("wall_u", 1.1) or 1.1)
            }]

        windows = copy.deepcopy(room.get("window_groups") or [])
        if not windows and float(room.get("window_area", 0.0) or 0.0) > 0.0:
            windows = [{
                "orientation": room.get("wall_orientation", "AVERAGE"),
                "area_m2": float(room.get("window_area", 0.0)),
                "g_factor": float(self.cfg.get("solar_factor", 0.55)),
                "shade_factor": float(self.cfg.get("solar_shading_factor", 1.0))
            }]

        self.room_wall_groups = walls
        self.room_window_groups = windows

        count = max(1, min(self.FACADE_MAX_PANELS, max(len(walls), len(windows))))

        self.facade_panels = []

        for index in range(count):
            wall = walls[index] if index < len(walls) else None
            window = windows[index] if index < len(windows) else None
            self.facade_panels.append(self._new_facade_panel(wall, window))

        self._rebuild_facade_matrix()
        self._update_facade_summary()

    def _rebuild_facade_matrix(self):
        """Dibuja la matriz de fachadas con los paños actuales."""

        if not hasattr(self, "facade_matrix_frame"):
            return

        for child in self.facade_matrix_frame.winfo_children():
            child.destroy()

        columns = len(self.facade_panels)

        self.facade_matrix_frame.grid_columnconfigure(0, weight=0)
        for column in range(1, columns + 1):
            self.facade_matrix_frame.grid_columnconfigure(column, weight=1, uniform="fachada")

        ttk.Label(
            self.facade_matrix_frame, text="Parámetro",
            font=("Segoe UI", 8, "bold")
        ).grid(row=0, column=0, sticky="w", padx=4, pady=3)

        for index in range(columns):
            ttk.Label(
                self.facade_matrix_frame,
                text="Paño %d" % (index + 1),
                font=("Segoe UI", 8, "bold")
            ).grid(row=0, column=index + 1, sticky="w", padx=4, pady=3)

        for row, (key, label, kind, tip_key) in enumerate(self.FACADE_ROWS, start=1):

            label_widget = ttk.Label(
                self.facade_matrix_frame, text=label, justify="left",
                wraplength=150
            )
            label_widget.grid(row=row, column=0, sticky="w", padx=4, pady=2)

            tip = PARAMETER_TIPS.get(tip_key)
            if tip:
                ToolTip(label_widget, tip)

            for index, panel in enumerate(self.facade_panels):

                var = panel[key]

                if kind == "combo":
                    widget = ttk.Combobox(
                        self.facade_matrix_frame,
                        textvariable=var,
                        values=("N", "NE", "E", "SE", "S", "SO", "O", "NO", "AVERAGE"),
                        state="readonly",
                        width=9
                    )
                else:
                    widget = ttk.Entry(
                        self.facade_matrix_frame, textvariable=var, width=10
                    )

                widget.grid(row=row, column=index + 1, sticky="ew", padx=4, pady=2)

        self._update_facade_buttons()

    def _update_facade_buttons(self):
        """Activa o desactiva los botones según el número de paños."""

        count = len(getattr(self, "facade_panels", []))

        try:
            self.facade_add_btn.configure(
                state="normal" if count < self.FACADE_MAX_PANELS else "disabled"
            )
            self.facade_remove_btn.configure(
                state="normal" if count > 1 else "disabled"
            )
        except tk.TclError:
            pass

    def _add_facade_panel(self):
        if len(self.facade_panels) >= self.FACADE_MAX_PANELS:
            return
        self.facade_panels.append(self._new_facade_panel())
        self._rebuild_facade_matrix()
        self._update_facade_summary()
        self._invalidate_simulation()

    def _remove_facade_panel(self):
        if len(self.facade_panels) <= 1:
            return
        self.facade_panels.pop()
        self._rebuild_facade_matrix()
        self._update_facade_summary()
        self._invalidate_simulation()

    def _commit_facade_matrix(self):
        """
        Convierte la matriz en las listas wall_groups y window_groups.

        Solo se crea grupo para un paño cuando su superficie es positiva. La
        orientación se valida contra las que entiende el motor solar. La U de
        un muro o de una ventana puede ser cero si ese cerramiento no existe.
        """

        valid = set(SOLAR_ORIENTATIONS) | {"AVERAGE", "MEDIA", "DESCONOCIDA"}

        walls = []
        windows = []

        for index, panel in enumerate(self.facade_panels, start=1):

            orientation = panel["orientation"].get().strip().upper() or "AVERAGE"

            if orientation not in valid:
                raise ValueError(
                    "La orientación del paño %d no es válida." % index
                )

            wall_area = self._to_float(panel["wall_area"].get() or "0")
            wall_u = self._to_float(panel["wall_u"].get() or "0")
            win_area = self._to_float(panel["win_area"].get() or "0")
            win_u = self._to_float(panel["win_u"].get() or "0")
            g_factor = self._to_float(panel["g"].get() or "0")
            shade = self._to_float(panel["shade"].get() or "1")

            if min(wall_area, wall_u, win_area, win_u, g_factor, shade) < 0:
                raise ValueError(
                    "El paño %d tiene valores negativos." % index
                )

            if not 0.0 <= g_factor <= 1.0:
                raise ValueError(
                    "El factor solar del paño %d debe estar entre 0 y 1." % index
                )

            if not 0.0 <= shade <= 1.0:
                raise ValueError(
                    "El sombreado del paño %d debe estar entre 0 y 1." % index
                )

            if wall_area > 0.0:
                walls.append({
                    "orientation": orientation,
                    "area_m2": wall_area,
                    "u_value": wall_u
                })

            if win_area > 0.0:
                windows.append({
                    "orientation": orientation,
                    "area_m2": win_area,
                    "g_factor": g_factor,
                    "shade_factor": shade
                })

        self.room_wall_groups = walls
        self.room_window_groups = windows

        self._update_facade_summary()

    def _update_facade_summary(self):
        """Resume superficies y U medias de la matriz en una línea."""

        wall_area = 0.0
        wall_ua = 0.0
        win_area = 0.0

        for panel in getattr(self, "facade_panels", []):
            try:
                area = self._to_float(panel["wall_area"].get() or "0")
                u_value = self._to_float(panel["wall_u"].get() or "0")
                area_win = self._to_float(panel["win_area"].get() or "0")
            except ValueError:
                continue
            wall_area += max(0.0, area)
            wall_ua += max(0.0, area) * max(0.0, u_value)
            win_area += max(0.0, area_win)

        wall_u = (wall_ua / wall_area) if wall_area > 0.0 else 0.0

        self.room_facade_summary_var.set(
            "Muros: %.2f m² (U media %.2f W/m²K) · Huecos: %.2f m²"
            % (wall_area, wall_u, win_area)
        )

        self._sync_wall_u_field()

    def _collect_room_form(self):
        """
        Lee, valida y devuelve el diccionario de configuración
        correspondiente a la estancia actualmente seleccionada.
        """

        try:
            data = copy.deepcopy(self.cfg["rooms"][self._current_room_index])
            # Estos parámetros antiguos no intervenían en window_airflow();
            # no deben permanecer como controles fantasma en el JSON.
            # ESTO HAY QUE REVISARLO: HACEN FALTA ESTOS PARAMETROS EN EL CODIGO? SI NO, SE ELIMINAN...
            data.pop("wind_factor", None)
            data.pop("window_opening_area_m2", None)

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

                    raw_value = value.replace(",", ".")

                    try:
                        number = float(raw_value)
                    except ValueError:
                        raise ValueError(
                            "El campo '%s' debe contener un número válido."
                            % key
                        )

                    if typ is int:
                        if abs(number - round(number)) > 1e-6:
                            raise ValueError(
                                "El campo '%s' debe ser un número entero."
                                % key
                            )
                        data[key] = int(round(number))
                    else:
                        data[key] = number

            # Transmitancias U.
            for key, var in self.room_u_vars.items():

                raw_u = var.get().strip()

                if key == "floor_ground_u" and not raw_u:
                    # Vacío: el motor hereda la U del suelo expuesto. Se
                    # guarda None, no el número que se mostraba.
                    data[key] = None
                    data[key + "_profile"] = "Personalizado"
                    continue

                data[key] = self._to_float(
                    raw_u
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

            data["hourly_profile"] = {
                "slots": copy.deepcopy(self.room_hourly_profile)
            }

            # La tabla de fachadas es la única fuente de verdad de muros y
            # ventanas. Se consolida aquí y de ella salen los grupos y los
            # agregados que el motor usa como respaldo.
            self._commit_facade_matrix()

            data["wall_groups"] = copy.deepcopy(self.room_wall_groups)
            total_wall_area = sum(float(g.get("area_m2", 0.0)) for g in data["wall_groups"])
            data["wall_area"] = total_wall_area
            if total_wall_area > 0.0:
                aggregate_u = sum(
                    float(g.get("area_m2", 0.0)) * float(g.get("u_value", 0.0))
                    for g in data["wall_groups"]
                ) / total_wall_area

                # Si quedara un campo de U equivalente editable, se reparte
                # entre los paños conservando sus superficies. Con la tabla
                # de fachadas ese campo ya no se muestra; el respaldo sigue
                # aquí para configuraciones antiguas.
                target_u = None
                if "wall_u" in self.room_u_vars:
                    try:
                        target_u = self._to_float(self.room_u_vars["wall_u"].get())
                    except ValueError:
                        target_u = None

                if target_u is not None and abs(target_u - aggregate_u) > 1e-6:
                    set_wall_u_equivalent(data, target_u)
                    total_wall_area = sum(
                        float(g.get("area_m2", 0.0))
                        for g in data["wall_groups"]
                    )
                    aggregate_u = sum(
                        float(g.get("area_m2", 0.0)) * float(g.get("u_value", 0.0))
                        for g in data["wall_groups"]
                    ) / total_wall_area if total_wall_area > 0.0 else target_u

                data["wall_u"] = aggregate_u

            # Grupos de ventanas.
            data["window_groups"] = copy.deepcopy(
                self.room_window_groups
            )

            data["window_area"] = sum(
                float(group.get("area_m2", 0.0))
                for group in data["window_groups"]
            )

            if data["window_area"] > 0.0:
                data["window_u"] = sum(
                    float(group.get("area_m2", 0.0))
                    * float(group.get("u_value", 2.4) or 2.4)
                    for group in data["window_groups"]
                ) / data["window_area"]

            orientations = {
                str(group.get("orientation", "AVERAGE")).upper()
                for group in data["wall_groups"]
            }

            data["wall_orientation"] = (
                orientations.pop() if len(orientations) == 1 else "AVERAGE"
            )

            # Tipo de calefacción.
            heating_type = self.room_heating_type_var.get().strip()

            if heating_type:
                data["heating_type"] = heating_type

            # Ventanas: estado de apertura.
            data["windows_open"] = bool(
                self.room_windows_open_var.get()
            )

            # Modo de ventilación por ventanas.
            vent_mode = self.room_vent_mode_var.get().strip().lower()

            if vent_mode not in ("single_sided", "cross"):
                vent_mode = "single_sided"

            data["window_ventilation_mode"] = vent_mode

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
                "floor_ground_u",
                "air_changes_h",
                "thermal_mass_j_m2k",
                "people",
                "internal_gain_w",
                "dehumidifier_l_day",
                "dehumidifier_power_kw",
                "heater_kw"
            )

            for key in non_negative:

                value = data.get(key)
                if value is not None and value < 0:
                    raise ValueError(
                        "%s no puede ser negativo." % key
                    )

            if data["wall_orientation"] not in set(SOLAR_ORIENTATIONS) | {"AVERAGE", "MEDIA", "DESCONOCIDA"}:
                raise ValueError("La orientación del muro exterior no es válida.")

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

        except ValueError:
            # Los errores de validación se propagan: quien llama decide si
            # los muestra en un diálogo. Así el colector también sirve para
            # pruebas y para exportar la configuración sin abrir ventanas.
            raise

        except Exception as exc:

            messagebox.showerror(
                "Datos de estancia",
                str(exc)
            )

            return None


    def _commit_room_form(self):
        """Valida y guarda el formulario en la estancia actual."""

        try:
            data = self._collect_room_form()
        except ValueError as exc:
            messagebox.showerror("Datos de estancia", str(exc))
            return False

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
            "roof_tilt_deg": 0.0,
            "roof_azimuth_deg": 180.0,

            "floor_exposed_area": 0.0,
            "floor_u": 1.6,
            "floor_ground_u": None,
            "wall_orientation": "AVERAGE",
            "wall_groups": [],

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
            "window_groups": [],
            "window_airflow_m3_h": None,
            "window_discharge_coefficient": 0.60,
            "window_open_ratio": 0.5,
            "window_open_height": 1.2,
            "window_ventilation_mode": "single_sided"
        }

        # El motor normaliza tipos y elimina claves heredadas.
        new_room = normalize_room(new_room)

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

        type_label = ttk.Label(row1, text="Tipo:")
        type_label.pack(side="left", padx=2)
        ToolTip(type_label, PARAMETER_TIPS["connection_type"])
        self.conn_type_combo = ttk.Combobox(
            row1,
            textvariable=self.conn_type_var,
            values=("open", "ajar", "closed_gap", "closed", "custom"),
            state="readonly",
            width=12
        )
        self.conn_type_combo.pack(side="left", padx=4)
        self.conn_type_combo.bind("<<ComboboxSelected>>", self._on_connection_type_changed)

        row2 = ttk.Frame(edit_box)
        row2.pack(fill="x", padx=6, pady=4)

        self.conn_factor_var = tk.StringVar(value="0.5")
        self.conn_opening_factor_var = tk.StringVar(value="1.0")
        self.conn_flow_var = tk.StringVar(value="")

        factor_label = ttk.Label(row2, text="Factor transf. vent. (0-1):")
        factor_label.pack(side="left", padx=2)
        ToolTip(factor_label, PARAMETER_TIPS["connection_transfer"])
        ttk.Entry(row2, textvariable=self.conn_factor_var, width=7).pack(side="left", padx=4)

        open_label = ttk.Label(row2, text="Apertura efectiva (0-1):")
        open_label.pack(side="left", padx=2)
        ToolTip(open_label, PARAMETER_TIPS["connection_opening"])
        ttk.Entry(row2, textvariable=self.conn_opening_factor_var, width=7).pack(side="left", padx=4)

        flow_label = ttk.Label(row2, text="Caudal custom m³/h:")
        flow_label.pack(side="left", padx=2)
        ToolTip(flow_label, PARAMETER_TIPS["connection_flow"])
        ttk.Entry(row2, textvariable=self.conn_flow_var, width=10).pack(side="left", padx=4)

        # Geometría de la puerta y conducción de la hoja. Antes no se podían
        # editar y el motor usaba siempre 0,82 x 2,03 m y U = 2,0 W/m²K. Son
        # justamente los datos que deciden cuánto calor pasa por una puerta
        # cerrada, así que deben estar a la vista.
        row3 = ttk.Frame(edit_box)
        row3.pack(fill="x", padx=6, pady=4)

        self.conn_width_var = tk.StringVar(value="0.82")
        self.conn_height_var = tk.StringVar(value="2.03")
        self.conn_cd_var = tk.StringVar(value="0.62")
        self.conn_door_u_var = tk.StringVar(value="2.0")

        for text, var, width, tip in [
            ("Ancho (m):", self.conn_width_var, 7,
             PARAMETER_TIPS["connection_width"]),
            ("Alto (m):", self.conn_height_var, 7,
             PARAMETER_TIPS["connection_height"]),
            ("Coef. descarga (0-1):", self.conn_cd_var, 7,
             PARAMETER_TIPS["connection_discharge"]),
            ("U hoja cerrada (W/m²K):", self.conn_door_u_var, 7,
             PARAMETER_TIPS["connection_door_u"]),
        ]:
            label = ttk.Label(row3, text=text)
            label.pack(side="left", padx=2)
            ToolTip(label, tip)
            entry = ttk.Entry(row3, textvariable=var, width=width)
            entry.pack(side="left", padx=4)
            entry.bind("<KeyRelease>", self._invalidate_simulation, add="+")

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
        cols = ("room_a", "room_b", "type", "ventilation_transfer_factor", "opening_factor", "airflow_m3_h")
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
            "opening_factor": "Apertura efectiva",
            "airflow_m3_h": "Caudal custom m³/h"
        }
        widths = {
            "room_a": 96, "room_b": 96, "type": 78,
            "ventilation_transfer_factor": 82, "opening_factor": 82,
            "airflow_m3_h": 96
        }

        for col in cols:
            self.connection_tree.heading(col, text=headings[col])
            self.connection_tree.column(
                col, width=widths[col], minwidth=60,
                anchor="center", stretch=False
            )

        ttk.Label(
            tree_container,
            text="Doble clic en una celda para editarla; Escape cancela."
        ).pack(side="bottom", anchor="w", pady=(4, 0))

        scroll_y = tk.Scrollbar(
            tree_container, orient="vertical",
            command=self.connection_tree.yview, width=16
        )
        scroll_x = tk.Scrollbar(
            tree_container, orient="horizontal",
            command=self.connection_tree.xview, width=16
        )
        self.connection_tree.configure(
            yscrollcommand=scroll_y.set, xscrollcommand=scroll_x.set
        )
        self.connection_tree.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")

        self.connection_tree.bind("<<TreeviewSelect>>", self._on_connection_selected)

        self._connection_editor = TableCellEditor(
            self.connection_tree,
            self._commit_connection_cell,
            combos=self._connection_cell_choices,
            editable=cols
        )

    def _on_connection_type_changed(self, event=None):
        """Carga la geometría y la apertura de referencia del tipo elegido."""
        conn_type = self.conn_type_var.get().strip() or "open"
        defaults = DOOR_DEFAULTS.get(conn_type, DOOR_DEFAULTS["open"])
        self.conn_opening_factor_var.set(str(defaults.get("opening_factor", 1.0)))
        self.conn_width_var.set(str(defaults.get("width_m", 0.82)))
        self.conn_height_var.set(str(defaults.get("height_m", 2.03)))
        self.conn_cd_var.set(str(defaults.get("discharge_coefficient", 0.62)))
        self.conn_door_u_var.set(str(defaults.get("door_u_w_m2k", 2.0)))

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
                    conn.get("opening_factor", DOOR_DEFAULTS.get(conn.get("type", "open"), DOOR_DEFAULTS["open"]).get("opening_factor", 1.0)),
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
        self._connection_base = dict(conn)
        self.conn_factor_var.set(str(conn.get("ventilation_transfer_factor", 0.5)))
        default_opening = DOOR_DEFAULTS.get(conn.get("type", "open"), DOOR_DEFAULTS["open"]).get("opening_factor", 1.0)
        self.conn_opening_factor_var.set(str(conn.get("opening_factor", default_opening)))
        flow = conn.get("airflow_m3_h", conn.get("flow_m3_h"))
        self.conn_flow_var.set("" if flow is None else str(flow))

        defaults = DOOR_DEFAULTS.get(conn.get("type", "open"), DOOR_DEFAULTS["open"])
        self.conn_width_var.set(str(conn.get("width_m", defaults["width_m"])))
        self.conn_height_var.set(str(conn.get("height_m", defaults["height_m"])))
        self.conn_cd_var.set(str(conn.get(
            "discharge_coefficient", defaults["discharge_coefficient"]
        )))
        self.conn_door_u_var.set(str(conn.get(
            "door_u_w_m2k", defaults["door_u_w_m2k"]
        )))

    def _connection_cell_choices(self, column):
        """Valores admitidos al editar una celda de la tabla de conexiones."""

        if column in ("room_a", "room_b"):
            return [r.get("name", "") for r in self.cfg.get("rooms", [])]

        if column == "type":
            return tuple(DOOR_DEFAULTS.keys())

        return None

    def _commit_connection_cell(self, row, column, text):
        """Aplica el valor editado en una celda de la tabla de conexiones."""

        try:
            index = int(row)
            connections = self.cfg.setdefault("connections", [])

            if not 0 <= index < len(connections):
                raise ValueError("La fila ya no existe.")

            conn = dict(connections[index])
            text = (text or "").strip()

            if column in ("room_a", "room_b"):
                room_names = [
                    r.get("name", "") for r in self.cfg.get("rooms", [])
                ]

                if text not in room_names:
                    raise ValueError(
                        "La estancia '%s' no existe." % text
                    )

                other = "room_b" if column == "room_a" else "room_a"

                if text == str(conn.get(other, "")).strip():
                    raise ValueError(
                        "Una conexión debe unir dos estancias diferentes."
                    )

                conn[column] = text

            elif column == "type":
                if text not in DOOR_DEFAULTS:
                    raise ValueError("Tipo de conexión no válido: %s" % text)

                if text != conn.get("type"):
                    defaults = DOOR_DEFAULTS[text]
                    conn["opening_factor"] = defaults.get(
                        "opening_factor", 1.0
                    )
                    for key, value in defaults.items():
                        conn.setdefault(key, value)

                conn["type"] = text

            elif column == "ventilation_transfer_factor":
                value = self._to_float(text)
                if not 0.0 <= value <= 1.0:
                    raise ValueError(
                        "El factor de transferencia debe estar entre 0 y 1."
                    )
                conn[column] = value

            elif column == "opening_factor":
                value = self._to_float(text)
                if not 0.0 <= value <= 1.0:
                    raise ValueError(
                        "El factor de apertura debe estar entre 0 y 1."
                    )
                conn[column] = value

            elif column == "airflow_m3_h":
                value = self._to_float(text) if text else None

                if value is not None and value < 0.0:
                    raise ValueError(
                        "El caudal personalizado no puede ser negativo."
                    )

                if conn.get("type") == "custom" and value is None:
                    raise ValueError(
                        "El tipo 'custom' necesita un caudal en m³/h."
                    )

                conn["airflow_m3_h"] = value
                conn.pop("flow_m3_h", None)

            else:
                return

            connections[index] = conn
            self._refresh_connections()
            self._invalidate_simulation()

        except Exception as exc:
            messagebox.showerror("Conexión", str(exc))
            self._refresh_connections()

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
        opening_factor = self._to_float(self.conn_opening_factor_var.get())
        if not 0.0 <= opening_factor <= 1.0:
            raise ValueError("El factor de apertura debe estar entre 0 y 1.")

        flow_str = self.conn_flow_var.get().strip()
        flow = self._to_float(flow_str) if flow_str else None
        if flow is not None and flow < 0:
            raise ValueError("El caudal personalizado no puede ser negativo.")
        if ctype == "custom" and flow is None:
            raise ValueError("Debes indicar un caudal m³/h para tipo 'custom'.")

        # La geometría del hueco y la conducción del tabique no se editan en
        # esta pestaña, pero tampoco deben perderse al guardar una conexión:
        # se conservan los valores existentes o se toman los del tipo de puerta.
        base = dict(getattr(self, "_connection_base", {}) or {})
        defaults = DOOR_DEFAULTS.get(ctype, DOOR_DEFAULTS["open"])

        for key, value in defaults.items():
            base.setdefault(key, value)

        base.setdefault("partition_ua_w_k", 0.0)

        width = self._to_float(self.conn_width_var.get())
        height = self._to_float(self.conn_height_var.get())
        cd_value = self._to_float(self.conn_cd_var.get())
        door_u = self._to_float(self.conn_door_u_var.get())

        if width <= 0.0 or height <= 0.0:
            raise ValueError("El ancho y el alto de la puerta deben ser positivos.")
        if not 0.05 <= cd_value <= 1.0:
            raise ValueError("El coeficiente de descarga debe estar entre 0,05 y 1.")
        if not 0.0 < door_u <= 10.0:
            raise ValueError("La U de la hoja debe estar entre 0 y 10 W/m²K.")

        base.update({
            "room_a": room_a,
            "room_b": room_b,
            "type": ctype,
            "ventilation_transfer_factor": factor,
            "opening_factor": opening_factor,
            "airflow_m3_h": flow,
            "width_m": width,
            "height_m": height,
            "discharge_coefficient": cd_value,
            "door_u_w_m2k": door_u
        })

        return base

    def _add_connection(self):
        try:
            self._connection_base = {}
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
            "time": 110, "temp": 58, "rh": 58, "ghi": 62,
            "dni": 62, "dhi": 62, "wind": 62, "direction": 56
        }

        for column in columns:
            self.weather_tree.heading(column, text=headings[column])
            self.weather_tree.column(
                column, width=widths[column], minwidth=50,
                anchor="center", stretch=False
            )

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

        ttk.Label(
            container,
            text="Doble clic en una celda para editarla; Escape cancela."
        ).grid(row=2, column=0, sticky="w", pady=(4, 0))

        # La hora es la referencia temporal de la fila y no se edita
        # directamente: cambiar la hora alteraría el orden del perfil.
        self._weather_editor = TableCellEditor(
            self.weather_tree,
            self._commit_weather_cell,
            editable=tuple(c for c in columns if c != "time")
        )

    def _on_weather_selected(self, event=None):
        sel = self.weather_tree.selection()
        if not sel:
            return
        idx = int(sel[0])
        fields = weather_row_editable(self.cfg["weather"][idx])
        self.wx_selected_label.configure(text="Editando índice horario: %02d" % idx)
        self.wx_edit_vars["temp"].set(str(fields["temperature"]))
        self.wx_edit_vars["rh"].set(str(fields["rh"]))
        self.wx_edit_vars["ghi"].set(str(fields["solar"]))
        self.wx_edit_vars["dni"].set(
            "" if fields["dni"] is None else str(fields["dni"])
        )
        self.wx_edit_vars["dhi"].set(
            "" if fields["dhi"] is None else str(fields["dhi"])
        )
        self.wx_edit_vars["wind"].set(str(fields["wind_speed_m_s"]))
        self.wx_edit_vars["dir"].set(
            "" if fields["wind_direction_deg"] is None
            else str(fields["wind_direction_deg"])
        )

    def _validate_weather_values(
        self, temperature, rh, solar, wind, direction, dni, dhi
    ):
        """Comprueba los rangos físicos de una fila del perfil exterior."""

        if not 0.0 <= rh <= 100.0:
            raise ValueError("La HR debe estar entre 0 y 100 %.")

        if solar < 0.0 or wind < 0.0 or (
            dni is not None and dni < 0.0
        ) or (dhi is not None and dhi < 0.0):
            raise ValueError(
                "La radiación y el viento no pueden ser negativos."
            )

        if direction is not None and not 0.0 <= direction <= 360.0:
            raise ValueError("La dirección debe estar entre 0 y 360°.")

        if temperature < -80.0 or temperature > 60.0:
            raise ValueError(
                "La temperatura exterior debe estar entre -80 y 60 °C."
            )

    def _commit_weather_cell(self, row, column, text):
        """Aplica el valor editado en una celda de la tabla del perfil."""

        try:
            index = int(row)
            rows = self.cfg.get("weather", [])

            if not 0 <= index < len(rows):
                raise ValueError("La fila ya no existe.")

            mapping = {
                "temp": "temperature",
                "rh": "rh",
                "ghi": "solar",
                "dni": "dni",
                "dhi": "dhi",
                "wind": "wind_speed_m_s",
                "direction": "wind_direction_deg"
            }

            if column not in mapping:
                return

            fields = weather_row_editable(rows[index])
            changes = {
                "temperature": fields["temperature"],
                "rh": fields["rh"],
                "solar": fields["solar"],
                "wind_speed_m_s": fields["wind_speed_m_s"],
                "wind_direction_deg": fields["wind_direction_deg"],
                "dni": fields["dni"],
                "dhi": fields["dhi"]
            }

            target = mapping[column]
            text = (text or "").strip()

            if not text:
                if target in ("dni", "dhi", "wind_direction_deg"):
                    changes[target] = None
                else:
                    raise ValueError("Este campo no puede quedar vacío.")
            else:
                changes[target] = self._to_float(text)

            self._validate_weather_values(
                changes["temperature"],
                changes["rh"],
                changes["solar"],
                changes["wind_speed_m_s"],
                changes["wind_direction_deg"],
                changes["dni"],
                changes["dhi"]
            )

            self.cfg["weather"][index] = apply_weather_row_edit(
                rows[index], **changes
            )
            self._invalidate_simulation()
            self._refresh_weather()

        except Exception as exc:
            messagebox.showerror("Perfil exterior", str(exc))
            self._refresh_weather()

    def _apply_weather_edit(self):
        sel = self.weather_tree.selection()
        if not sel:
            messagebox.showwarning("Perfil exterior", "Selecciona primero una fila horaria.")
            return
        try:
            idx = int(sel[0])
            temp = self._to_float(self.wx_edit_vars["temp"].get())
            rh = self._to_float(self.wx_edit_vars["rh"].get())
            ghi = self._to_float(self.wx_edit_vars["ghi"].get())
            wind = self._to_float(self.wx_edit_vars["wind"].get())
            dir_s = self.wx_edit_vars["dir"].get().strip()
            direction = self._to_float(dir_s) if dir_s else None

            dni_s = self.wx_edit_vars["dni"].get().strip()
            dhi_s = self.wx_edit_vars["dhi"].get().strip()
            dni = self._to_float(dni_s) if dni_s else None
            dhi = self._to_float(dhi_s) if dhi_s else None

            self._validate_weather_values(
                temp, rh, ghi, wind, direction, dni, dhi
            )

            # Se actualizan solo los campos editados y se conserva el formato
            # original de la fila (lista o diccionario).
            self.cfg["weather"][idx] = apply_weather_row_edit(
                self.cfg["weather"][idx],
                temperature=temp,
                rh=rh,
                solar=ghi,
                wind_speed_m_s=wind,
                wind_direction_deg=direction,
                dni=dni,
                dhi=dhi
            )
            self._invalidate_simulation()
            self._refresh_weather()
        except Exception as exc:
            messagebox.showerror("Perfil exterior", str(exc))

    def _refresh_weather(self):
        for item in self.weather_tree.get_children():
            self.weather_tree.delete(item)

        rows = self.cfg.get("weather", [])

        for idx, row in enumerate(rows):

            fields = weather_row_editable(row)

            # En la celda solo se muestra la hora, no la fecha completa.
            time_label = "%02d:00" % int(fields["hour"] % 24)

            self.weather_tree.insert(
                "",
                "end",
                iid=str(idx),
                values=(
                    time_label,
                    fields["temperature"],
                    fields["rh"],
                    fields["solar"],
                    "" if fields["dni"] is None else fields["dni"],
                    "" if fields["dhi"] is None else fields["dhi"],
                    fields["wind_speed_m_s"],
                    "" if fields["wind_direction_deg"] is None
                    else fields["wind_direction_deg"]
                )
            )

    # -----------------------------------------------------------------------
    # PESTAÑA DE DATOS DEL MODELO
    # -----------------------------------------------------------------------

    def _build_model_tab(self):
        """
        Auditoría de los datos que el motor va a usar.

        La pestaña no edita nada: muestra, con los valores ya resueltos, todo
        lo que entra en el cálculo. Sirve para tres cosas:

          - comprobar que la interfaz y el motor hablan de los mismos números;
          - ver de un vistazo qué parámetros son propios de la estancia y
            cuáles heredan el valor global;
          - comparar dos versiones o dos configuraciones exportando la tabla.

        La tabla por estancia tiene los parámetros en filas y una columna por
        estancia. Los valores derivados (UA de cada cerramiento, UA total,
        volumen, capacidad) se calculan con las mismas funciones del motor, de
        modo que no pueden discrepar de los resultados.
        """

        frame = self.tab_model

        bar = ttk.Frame(frame)
        bar.pack(fill="x", padx=8, pady=(8, 4))

        ttk.Label(
            bar,
            text="Valores resueltos que entran en el cálculo. Nada de esta "
                 "pestaña se edita: los cambios se hacen en las pestañas "
                 "correspondientes."
        ).pack(side="left")

        ttk.Button(
            bar, text="Actualizar", command=self._refresh_model_data
        ).pack(side="right", padx=4)

        ttk.Button(
            bar, text="Exportar tabla (CSV)",
            command=self._export_model_table
        ).pack(side="right", padx=4)

        ttk.Button(
            bar, text="Exportar configuración efectiva (JSON)",
            command=self._export_effective_config
        ).pack(side="right", padx=4)

        # ------------------------- Parámetros globales -------------------
        global_group = ttk.LabelFrame(frame, text="Parámetros globales")
        global_group.pack(fill="x", padx=8, pady=4)

        self.model_global_tree = ttk.Treeview(
            global_group,
            columns=("param", "valor", "unidad"),
            show="headings",
            height=9
        )

        for column, title, width in (
            ("param", "Parámetro", 320),
            ("valor", "Valor", 130),
            ("unidad", "Unidad", 90)
        ):
            self.model_global_tree.heading(column, text=title)
            self.model_global_tree.column(
                column, width=width, anchor="w", stretch=(column == "param")
            )

        global_scroll = ttk.Scrollbar(
            global_group, orient="vertical",
            command=self.model_global_tree.yview
        )
        self.model_global_tree.configure(yscrollcommand=global_scroll.set)

        self.model_global_tree.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
        global_scroll.pack(side="right", fill="y", pady=6)

        # ------------------------- Tabla por estancia --------------------
        room_group = ttk.LabelFrame(frame, text="Por estancia")
        room_group.pack(fill="both", expand=True, padx=8, pady=(4, 8))

        self.model_room_tree = ttk.Treeview(room_group, show="headings")

        room_scroll_y = ttk.Scrollbar(
            room_group, orient="vertical", command=self.model_room_tree.yview
        )
        room_scroll_x = ttk.Scrollbar(
            room_group, orient="horizontal", command=self.model_room_tree.xview
        )

        self.model_room_tree.configure(
            yscrollcommand=room_scroll_y.set,
            xscrollcommand=room_scroll_x.set
        )

        self.model_room_tree.grid(row=0, column=0, sticky="nsew", padx=(6, 0), pady=(6, 0))
        room_scroll_y.grid(row=0, column=1, sticky="ns", pady=(6, 0))
        room_scroll_x.grid(row=1, column=0, sticky="ew", padx=(6, 0), pady=(0, 6))

        room_group.grid_rowconfigure(0, weight=1)
        room_group.grid_columnconfigure(0, weight=1)

        self.model_room_tree.tag_configure(
            "section", background="#e6e6e6", font=("Segoe UI", 8, "bold")
        )
        self.model_room_tree.tag_configure("derived", foreground="#444444")

        self._model_cfg_snapshot = None

    def _model_global_rows(self):
        """
        Filas de la tabla global: (etiqueta, clave, unidad, formato).

        formato: "num1", "num2", "num3", "int", "bool", "text".
        """

        return [
            ("Consigna de temperatura", "target_temperature", "°C", "num1"),
            ("Consigna de humedad relativa", "target_rh", "%", "num1"),
            ("Techo de HR a la temperatura real", "max_rh_actual", "%", "num1"),
            ("Temperatura inicial del aire", "initial_temperature", "°C", "num1"),
            ("Humedad relativa inicial", "initial_rh", "%", "num1"),
            ("Presión atmosférica", "pressure_pa", "Pa", "num0"),
            ("Temperatura del terreno", "ground_temperature", "°C", "num1"),
            ("Absortancia exterior", "exterior_absorptance", "-", "num2"),
            ("Usar aire anexo", "adjacent_air_enabled", "-", "bool"),
            ("Temperatura del aire anexo", "adjacent_air_temperature", "°C", "num1"),
            ("Renovaciones por hora (global)", "air_changes_h", "ren/h", "num2"),
            ("Máximo de renovaciones (control)", "ventilation_max_ach", "ren/h", "num2"),
            ("Referencia horaria solar", "solar_hour_reference", "-", "text"),
            ("Factor solar por defecto", "solar_factor", "-", "num2"),
            ("Sombreado por defecto", "solar_shading_factor", "-", "num2"),
            ("Fracción acristalada", "solar_glazing_area_factor", "-", "num2"),
            ("Amortiguamiento higroscópico global", "hygroscopic_buffer_factor", "-", "num2"),
            ("Acoplamiento aire-masa global", "internal_coupling_w_m2k", "W/m²K", "num1"),
            ("Fracción solar a masa global", "solar_mass_fraction", "-", "num2"),
            ("Calor latente dirigido a la masa", "surface_latent_mass_fraction", "-", "num2"),
            ("Calefacción de referencia", "heater_kw", "kW", "num2"),
            ("Tipo de calefacción de referencia", "heating_type", "-", "text"),
            ("COP de la bomba de calor", "heat_pump_cop", "-", "num2"),
            ("Vapor de la combustión", "combustion_moisture_g_kwh", "g/kWh", "num1"),
            ("Deshumidificador de referencia", "dehumidifier_l_day", "l/día", "num1"),
            ("Potencia del deshumidificador", "dehumidifier_power_kw", "kW", "num2"),
            ("Factor de calor del deshumidificador", "dehumidifier_heat_factor", "-", "num2"),
        ]

    def _model_room_rows(self):
        """
        Filas de la tabla por estancia.

        Cada entrada es (sección, etiqueta, unidad, función, formato, derivado).
        La función recibe (estancia, configuración) y devuelve el valor ya
        resuelto. Los valores derivados se marcan para distinguirlos de los
        datos de entrada.
        """

        def own_or_global(room, config, key, default):
            value = room.get_param(config, key, default)
            origin = "propio" if room.get(key) not in (None, "") else "global"
            return "%s (%s)" % (self._format(value, 2), origin)

        return [
            ("Geometría", "Superficie en planta", "m²",
             lambda r, c: float(r.get("floor_area", 0.0)), "num2", False),
            ("Geometría", "Altura libre", "m",
             lambda r, c: float(r.get("height", 0.0)), "num2", False),
            ("Geometría", "Volumen", "m³",
             lambda r, c: r.volume(), "num2", True),

            ("Envolvente", "Área de muros exteriores", "m²",
             lambda r, c: r.envelope_breakdown()["wall_area_m2"], "num2", False),
            ("Envolvente", "U media de muros", "W/m²K",
             lambda r, c: r.envelope_breakdown()["wall_u_w_m2k"], "num3", True),
            ("Envolvente", "UA de muros", "W/K",
             lambda r, c: r.envelope_breakdown()["wall_ua_w_k"], "num2", True),
            ("Envolvente", "Área de ventanas", "m²",
             lambda r, c: r.envelope_breakdown()["window_area_m2"], "num2", False),
            ("Envolvente", "U de ventanas", "W/m²K",
             lambda r, c: r.envelope_breakdown()["window_u_w_m2k"], "num3", False),
            ("Envolvente", "UA de ventanas", "W/K",
             lambda r, c: r.envelope_breakdown()["window_ua_w_k"], "num2", True),
            ("Envolvente", "Área de solera", "m²",
             lambda r, c: r.envelope_breakdown()["floor_ground_area_m2"], "num2", True),
            ("Envolvente", "U de solera", "W/m²K",
             lambda r, c: r.envelope_breakdown()["floor_ground_u_w_m2k"], "num3", False),
            ("Envolvente", "UA de solera", "W/K",
             lambda r, c: r.envelope_breakdown()["floor_ground_ua_w_k"], "num2", True),
            ("Envolvente", "Área de forjado expuesto", "m²",
             lambda r, c: r.envelope_breakdown()["floor_exposed_area_m2"], "num2", True),
            ("Envolvente", "U de forjado expuesto", "W/m²K",
             lambda r, c: r.envelope_breakdown()["floor_exposed_u_w_m2k"], "num3", False),
            ("Envolvente", "UA de forjado expuesto", "W/K",
             lambda r, c: r.envelope_breakdown()["floor_exposed_ua_w_k"], "num2", True),
            ("Envolvente", "Área de techo", "m²",
             lambda r, c: r.envelope_breakdown()["roof_area_m2"], "num2", True),
            ("Envolvente", "U de techo", "W/m²K",
             lambda r, c: r.envelope_breakdown()["roof_u_w_m2k"], "num3", False),
            ("Envolvente", "UA de techo", "W/K",
             lambda r, c: r.envelope_breakdown()["roof_ua_w_k"], "num2", True),
            ("Envolvente", "UA total de la envolvente", "W/K",
             lambda r, c: r.envelope_breakdown()["total_ua_w_k"], "num2", True),

            ("Suelo", "Suelo en contacto con el terreno", "-",
             lambda r, c: bool(r.get("floor_against_ground", True)), "bool", False),
            ("Suelo", "Origen de la U de solera", "-",
             lambda r, c: "propia" if r.get("floor_ground_u") not in (None, "")
             else "hereda la U del suelo expuesto", "text", False),
            ("Suelo", "Ventanas abiertas", "-",
             lambda r, c: bool(r.get("windows_open", False)), "bool", False),

            ("Aire", "Renovaciones de referencia", "ren/h",
             lambda r, c: float(r.get_param(c, "air_changes_h", 0.0)), "num2", False),
            ("Aire", "Modo de ventilación", "-",
             lambda r, c: str(r.get("window_ventilation_mode", "single_sided")), "text", False),
            ("Aire", "Apertura de la ventana", "-",
             lambda r, c: float(r.get("window_open_ratio", 0.0)), "num2", False),
            ("Aire", "Coeficiente de descarga", "-",
             lambda r, c: float(r.get("window_discharge_coefficient", 0.0)), "num2", False),
            ("Aire", "Altura de hoja abierta", "m",
             lambda r, c: float(r.get("window_open_height", 0.0)), "num2", False),
            ("Aire", "Caudal fijo de ventana", "m³/h",
             lambda r, c: r.get("window_airflow_m3_h"), "text", False),

            ("Masa e higro", "Inercia térmica", "J/m²K",
             lambda r, c: float(r.get_param(c, "thermal_mass_j_m2k", 0.0)), "num0", False),
            ("Masa e higro", "Capacidad total", "MJ/K",
             lambda r, c: r.total_capacity() / 1e6, "num3", True),
            ("Masa e higro", "Amortiguamiento higroscópico", "-",
             lambda r, c: own_or_global(r, c, "hygroscopic_buffer_factor", 2.5), "text", True),
            ("Masa e higro", "Acoplamiento aire-masa", "W/m²K",
             lambda r, c: own_or_global(r, c, "internal_coupling_w_m2k", 8.0), "text", True),
            ("Masa e higro", "Fracción solar a masa", "-",
             lambda r, c: own_or_global(r, c, "solar_mass_fraction", 0.6), "text", True),

            ("Ocupación y equipos", "Personas", "-",
             lambda r, c: float(r.get_param(c, "people", 0.0)), "num0", False),
            ("Ocupación y equipos", "Ganancia interna", "W",
             lambda r, c: float(r.get_param(c, "internal_gain_w", 0.0)), "num0", False),
            ("Ocupación y equipos", "Calefacción activa", "-",
             lambda r, c: bool(r.get("heater_enabled", False)), "bool", False),
            ("Ocupación y equipos", "Potencia de calefacción", "kW",
             lambda r, c: float(r.get_param(c, "heater_kw", 0.0)), "num2", False),
            ("Ocupación y equipos", "Tipo de calefacción", "-",
             lambda r, c: str(r.get_param(c, "heating_type", "butane")), "text", False),
            ("Ocupación y equipos", "Deshumidificador activo", "-",
             lambda r, c: bool(r.get("dehumidifier_enabled", False)), "bool", False),
            ("Ocupación y equipos", "Capacidad del deshumidificador", "l/día",
             lambda r, c: float(r.get_param(c, "dehumidifier_l_day", 0.0)), "num1", False),
            ("Ocupación y equipos", "Potencia del deshumidificador", "kW",
             lambda r, c: float(r.get_param(c, "dehumidifier_power_kw", 0.0)), "num2", False),
        ]

    def _format_model_value(self, value, fmt):
        if fmt == "bool":
            return "Sí" if bool(value) else "No"
        if fmt == "text":
            return "" if value in (None, "") else str(value)
        if value in (None, ""):
            return ""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if fmt == "num0":
            return "%.0f" % number
        if fmt == "num1":
            return "%.1f" % number
        if fmt == "num3":
            return "%.3f" % number
        return "%.2f" % number

    def _refresh_model_data(self):
        """
        Reconstruye las dos tablas con la configuración actual.

        No lanza la simulación: solo resuelve los valores de entrada y los
        derivados geométricos. Es rápido y se puede llamar en cada cambio.
        """

        if not hasattr(self, "model_global_tree"):
            return

        cfg = self.cfg
        # Room envuelve el diccionario sin copiarlo: los métodos de cálculo
        # (volume, envelope_breakdown, total_capacity) viven en la clase del
        # motor y así la tabla usa exactamente las mismas cuentas.
        rooms = [Room(room) for room in cfg.get("rooms", [])]

        # ------------------------- Globales ------------------------------
        for item in self.model_global_tree.get_children():
            self.model_global_tree.delete(item)

        for label, key, unit, fmt in self._model_global_rows():
            value = cfg.get(key)
            self.model_global_tree.insert(
                "", "end",
                values=(label, self._format_model_value(value, fmt), unit)
            )

        # ------------------------- Por estancia -------------------------
        tree = self.model_room_tree
        for item in tree.get_children():
            tree.delete(item)

        names = [str(room.get("name", "?")) for room in rooms]
        columns = ["param", "unidad"] + ["room_%d" % i for i in range(len(rooms))]
        tree.configure(columns=columns)

        tree.heading("param", text="Parámetro")
        tree.column("param", width=260, anchor="w", stretch=False)
        tree.heading("unidad", text="Unidad")
        tree.column("unidad", width=70, anchor="w", stretch=False)

        for index, name in enumerate(names):
            column = "room_%d" % index
            tree.heading(column, text=name)
            tree.column(column, width=120, anchor="e", stretch=True)

        current_section = None

        for section, label, unit, getter, fmt, derived in self._model_room_rows():

            if section != current_section:
                current_section = section
                tree.insert(
                    "", "end",
                    values=[section] + [""] * (len(columns) - 1),
                    tags=("section",)
                )

            values = [label, unit]

            for room in rooms:
                try:
                    raw = getter(room, cfg)
                except Exception as error:  # una fila rota no debe tumbar la tabla
                    values.append("error: %s" % error)
                    continue
                values.append(self._format_model_value(raw, fmt))

            tree.insert(
                "", "end",
                values=values,
                tags=("derived",) if derived else ()
            )

    def _model_table_payload(self):
        """
        Devuelve la tabla como lista de filas, para exportarla.

        Primero los parámetros globales (una fila por parámetro) y después la
        tabla por estancia con una columna por estancia. Es el mismo contenido
        que se ve en pantalla, sin formato de presentación.
        """

        cfg = self.cfg
        rooms = [Room(room) for room in cfg.get("rooms", [])]
        names = [str(room.get("name", "?")) for room in rooms]

        header = ["bloque", "parametro", "unidad"] + names
        rows = [header]

        for label, key, unit, fmt in self._model_global_rows():
            rows.append([
                "global", label, unit,
                self._format_model_value(cfg.get(key), fmt)
            ] + [""] * max(0, len(names) - 1))

        for section, label, unit, getter, fmt, _derived in self._model_room_rows():
            row = [section, label, unit]
            for room in rooms:
                try:
                    row.append(self._format_model_value(getter(room, cfg), fmt))
                except Exception as error:
                    row.append("error: %s" % error)
            rows.append(row)

        return rows

    def _export_model_table(self):
        """Guarda la tabla de datos del modelo en un CSV."""

        path = filedialog.asksaveasfilename(
            title="Exportar datos del modelo",
            defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile="datos_modelo.csv"
        )

        if not path:
            return

        try:
            with open(path, "w", encoding="utf-8-sig", newline="") as handle:
                writer = csv.writer(handle, delimiter=";")
                writer.writerows(self._model_table_payload())
        except OSError as error:
            messagebox.showerror("Exportar", "No se pudo escribir el fichero: %s" % error)
            return

        messagebox.showinfo("Exportar", "Tabla guardada en:\n%s" % path)

    def _export_effective_config(self):
        """
        Guarda un JSON con la configuración y los valores derivados.

        La configuración es la que se está usando en memoria; los derivados
        permiten comparar dos versiones sin necesidad de simular.
        """

        path = filedialog.asksaveasfilename(
            title="Exportar configuración efectiva",
            defaultextension=".json",
            filetypes=[("JSON", "*.json")],
            initialfile="configuracion_efectiva.json"
        )

        if not path:
            return

        cfg = copy.deepcopy(self.cfg)

        derived = {}
        for room in [Room(item) for item in cfg.get("rooms", [])]:
            name = str(room.get("name", "?"))
            try:
                breakdown = dict(room.envelope_breakdown())
            except Exception as error:
                derived[name] = {"error": str(error)}
                continue
            breakdown["volume_m3"] = room.volume()
            breakdown["capacity_mj_k"] = room.total_capacity() / 1e6
            derived[name] = breakdown

        payload = {
            "configuracion": cfg,
            "derivados": derived
        }

        try:
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=False, indent=2)
        except OSError as error:
            messagebox.showerror("Exportar", "No se pudo escribir el fichero: %s" % error)
            return

        messagebox.showinfo("Exportar", "Configuración guardada en:\n%s" % path)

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

            # La descarga puede aportar zona horaria y fecha: se sincronizan
            # todos los controles generales, no solo la fecha.
            self._sync_general_vars()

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
                "solar_date",
                "solar_hour_reference"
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

            elif key == "adjacent_air_temperature":
                # Un campo vacío no debe romper la simulación cuando el aire
                # anexo está desactivado: se conserva el último valor válido.
                if value:
                    self.cfg[key] = self._to_float(value)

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

        # Duración y paso se guardan con la configuración para que el fichero
        # reproduzca exactamente la simulación que se ve en pantalla.
        if hasattr(self, "hours_var"):
            self.cfg["simulation_hours"] = self._sim_hours()

        if hasattr(self, "substep_var"):
            self.cfg["substep_minutes"] = self._sim_substep()

        if self.cfg != before:
            self._invalidate_simulation()

        # Convención horaria 0-23 con hora final inclusiva. La hora 23 abarca
        # de 23:00 a 23:59:59, así que el día completo es 0-23: no existe la
        # hora 24. Si el inicio es mayor que el fin, el horario cruza la
        # medianoche; si coinciden, la ocupación dura una sola hora.
        start_hour = self._to_int(self.cfg["occupancy_start"])
        end_hour = self._to_int(self.cfg["occupancy_end"])

        for label, hour_value in (
            ("inicio", start_hour),
            ("fin", end_hour),
        ):
            if not 0 <= hour_value <= 23:
                raise ValueError(
                    "La hora de %s de ocupación debe estar entre 0 y 23 "
                    "(la hora 23 incluye hasta las 23:59:59; no se usa la hora 24)."
                    % label
                )

        if self.cfg["solar_date"]:
            date.fromisoformat(
                str(self.cfg["solar_date"])[:10]
            )

    # -----------------------------------------------------------------------
    # SIMULACION
    # -----------------------------------------------------------------------

    def _run(self):
        """
        Lanza la simulación en un hilo de trabajo.

        El cálculo no bloquea la interfaz: la ventana sigue respondiendo,
        se muestra el estado de avance y el hilo de trabajo deja el resultado
        en una cola. El hilo principal la consulta con after() y es el único
        que toca los widgets de Tkinter.
        """

        if getattr(self, "_simulation_thread", None) is not None:
            messagebox.showinfo(
                "Simulación en curso",
                "Ya hay una simulación ejecutándose."
            )
            return

        try:
            self._collect_main_fields()
            validate_config(self.cfg)
            hours = self._sim_hours()
            substep = self._sim_substep()
        except Exception as exc:
            messagebox.showerror("Error de simulación", str(exc))
            return

        self.btn_simulate.configure(
            text="Calculando %d h..." % hours,
            state="disabled",
            bg="#6b7280",
            activebackground="#4b5563"
        )

        # El hilo de trabajo no toca Tkinter: deposita el resultado en una
        # cola y el hilo principal la consulta con after(). Programar after()
        # desde el hilo de trabajo provoca "main thread is not in main loop"
        # en algunas plataformas (entre ellas Android).
        self._simulation_queue = queue.Queue()

        def worker():
            try:
                result = self._compute_simulation(hours, substep)
            except Exception as exc:  # se informa en el hilo principal
                self._simulation_queue.put((None, exc))
                return
            self._simulation_queue.put((result, None))

        self._simulation_thread = threading.Thread(
            target=worker,
            name="simulacion",
            daemon=True
        )
        self._simulation_thread.start()

        try:
            self.root.after(100, self._poll_simulation_queue)
        except tk.TclError:
            pass

    def _poll_simulation_queue(self):
        """Recoge en el hilo principal el resultado del cálculo en curso."""

        queue_obj = getattr(self, "_simulation_queue", None)

        if queue_obj is not None:
            try:
                result, error = queue_obj.get_nowait()
            except queue.Empty:
                if getattr(self, "_simulation_thread", None) is None:
                    return

                if self._simulation_thread.is_alive():
                    try:
                        self.root.after(100, self._poll_simulation_queue)
                    except tk.TclError:
                        pass
                    return

                error = RuntimeError(
                    "El cálculo terminó sin devolver resultados."
                )
                result = None
            else:
                self._simulation_queue = None
                self._finish_simulation(result, error)
                return

        self._simulation_queue = None
        self._finish_simulation(None, error)

    def _reset_simulation_button(self):
        """
        Devuelve el botón de cálculo a su estado normal.

        Se usa cuando el cálculo termina, tanto si produce resultados como si
        falla: antes, un error al presentar los resultados dejaba el botón con
        el texto "Calculando N h...", de modo que parecía seguir en marcha.
        """

        if not hasattr(self, "btn_simulate"):
            return

        self.btn_simulate.configure(
            state="normal",
            text=self._btn_text(),
            bg="#2e7d32",
            activebackground="#1b5e20"
        )

    def _finish_simulation(self, result, error):
        """Cierra el hilo de cálculo y presenta los resultados (hilo principal)."""

        self._simulation_thread = None
        self._reset_simulation_button()

        if error is None and result is None:
            error = RuntimeError(
                "El cálculo terminó sin resultados ni mensaje de error."
            )

        if error is not None:
            LOGGER.error("Fallo durante la simulación: %s", error)
            messagebox.showerror("Error de simulación", str(error))
            return

        # El resultado completo se guarda aquí: antes solo se presentaba, de
        # modo que la vista seleccionada quedaba vacía y la presentación
        # fallaba con un objeto None.
        self.full_simulation = result

        try:
            self._select_view()
            self._show_results(self.last_simulation)
            self._plot(self.last_simulation)
        except Exception as exc:
            LOGGER.exception("Fallo al presentar los resultados")
            messagebox.showerror("Error al mostrar resultados", str(exc))
            return
        finally:
            self._reset_simulation_button()

        self._mark_simulation_clean()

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
                text=self._btn_text() + " (pendiente)*",
                bg="#d97706",
                activebackground="#b45309"
            )

    def _compute_simulation(self, hours, substep_minutes):
        """
        Ejecuta el motor y devuelve la simulación completa.

        No modifica ningún widget, de modo que puede llamarse desde un hilo
        de trabajo. Solo lee self.cfg y self.observations.
        """

        import time

        t_start = time.perf_counter()

        if getattr(self, "observations", None):
            simulation = simulate_with_assimilation(
                self.cfg,
                observations=self.observations,
                selected_room=None,
                hours=hours,
                substep_minutes=substep_minutes,
                auto_calibrate=True
            )
            if simulation.get("calibrated_config"):
                self.cfg = simulation["calibrated_config"]
        else:
            simulation = simulate(
                self.cfg,
                selected_room=None,
                hours=hours,
                substep_minutes=substep_minutes
            )

        elapsed = time.perf_counter() - t_start

        LOGGER.info(
            "Simulación de %d h con subpaso de %g min completada en %.3f s",
            hours,
            substep_minutes,
            elapsed
        )

        print("Simulación: {:.3f} s".format(elapsed))

        self._simulation_cache_signature = self.simulation_signature(
            self.cfg,
            hours=hours,
            substep_minutes=substep_minutes
        )

        return simulation

    def _select_view(self):
        """Selecciona la vista (vivienda completa o una estancia) a presentar."""

        choice = self.room_choice.get()
        self.last_simulation = select_simulation_view(
            self.full_simulation,
            None if choice == "TODA LA VIVIENDA" else choice
        )
        return self.last_simulation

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

        hours = self._sim_hours()
        substep = self._sim_substep()

        current_signature = self.simulation_signature(
            self.cfg, hours=hours, substep_minutes=substep
        )

        need_calc = (
            self.full_simulation is None
            or (
                force_recalculate
                and (
                    not self._simulation_valid
                    or current_signature != self._simulation_cache_signature
                )
            )
        )

        # Siempre simula la vivienda completa.
        if need_calc:
            self.full_simulation = self._compute_simulation(hours, substep)
            self._mark_simulation_clean()

        self._select_view()
        return True

    def _mark_simulation_clean(self):
        self._simulation_valid = True
        if hasattr(self, "btn_simulate"):
            self.btn_simulate.configure(
                text=self._btn_text(),
                state="normal",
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

    def simulation_signature(self, config, hours=24, substep_minutes=5):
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

    # -----------------------------------------------------------------------
    # PRESENTACION DE RESULTADOS
    # -----------------------------------------------------------------------

    def _show_results(self, sim):
        sim = sim or {}
        rows = sim.get("results", [])

        if not rows:
            self.summary.delete("1.0", "end")
            self.summary.insert(
                "end",
                "La simulación no ha generado resultados."
            )
            return

        mean_t = sum(x.get("tin_avg", x["tin"]) for x in rows) / len(rows)
        mean_rh = sum(x.get("rh_avg", x["rh"]) for x in rows) / len(rows)
        mean_wet_bulb = sum(
            row.get("wet_bulb_c", row.get("tin", 0.0))
            for row in rows
        ) / len(rows)
        mean_t_mass = sum(x.get("mass_temperature_avg", x.get("mass_temperature", x["tin"])) for x in rows) / len(rows)
        glass_cond_kg = sum(x.get("glass_condensate_kg", 0.0) for x in rows)

        # Horas con riesgo (margen superficie-rocío <= 0) y horas con
        # condensado real (masa medida). Son conceptos distintos.
        risk_h = sum(
            1 for x in rows
            if x.get("condensation_risk", False)
        )
        cond_h = sum(
            1 for x in rows
            if x.get("condensate_kg", 0.0) > 0.0
        )
        worst_margin = min(
            (
                float(x["surface_dewpoint_margin_min"])
                for x in rows
                if x.get("surface_dewpoint_margin_min") is not None
            ),
            default=None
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
            "Horas con riesgo de condensación superficial: %d | "
            "Horas con condensado: %d\n" %
            (risk_h, cond_h) +
            "Margen mínimo superficie-rocío: %s\n" %
            ("sin datos" if worst_margin is None else "%.2f °C" % worst_margin) +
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

        # Encabezado y filas comparten los mismos anchos para que las columnas
        # queden alineadas en el panel de resultados.
        row_format = (
            "%-16s %5.1f  %9.1f %10.1f  %6.1f  %5.1f  %6.1f  "
            "%9.1f  %4.0f  %4.0f  %4.0f  %5.3f  %6s %6s %7s %7s\n"
        )
        header_format = (
            "%-16s %5s  %9s %10s  %6s  %5s  %6s  %9s  %4s  %4s  %4s  "
            "%5s  %6s %6s %7s %7s\n"
        )

        txt += header_format % (
            "Hora local", "T ext", "T aire", "T masa", "HR med", "TBH",
            "Rocío", "T sup.mín", "Vent", "Desh", "Cal", "Cond.",
            "T pred", "T med", "HR pred", "HR med"
        )

        for row in rows:
            if row.get("weather_hour") is not None:
                hour_label = "%02d:00" % (int(row.get("weather_hour")) % 24)
            elif row.get("hour") is not None:
                hour_label = "%02d:00" % (int(row.get("hour")) % 24)
            else:
                hour_label = "--"
            txt += row_format % (
                hour_label,
                row.get("tout", 0),
                row.get("tin_avg", row.get("tin", 0)),
                row.get("mass_temperature_avg", row.get("mass_temperature", row.get("tin", 0))),
                row.get("rh_avg", row.get("rh", 0)),
                row.get("wet_bulb_c", 0),
                row.get("dew", 0),
                row.get("surface", 0),
                row.get("vent_min", 0),
                row.get("dehum_min", 0),
                row.get("heat_min", 0),
                row.get("condensate_kg", 0),
                "--" if row.get("tin_pred") is None else "%.1f" % row.get("tin_pred"),
                "--" if row.get("tin_meas") is None else "%.1f" % row.get("tin_meas"),
                "--" if row.get("rh_pred") is None else "%.1f" % row.get("rh_pred"),
                "--" if row.get("rh_meas") is None else "%.1f" % row.get("rh_meas")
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
        """
        Genera las gráficas horarias de temperatura, humedad y actividad
        de los equipos, permitiendo ocultar o mostrar series desde la leyenda.

        Las posiciones del eje X son siempre numéricas. Las horas y fechas
        se utilizan exclusivamente como etiquetas visuales.
        """

        import math

        # Eliminar los gráficos anteriores.
        for child in self.plot_frame.winfo_children():
            child.destroy()

        try:
            import matplotlib

            # Seleccionar el backend gráfico de Tkinter.
            matplotlib.use("TkAgg")

            from matplotlib.figure import Figure
            from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

            rows = (sim or {}).get("results", [])

            if not rows:
                ttk.Label(
                    self.plot_frame,
                    text="No hay resultados disponibles para representar."
                ).pack(padx=10, pady=10)

                return

            # ----------------------------------------------------------
            # 1. PREPARACIÓN DE LOS EJES
            # ----------------------------------------------------------

            # Posiciones numéricas: 0, 1, 2, ..., n-1.
            # Nunca se realizan operaciones aritméticas sobre las etiquetas.
            x = list(range(len(rows)))

            # Etiquetas horarias independientes de las posiciones.
            x_labels = []

            day_label = None

            for i, row in enumerate(rows):

                # En el eje X solo se muestra la hora. La fecha, si existe,
                # se utiliza en el título del gráfico.
                stamp = row.get("time")

                if stamp and day_label is None:
                    day_label = str(stamp).replace("T", " ")[:10]

                if row.get("weather_hour") is not None:
                    hour_value = int(row["weather_hour"])

                elif row.get("hour") is not None:
                    hour_value = int(row["hour"])

                elif stamp:
                    try:
                        hour_value = int(str(stamp)[11:13])

                    except (TypeError, ValueError):
                        hour_value = i

                else:
                    hour_value = i

                x_labels.append("%02d:00" % (hour_value % 24))

            # Conversión segura de valores numéricos.
            # Evita que un None o un texto accidental interrumpa el gráfico.
            def numeric_value(row, *keys):

                for key in keys:

                    value = row.get(key)

                    if value is None:
                        continue

                    try:
                        result = float(value)

                        if math.isfinite(result):
                            return result

                    except (TypeError, ValueError):
                        continue

                return 0.0

            # ----------------------------------------------------------
            # 2. FIGURA Y EJE PRINCIPAL
            # ----------------------------------------------------------

            fig = Figure(
                figsize=(8.6, 4.4),
                dpi=90
            )

            fig.subplots_adjust(
                bottom=0.34,
                top=0.90,
                left=0.09,
                right=0.90
            )

            ax = fig.add_subplot(111)
            self._last_figure = fig

            # ----------------------------------------------------------
            # 3. TEMPERATURAS
            # ----------------------------------------------------------

            l_tin, = ax.plot(
                x,
                [
                    numeric_value(r, "tin_avg", "tin")
                    for r in rows
                ],
                label="T aire media",
                linewidth=1.6
            )

            l_tmass, = ax.plot(
                x,
                [
                    numeric_value(
                        r,
                        "mass_temperature_avg",
                        "mass_temperature",
                        "tin"
                    )
                    for r in rows
                ],
                linestyle="-.",
                label="T masa media"
            )

            l_tout, = ax.plot(
                x,
                [
                    numeric_value(r, "tout")
                    for r in rows
                ],
                label="T ext"
            )

            l_dew, = ax.plot(
                x,
                [
                    numeric_value(r, "dew")
                    for r in rows
                ],
                label="Rocío"
            )

            l_tbh, = ax.plot(
                x,
                [
                    numeric_value(r, "wet_bulb_c")
                    for r in rows
                ],
                label="TBH"
            )

            l_surf, = ax.plot(
                x,
                [
                    numeric_value(r, "surface")
                    for r in rows
                ],
                label="T superf. mín."
            )

            ax.set_ylabel(
                "Temperatura (°C)",
                fontsize=8
            )

            ax.set_xlabel(
                "Hora",
                fontsize=8
            )

            chart_title = "Temperatura y humedad previstas"

            if day_label:
                chart_title += " para el día %s" % day_label

            ax.set_title(
                chart_title,
                fontsize=9.5,
                pad=8
            )

            ax.set_xlim(
                -0.5,
                len(rows) - 0.5
            )

            # Evitar que se amontonen las etiquetas en simulaciones largas.
            label_step = max(
                1,
                int(math.ceil(len(rows) / 16.0))
            )

            tick_positions = x[::label_step]

            if x and tick_positions[-1] != x[-1]:
                tick_positions.append(x[-1])

            ax.set_xticks(tick_positions)

            ax.set_xticklabels(
                [x_labels[i] for i in tick_positions],
                rotation=40,
                ha="right",
                fontsize=8
            )

            ax.tick_params(
                axis="y",
                labelsize=8
            )

            ax.grid(
                True,
                alpha=0.4
            )

            # ----------------------------------------------------------
            # 4. EJE SECUNDARIO: HUMEDAD RELATIVA Y ACTIVIDAD
            # ----------------------------------------------------------

            ax_rh = ax.twinx()

            ax_rh.set_ylim(
                0,
                100
            )

            ax_rh.set_ylabel(
                "HR (%) / Actividad",
                fontsize=8
            )

            ax_rh.tick_params(
                axis="y",
                labelsize=8
            )

            l_rh, = ax_rh.plot(
                x,
                [
                    numeric_value(r, "rh_avg", "rh")
                    for r in rows
                ],
                color="#6a1b9a",
                linestyle="--",
                marker="o",
                markersize=2.5,
                label="HR int (%)"
            )

            # ----------------------------------------------------------
            # 5. BARRAS DE ACTIVIDAD DE LOS EQUIPOS
            # ----------------------------------------------------------

            # La actividad se representa proporcionalmente:
            # 60 minutos = 18 puntos porcentuales del eje secundario.
            def activity_height(row, key):

                minutes = numeric_value(row, key)

                minutes = max(
                    0.0,
                    min(60.0, minutes)
                )

                return minutes * 18.0 / 60.0

            heat_h = [
                activity_height(r, "heat_min")
                for r in rows
            ]

            dehum_h = [
                activity_height(r, "dehum_min")
                for r in rows
            ]

            vent_h = [
                activity_height(r, "vent_min")
                for r in rows
            ]

            # Condensación: la altura de la barra es la proporción de agua
            # condensada en esa hora respecto al total del periodo. Si hay
            # condensación, la barra siempre deja una marca visible.
            cond_g = [
                max(0.0, numeric_value(r, "condensate_kg")) * 1000.0
                for r in rows
            ]

            cond_total = sum(cond_g)

            cond_h = []

            for grams in cond_g:

                if grams <= 0.0 or cond_total <= 0.0:
                    cond_h.append(0.0)

                else:
                    proportion = grams / cond_total
                    cond_h.append(max(1.2, 18.0 * proportion))

            bar_width = 0.16

            # Las cuatro series utilizan posiciones numéricas.
            b_heat = ax_rh.bar(
                [pos - 0.27 for pos in x],
                heat_h,
                width=bar_width,
                color="#e53935",
                alpha=0.30,
                label="Calef. (min)"
            )

            b_dehum = ax_rh.bar(
                [pos - 0.09 for pos in x],
                dehum_h,
                width=bar_width,
                color="#1e88e5",
                alpha=0.30,
                label="Deshum. (min)"
            )

            b_vent = ax_rh.bar(
                [pos + 0.09 for pos in x],
                vent_h,
                width=bar_width,
                color="#43a047",
                alpha=0.30,
                label="Ventil. (min)"
            )

            b_cond = ax_rh.bar(
                [pos + 0.27 for pos in x],
                cond_h,
                width=bar_width,
                color="#00838f",
                alpha=0.55,
                label="Condensado (% del total)"
            )

            # ----------------------------------------------------------
            # 6. LEYENDA
            # ----------------------------------------------------------

            artists = [
                l_tin,
                l_tmass,
                l_tout,
                l_dew,
                l_tbh,
                l_surf,
                l_rh,
                b_heat,
                b_dehum,
                b_vent,
                b_cond
            ]

            labels = [
                artist.get_label()
                for artist in artists
            ]

            leg = ax.legend(
                artists,
                labels,
                loc="upper center",
                bbox_to_anchor=(0.5, -0.28),
                ncol=6,
                fontsize=7.5,
                frameon=True,
                handlelength=1.6,
                columnspacing=0.9
            )

            # Compatibilidad entre versiones de Matplotlib.
            legend_handles = getattr(
                leg,
                "legend_handles",
                None
            )

            if legend_handles is None:
                legend_handles = getattr(
                    leg,
                    "legendHandles",
                    []
                )

            # ----------------------------------------------------------
            # 7. INTERACTIVIDAD DE LA LEYENDA
            # ----------------------------------------------------------

            legend_map = {}

            for leg_handle, leg_text, orig_artist in zip(
                legend_handles,
                leg.get_texts(),
                artists
            ):

                leg_handle.set_picker(6)
                leg_text.set_picker(6)

                leg_text.set_bbox(
                    dict(
                        boxstyle="round,pad=0.2",
                        facecolor="#e8f5e9",
                        edgecolor="none"
                    )
                )

                legend_map[leg_handle] = (
                    orig_artist,
                    leg_handle,
                    leg_text
                )

                legend_map[leg_text] = (
                    orig_artist,
                    leg_handle,
                    leg_text
                )

            # ----------------------------------------------------------
            # 7. VALORES AL PASAR EL RATÓN
            # ----------------------------------------------------------

            def series_values(*keys):
                return [numeric_value(r, *keys) for r in rows]

            hover_series = [
                ("T aire", series_values("tin_avg", "tin"), "°C", "#1f77b4"),
                ("T masa", series_values("mass_temperature_avg", "mass_temperature", "tin"), "°C", "#ff7f0e"),
                ("T exterior", series_values("tout"), "°C", "#2ca02c"),
                ("Punto de rocío", series_values("dew"), "°C", "#d62728"),
                ("T bulbo húmedo", series_values("wet_bulb_c"), "°C", "#9467bd"),
                ("T superficial mín.", series_values("surface"), "°C", "#8c564b"),
                ("HR interior", series_values("rh_avg", "rh"), "%", "#6a1b9a"),
            ]

            hover_minutes = {
                "Calefacción": series_values("heat_min"),
                "Deshumidificador": series_values("dehum_min"),
                "Ventilación": series_values("vent_min"),
            }

            annot = ax.annotate(
                "",
                xy=(0, 0),
                xytext=(14, 14),
                textcoords="offset points",
                bbox=dict(
                    boxstyle="round,pad=0.45",
                    facecolor="#fffdf5",
                    edgecolor="#808080",
                    alpha=0.96
                ),
                fontsize=7.5,
                zorder=30,
                annotation_clip=False
            )

            annot.set_visible(False)

            def on_motion(event):

                if event.inaxes not in (ax, ax_rh) or event.xdata is None:
                    if annot.get_visible():
                        annot.set_visible(False)
                        canvas.draw_idle()
                    return

                index = int(round(event.xdata))

                if index < 0 or index >= len(rows):
                    if annot.get_visible():
                        annot.set_visible(False)
                        canvas.draw_idle()
                    return

                lines = ["Hora %s" % x_labels[index]]

                for label, values, unit, _color in hover_series:
                    lines.append("%s: %.1f %s" % (label, values[index], unit))

                for label, values in hover_minutes.items():
                    lines.append("%s: %d min" % (label, int(round(values[index]))))

                grams = cond_g[index]

                if grams > 0.0:
                    share = 100.0 * grams / cond_total if cond_total > 0.0 else 0.0
                    lines.append("Condensado: %.1f g (%.0f %% del total)" % (grams, share))
                else:
                    lines.append("Condensado: 0 g")

                annot.set_text("\n".join(lines))
                annot.xy = (index, event.ydata)

                if not annot.get_visible():
                    annot.set_visible(True)

                canvas.draw_idle()

            # Crear el lienzo Tkinter.
            canvas = FigureCanvasTkAgg(
                fig,
                master=self.plot_frame
            )

            def on_legend_pick(event):

                item = legend_map.get(event.artist)

                if not item:
                    return

                target, legend_handle, legend_text = item

                # Líneas y otros artistas individuales.
                if hasattr(target, "get_visible"):

                    visible = not target.get_visible()

                    target.set_visible(visible)

                # Contenedores de barras.
                else:

                    patches = getattr(
                        target,
                        "patches",
                        []
                    )

                    visible = (
                        not patches[0].get_visible()
                        if patches
                        else True
                    )

                    for patch in patches:
                        patch.set_visible(visible)

                # Actualizar visualmente la leyenda.
                legend_handle.set_alpha(
                    1.0 if visible else 0.25
                )

                legend_text.set_alpha(
                    1.0 if visible else 0.45
                )

                legend_text.set_bbox(
                    dict(
                        boxstyle="round,pad=0.2",
                        facecolor=(
                            "#e8f5e9"
                            if visible
                            else "#eeeeee"
                        ),
                        edgecolor="none"
                    )
                )

                canvas.draw_idle()

            fig.canvas.mpl_connect(
                "pick_event",
                on_legend_pick
            )

            fig.canvas.mpl_connect(
                "motion_notify_event",
                on_motion
            )

            canvas.draw()

            canvas.get_tk_widget().pack(
                fill="both",
                expand=True
            )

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
            self._current_room_index = 0

            self._adopt_config(load_config(path))

            validate_config(self.cfg)

            self.observations = []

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

        sim = self.last_simulation
        selected = sim.get("selected_room")
        rooms = sim.get("rooms") or {}

        if selected and rooms:
            # Vista de una estancia: se exporta esa estancia.
            export_rows = []
            for row in sim.get("results", []):
                item = {"estancia": str(selected)}
                item.update(row)
                export_rows.append(item)
            initial_name = "resultados_%s.csv" % self._safe_filename(selected)

        elif rooms:
            # Vista de toda la vivienda: una fila por estancia y hora, con la
            # estancia identificada. Antes se exportaba solo la vista agregada
            # y era imposible saber a qué estancia pertenecía cada fila.
            export_rows = []
            for room_name in sim.get("room_order") or list(rooms.keys()):
                for row in rooms.get(room_name, []):
                    item = {"estancia": str(room_name)}
                    item.update(row)
                    export_rows.append(item)
            initial_name = "resultados_vivienda_todas_las_estancias.csv"

        else:
            export_rows = []
            for row in sim.get("results", []):
                item = {"estancia": "VIVIENDA"}
                item.update(row)
                export_rows.append(item)
            initial_name = "resultados_vivienda.csv"

        path = filedialog.asksaveasfilename(
            defaultextension=".csv",
            filetypes=[
                ("CSV", "*.csv")
            ],
            initialfile=initial_name
        )

        if not path:
            return

        try:
            import csv

            if not export_rows:
                raise ValueError(
                    "No hay resultados que exportar."
                )

            fieldnames = ["estancia"]

            for row in export_rows:
                for key in row.keys():
                    if key not in fieldnames:
                        fieldnames.append(key)

            with open(
                path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as f:

                writer = csv.DictWriter(
                    f,
                    fieldnames=fieldnames,
                    delimiter=";",
                    extrasaction="ignore"
                )

                writer.writeheader()
                writer.writerows(export_rows)

            messagebox.showinfo(
                "Exportar",
                "Resultados exportados correctamente."
            )

        except Exception as exc:
            messagebox.showerror(
                "Exportación",
                str(exc)
            )

    @staticmethod
    def _safe_filename(name):
        """Nombre de fichero seguro a partir del nombre de la estancia."""
        text = str(name).strip() or "estancia"
        for char in '\\/:*?"<>| ':
            text = text.replace(char, "_")
        return text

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
                hours=self._sim_hours(),
                substep_minutes=self._sim_substep(),
                auto_calibrate=True
            )

            self.cfg = normalize_config(sim_res["calibrated_config"])
            self.full_simulation = sim_res
            self._simulation_cache_signature = self.simulation_signature(
                self.cfg,
                hours=self._sim_hours(),
                substep_minutes=self._sim_substep()
            )
            self._simulation_valid = True
            self._mark_simulation_clean()
            self._sync_general_vars()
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

def configure_logging():
    """
    Registro en consola y en un fichero dentro del perfil del usuario.

    El fichero evita escribir en el directorio de trabajo: así la aplicación
    funciona aunque se ejecute desde una carpeta sin permisos de escritura.
    """

    log_dir = os.path.join(os.path.expanduser("~"), ".simulador_2n")
    handlers = [logging.StreamHandler()]

    try:
        os.makedirs(log_dir, exist_ok=True)
        handlers.append(
            logging.FileHandler(
                os.path.join(log_dir, "simulador.log"),
                encoding="utf-8"
            )
        )
    except OSError as exc:
        handlers[0].stream.write(
            "No se pudo abrir el registro en fichero (%s).\n" % exc
        )

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True
    )

    return log_dir


def main():
    log_dir = configure_logging()
    LOGGER.info("Inicio del simulador (registro en %s)", log_dir)

    root = tk.Tk()
    App(root)

    try:
        root.mainloop()
    finally:
        LOGGER.info("Cierre del simulador")

if __name__ == "__main__":
    main()
