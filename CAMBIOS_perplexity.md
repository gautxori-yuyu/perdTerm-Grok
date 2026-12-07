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

## Compatibilidad con Python 3.8 y corrección de errores

- El código funciona en Python 3.8 (y por tanto en Windows 7 con ese
  intérprete): `requires-python = ">=3.8"` y `target-version = "py38"` en
  `pyproject.toml`, con el extra `zoneinfo` para instalar `backports.zoneinfo`
  en versiones anteriores a 3.9.
- `parse_iso_datetime` sustituye a `datetime.fromisoformat` en las marcas
  horarias: admite el sufijo `Z`, fracciones de segundo de más de seis dígitos
  y no depende de la versión. `ZoneInfo` se importa con reserva a
  `backports.zoneinfo` y su ausencia genera un aviso, no una excepción.
- El fallo `'NoneType' object has no attribute 'get'` al presentar resultados
  queda corregido: `_finish_simulation` guarda siempre el resultado completo en
  `full_simulation`, `_show_results` y `_plot` toleran un resultado vacío y el
  botón de cálculo vuelve a su estado normal tanto si el cálculo falla como si
  falla la presentación.
- El hilo de cálculo ya no llama a `after()`: deposita el resultado en una cola
  que el hilo principal consulta cada 100 ms. Programar `after()` desde el hilo
  de trabajo provocaba `main thread is not in main loop` en algunas plataformas.
- Los campos enteros del formulario (personas) aceptan valores como `2.0` y se
  muestran sin decimales.

## Interfaz: estancias, tablas y pantallas estrechas

- La pestaña de estancias agrupa los parámetros por conceptos afines:
  identificación y geometría, cerramientos opacos, ventanas y renovaciones de
  aire, masa térmica y acabados, ocupación y ganancias, calefacción,
  deshumidificación, muros por fachada y ventanas por orientación.
- La colocación es responsiva: una columna en Android y en ventanas estrechas,
  dos columnas a partir de 900 px de ancho. Los grupos con tablas (muros y
  ventanas) ocupan siempre el ancho completo.
- Las etiquetas largas se han acortado y los matices (valores vacíos que usan el
  global, solera en terreno) se explican con globos descriptivos.
- La U equivalente de muros se sincroniza con la media ponderada de los paños y,
  si se edita a mano, se reparte entre ellos conservando las superficies
  (`set_wall_u_equivalent`).
- Conexiones y perfil exterior: columnas más estrechas, desplazamiento
  horizontal en conexiones y edición directa de celdas con doble clic, Return
  para confirmar y Escape para cancelar. La tabla valida estancias existentes y
  distintas, tipo de conexión, factores 0-1, caudal no negativo y rangos
  físicos del perfil exterior. Los paneles inferiores se mantienen para añadir
  filas y como alternativa accesible en pantalla táctil.
- El modo de ventilación de ventana (`single_sided` o `cross`) se carga y se
  guarda con la estancia.

## Pruebas y herramientas

- `tests/test_engine.py` con 27 pruebas: convención 0-23, migración 24 -> 23,
  normalización, combustible, perfil multidiario, edición de filas
  meteorológicas, validaciones y no mutación de la configuración.
- `pyproject.toml` con configuración de pytest y ruff.
- `ruff check .` sin avisos (las revisiones antiguas quedan excluidas) y
  `pyflakes` limpio.
- Comprobado en Python 3.14 y en Python 3.8.20: 27 pruebas correctas en ambos,
  simulación de 24 h en 0,4 s y análisis sintáctico con `feature_version=(3, 8)`.

## Pendiente, deliberadamente fuera de esta rama

- Dividir el motor en un paquete (`perdterm/`) y añadir tipado estático con mypy.
  Es un cambio estructural que conviene hacer con el código ya estabilizado.
