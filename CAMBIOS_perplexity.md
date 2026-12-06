# Cambios de la rama perplexity

Revisión de `engine_9.py` y `app_tk_9.py` con la convención horaria 0-23 y las
propuestas del informe de revisión de la versión 9. La rama parte de `main` y
no toca ninguna otra rama.

## Convención horaria 0-23

- `occupancy_hours(start, end)` es la única fuente de verdad: la hora final es
  inclusiva, `start == end` ocupa una hora y `start > end` cruza la medianoche.
  El día completo es 0-23, nunca 0-24.
- `migrate_config` convierte `occupancy_end = 24` en 23, que significa lo mismo
  en la convención actual (la hora 23 abarca hasta las 23:59:59).
- `normalize_config` acota cualquier hora fuera de 0-23 y `validate_config`
  rechaza la hora 24 explicando el motivo.
- La interfaz muestra y valida el mismo rango 0-23 en los campos de inicio y fin
  de ocupación, y el CSV de observaciones acepta `24` reinterpretándolo como 0.

## Motor

- `normalize_config`, `normalize_room` y `migrate_config` centralizan el esquema:
  conversión de tipos, coma decimal, `window_opening_area_m2 -> window_open_ratio`
  y eliminación de `wind_factor`.
- Validación ampliada: rangos de consigna, absortancia, albedo, fracciones
  solares, buffer higroscópico, latitud, longitud, altitud, zona horaria IANA,
  grupos de muro, tipo de conexión, geometría de la conexión, coeficiente de
  descarga, transmitancia del tabique y modo de ventilación de ventana.
- `occupancy_hours` sustituye las comparaciones ad hoc en `Room.occupancy`.
- Posición solar con caché (`lru_cache`), resolución de zona horaria por nombre
  IANA, desfase o perfil meteorológico, y registro de errores en lugar de
  silenciarlos.
- Envolvente y condensación superficial calculadas una vez por subpaso y
  reutilizadas; el aire interior usa la misma masa efectiva de humedad que la
  condensación superficial y el balance (antes cada consumidor usaba una masa
  distinta).
- Butano con y sin conducto: `heater_efficiency` y `heater_butane_kg` aplican
  0,90 de rendimiento cuando la caldera es estanca.
- `build_weather_timeline` repite el perfil diario avanzando la fecha, de modo
  que una simulación de 48 h o 168 h ya no repite el día 1.
- `set_wall_u_equivalent` asigna la U objetivo a los grupos sin U activa y lanza
  error si no hay superficie de muro, en lugar de informar de un cambio sin
  efecto.
- Agregados globales nuevos: `surface_dewpoint_margin_min`, `glass_temperature`
  y `condensation_risk`, separados de `condensation`.
- Código muerto eliminado (`H_FG`, `enthalpy_kj_kg`, `total_ua`,
  `exact_thermal_step`, reimportaciones) y docstrings corregidos.

## Interfaz

- Imports explícitos desde `engine_9` en lugar de `import *`; los presets viven
  en el motor.
- Duración (1-168 h) y paso de integración configurables, con simulación en
  hilo aparte: la ventana no se bloquea y el botón indica el progreso.
- `_adopt_config` sincroniza todos los controles al cargar un JSON, al descargar
  el perfil exterior y al calibrar; antes la pantalla seguía mostrando los
  valores antiguos.
- Estancias nuevas con todos los campos de ventana y conexiones que conservan
  geometría, coeficiente de descarga y transmitancia del tabique al editarse.
- Perfil exterior: edición que respeta filas en lista o diccionario y conserva
  los campos no editados.
- Resultados: se distinguen las horas con riesgo de condensación de las horas
  con condensado real, se informa del margen mínimo superficie-rocío y la columna
  superficial se etiqueta como mínimo horario.
- Registro en `~/.simulador_2n/simulador.log`, cierre protegido de `mainloop` y
  ventana inicial de 1100x780 con mínimo 760x620.

## Pruebas y herramientas

- `tests/test_engine.py` con 27 pruebas: convención 0-23, migración 24 -> 23,
  normalización, combustible, perfil multidiario, edición de filas
  meteorológicas, validaciones y no mutación de la configuración.
- `pyproject.toml` con configuración de pytest y ruff.
- `ruff check engine_9.py app_tk_9.py tests` sin avisos y `pyflakes` limpio.

## Pendiente, deliberadamente fuera de esta rama

- Dividir el motor en un paquete (`perdterm/`) y añadir tipado estático con mypy.
  Es un cambio estructural que conviene hacer con el código ya estabilizado.
