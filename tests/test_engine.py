"""
Pruebas de regresión del motor higrotérmico.

Cubren los puntos que más fácilmente se rompen al tocar el código: la
convención horaria 0-23, la migración de configuraciones antiguas, el
rendimiento del butano y la repetición del perfil meteorológico en
simulaciones de varios días.
"""

import copy
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_9 as engine  # noqa: E402


# ---------------------------------------------------------------------------
# Convención horaria 0-23
# ---------------------------------------------------------------------------

def test_occupancy_end_is_inclusive():
    hours = engine.occupancy_hours(8, 23)

    assert len(hours) == 16
    assert min(hours) == 8
    assert max(hours) == 23
    assert 24 not in hours


def test_occupancy_full_day_is_24_hours():
    assert engine.occupancy_hours(0, 23) == set(range(24))


def test_occupancy_single_hour_when_bounds_match():
    assert engine.occupancy_hours(7, 7) == {7}


def test_occupancy_crosses_midnight():
    assert engine.occupancy_hours(22, 2) == {22, 23, 0, 1, 2}


def test_occupancy_rejects_hour_24():
    # La hora 24 no existe: se interpreta como la hora 0, no como un error
    # silencioso que desplace el horario.
    assert engine.occupancy_hours(22, 24) == {22, 23, 0}


def test_occupancy_description_mentions_hours():
    text = engine.occupancy_description(8, 23)

    assert "16 h" in text
    assert "24" not in text.replace("23:59", "")


# ---------------------------------------------------------------------------
# Migración y normalización
# ---------------------------------------------------------------------------

def test_migrate_config_turns_24_into_23():
    raw = {"occupancy_start": 8, "occupancy_end": 24, "rooms": []}

    migrated, changes = engine.migrate_config(raw)

    assert migrated["occupancy_end"] == 23
    assert changes
    # No modifica el diccionario original.
    assert raw["occupancy_end"] == 24


def test_migrate_config_is_idempotent():
    raw = {"occupancy_start": 8, "occupancy_end": 24, "config_version": 1}

    once, _ = engine.migrate_config(raw)
    twice, changes = engine.migrate_config(once)

    assert twice == once
    assert changes == []


def test_migrate_config_converts_opening_area_to_ratio():
    raw = {
        "rooms": [
            {
                "name": "SALON",
                "window_area": 6.0,
                "window_opening_area_m2": 3.0,
                "wind_factor": 1.5,
            }
        ]
    }

    migrated, _ = engine.migrate_config(raw)
    room = migrated["rooms"][0]

    assert room["window_open_ratio"] == pytest.approx(0.5)
    assert "wind_factor" not in room


def test_normalize_config_clamps_occupancy_to_valid_range():
    config = engine.load_config()

    config["occupancy_start"] = -3
    config["occupancy_end"] = 30

    normalized = engine.normalize_config(config)

    assert 0 <= normalized["occupancy_start"] <= 23
    assert 0 <= normalized["occupancy_end"] <= 23


def test_normalize_room_casts_text_numbers():
    room = engine.normalize_room(
        {"name": "PRUEBA", "floor_area": "15,5", "height": 2.6,
         "windows_open": 1}
    )

    assert room["floor_area"] == pytest.approx(15.5)
    assert room["height"] == pytest.approx(2.6)
    assert room["windows_open"] is True


def test_validate_config_rejects_hour_24():
    config = engine.load_config()

    config["occupancy_end"] = 24

    with pytest.raises(ValueError):
        engine.validate_config(config)


def test_validate_config_rejects_out_of_range_latitude():
    config = engine.load_config()
    config["latitude_deg"] = 200.0

    with pytest.raises(ValueError):
        engine.validate_config(config)


def test_validate_config_rejects_unknown_connection_type():
    config = engine.load_config()
    config["connections"] = [
        {"room_a": config["rooms"][0]["name"],
         "room_b": config["rooms"][1]["name"],
         "type": "puerta"}
    ]

    with pytest.raises(ValueError):
        engine.validate_config(config)


def test_validate_config_rejects_window_ratio_above_one():
    config = engine.load_config()
    config["rooms"][0]["window_open_ratio"] = 1.5

    with pytest.raises(ValueError):
        engine.validate_config(config)


def test_validate_config_rejects_unknown_ventilation_mode():
    config = engine.load_config()
    config["rooms"][0]["window_ventilation_mode"] = "lateral"

    with pytest.raises(ValueError):
        engine.validate_config(config)


# ---------------------------------------------------------------------------
# Calefacción y combustible
# ---------------------------------------------------------------------------

def test_flued_butane_needs_more_fuel_than_unflued():
    thermal_kwh = 10.0

    open_kg = engine.heater_butane_kg(thermal_kwh, "butane", flued=False)
    flued_kg = engine.heater_butane_kg(thermal_kwh, "butane", flued=True)

    assert flued_kg > open_kg
    assert open_kg == pytest.approx(thermal_kwh / 12.8)
    assert flued_kg == pytest.approx(thermal_kwh / 0.9 / 12.8)


def test_non_butane_heating_uses_no_fuel():
    assert engine.heater_butane_kg(10.0, "electric", flued=False) == 0.0


# ---------------------------------------------------------------------------
# Perfil meteorológico y simulación
# ---------------------------------------------------------------------------

def test_weather_row_edit_preserves_dict_format():
    row = {
        "hour": 5,
        "temperature": 9.0,
        "rh": 80.0,
        "solar": 0.0,
        "wind_speed_m_s": 1.0,
        "wind_direction_deg": 200.0,
        "dni": None,
        "dhi": None,
        "extra": "se conserva",
    }

    updated = engine.apply_weather_row_edit(
        row, temperature=11.0, rh=70.0
    )

    assert updated["temperature"] == 11.0
    assert updated["rh"] == 70.0
    assert updated["hour"] == 5
    assert updated["extra"] == "se conserva"
    assert row["temperature"] == 9.0


def test_weather_row_edit_preserves_list_format():
    row = [5, 9.0, 80.0, 0.0, 1.0, 200.0, None, None]

    updated = engine.apply_weather_row_edit(row, temperature=11.0, dni=40.0)

    assert isinstance(updated, list)
    assert updated[1] == 11.0
    assert updated[6] == 40.0
    assert updated[7] is None
    assert updated[0] == 5


def test_weather_timeline_advances_dates_beyond_first_day():
    rows = [
        [0, 8.0, 80.0, 0.0, 1.0, 180.0, None, None],
        [1, 7.5, 82.0, 0.0, 1.0, 180.0, None, None],
    ]
    times = ["2026-01-01T00:00", "2026-01-01T01:00"]

    timeline = engine.build_weather_timeline(rows, times, hours=50)

    assert len(timeline) == 50
    entry, timestamp = timeline[48]
    assert timestamp.startswith("2026-01-03T00:00")
    assert entry is rows[0]


def test_simulation_covers_multi_day_horizon():
    config = engine.load_config()

    result = engine.simulate(config, hours=48, substep_minutes=15)

    hours = [row["hour"] for row in result["results"]]

    assert hours == list(range(48))


def test_set_wall_u_equivalent_assigns_u_when_groups_have_no_u():
    room = {
        "name": "PRUEBA",
        "wall_u": 0.0,
        "wall_groups": [{"area_m2": 10.0, "u_value": 0.0}],
    }

    engine.set_wall_u_equivalent(room, 1.2)

    assert room["wall_groups"][0]["u_value"] == pytest.approx(1.2)
    assert room["wall_u"] == pytest.approx(1.2)


def test_set_wall_u_equivalent_requires_area():
    room = {
        "name": "PRUEBA",
        "wall_u": 0.0,
        "wall_groups": [{"area_m2": 0.0, "u_value": 0.0}],
    }

    with pytest.raises(ValueError):
        engine.set_wall_u_equivalent(room, 1.0)


def test_set_wall_u_equivalent_scales_groups():
    room = {
        "name": "PRUEBA",
        "wall_u": 1.0,
        "wall_groups": [
            {"area_m2": 10.0, "u_value": 1.0},
            {"area_m2": 10.0, "u_value": 1.0},
        ],
    }

    engine.set_wall_u_equivalent(room, 0.5)

    assert all(
        group["u_value"] == pytest.approx(0.5)
        for group in room["wall_groups"]
    )
    assert room["wall_u"] == pytest.approx(0.5)


def test_load_observations_csv_accepts_hour_24(tmp_path):
    path = tmp_path / "obs.csv"
    path.write_text(
        "hour;room;tin;rh\n0;SALON;20;60\n24;SALON;19;65\n",
        encoding="utf-8",
    )

    observations = engine.load_observations_csv(str(path))

    assert [item["hour"] for item in observations] == [0, 0]


def test_simulate_does_not_modify_input_config():
    config = engine.load_config()
    snapshot = copy.deepcopy(config)

    engine.simulate(config, hours=6, substep_minutes=15)

    assert json.dumps(config, sort_keys=True) == json.dumps(
        snapshot, sort_keys=True
    )


# ---------------------------------------------------------------------------
# Envolvente: suelo y techo
# ---------------------------------------------------------------------------

def _single_room_config(**overrides):
    config = copy.deepcopy(engine.DEFAULT_CONFIG)
    room = copy.deepcopy(config["rooms"][0])
    room.update(
        {
            "name": "TEST",
            "heater_enabled": True,
            "dehumidifier_enabled": False,
            "window_groups": [],
            "wall_groups": [],
        }
    )
    room.update(overrides)
    config["rooms"] = [room]
    config["connections"] = []
    return config


def test_floor_not_against_ground_loses_through_floor_area():
    config = _single_room_config(
        floor_against_ground=False, floor_exposed_area=0.0,
        floor_area=20.0, floor_u=1.5, roof_u=0.0, wall_area=0.0,
        window_area=0.0,
    )
    room = engine.Room(config["rooms"][0])

    assert room.floor_exposed_area_effective() == pytest.approx(20.0)
    assert room.envelope_ua() == pytest.approx(30.0, rel=1e-6)


def test_floor_against_ground_uses_ground_u():
    config = _single_room_config(
        floor_against_ground=True, floor_area=20.0, floor_ground_u=0.5,
        floor_u=1.5, roof_u=0.0, wall_area=0.0, window_area=0.0,
    )
    room = engine.Room(config["rooms"][0])

    assert room.floor_exposed_area_effective() == 0.0
    assert room.envelope_ua() == pytest.approx(10.0, rel=1e-6)


def test_roof_area_falls_back_to_floor_area_for_attic():
    config = _single_room_config(
        roof_area=0.0, roof_u=0.8, floor_against_ground=True,
        floor_area=20.0, floor_ground_u=0.0, wall_area=0.0,
        window_area=0.0,
    )
    room = engine.Room(config["rooms"][0])

    assert room.roof_area_effective() == pytest.approx(20.0)
    assert room.envelope_ua() == pytest.approx(16.0, rel=1e-6)


# ---------------------------------------------------------------------------
# Puertas cerradas
# ---------------------------------------------------------------------------

def test_closed_door_conducts_heat_without_air_flow():
    psych = engine.Psychrometrics()
    config = _single_room_config()
    config["rooms"].append(
        dict(config["rooms"][0], name="VECINA", heater_enabled=False)
    )

    room_map = {room["name"]: room for room in map(engine.Room, config["rooms"])}
    states = {
        name: engine.create_room_state(room, config, psych)
        for name, room in room_map.items()
    }
    states["TEST"]["temperature"] = 20.0
    states["VECINA"]["temperature"] = 10.0
    states["TEST"]["mass_temperature"] = 20.0
    states["VECINA"]["mass_temperature"] = 10.0

    connection = {
        "room_a": "TEST", "room_b": "VECINA", "type": "closed",
        "width_m": 0.82, "height_m": 2.03,
    }

    engine.exchange_air_between_rooms(
        room_map, states, [connection], 101325.0, 300.0, config
    )

    assert states["TEST"]["temperature"] < 20.0
    assert states["VECINA"]["temperature"] > 10.0
    assert states["TEST"]["w"] == pytest.approx(states["VECINA"]["w"])


# ---------------------------------------------------------------------------
# Consigna de humedad y perfil horario
# ---------------------------------------------------------------------------

def test_humidity_target_is_defined_at_target_temperature():
    psych = engine.Psychrometrics()
    config = _single_room_config()
    room = engine.Room(config["rooms"][0])

    target = engine.humidity_control_target(
        psych, room, dict(config, max_rh_actual=0.0), 12.0, 101325.0, 0
    )

    assert target == pytest.approx(
        psych.humidity_ratio(20.0, 60.0, 101325.0), rel=1e-9
    )


def test_humidity_ceiling_limits_target_in_cold_room():
    psych = engine.Psychrometrics()
    config = _single_room_config()
    config["max_rh_actual"] = 70.0
    room = engine.Room(config["rooms"][0])

    target = engine.humidity_control_target(
        psych, room, config, 10.0, 101325.0, 0
    )

    assert target == pytest.approx(
        psych.humidity_ratio(10.0, 70.0, 101325.0), rel=1e-9
    )


def test_hourly_profile_overrides_target_and_availability():
    config = _single_room_config()
    slots = [{} for _ in range(24)]
    slots[5] = {
        "target_temperature": 12.0,
        "target_rh": 45.0,
        "heater_available": False,
    }
    slots[6] = {"target_temperature": 24.0, "heater_available": True}
    config["rooms"][0]["hourly_profile"] = {"slots": slots}

    result = engine.simulate(config, hours=8)

    rows = result["rooms"]["TEST"]

    assert rows[5]["heat_min"] == pytest.approx(0.0)

    # La consigna de la franja 6 difiere de la global: la estancia se calienta
    # por encima del objetivo global.
    assert rows[6]["tin"] > 20.5


def test_hourly_profile_is_normalized_to_24_slots():
    config = _single_room_config()
    config["rooms"][0]["hourly_profile"] = {
        "slots": [{"target_rh": "55,5"}, {"heater_available": "si"}]
    }

    normalized = engine.normalize_config(config)
    slots = normalized["rooms"][0]["hourly_profile"]["slots"]

    assert len(slots) == 24
    assert slots[0]["target_rh"] == pytest.approx(55.5)
    assert slots[1]["heater_available"] is True
    assert slots[2] == {}


# ---------------------------------------------------------------------------
# Aire anexo en forjados sin contacto con el exterior
# ---------------------------------------------------------------------------

def test_partition_air_is_exterior_by_default():
    config = _single_room_config()

    assert engine.partition_air_temperature(config, 5.0) == pytest.approx(5.0)


def test_partition_air_uses_fixed_temperature_when_enabled():
    config = _single_room_config()
    config["adjacent_air_enabled"] = True
    config["adjacent_air_temperature"] = 17.5

    assert engine.partition_air_temperature(config, 5.0) == pytest.approx(17.5)


def test_exposed_floor_transfers_to_adjacent_air():
    config = _single_room_config(
        floor_against_ground=False, floor_exposed_area=20.0, floor_u=1.0,
        roof_u=0.0, wall_area=0.0, window_area=0.0,
    )
    config["adjacent_air_enabled"] = True
    config["adjacent_air_temperature"] = 18.0
    room = engine.Room(config["rooms"][0])
    weather = {"temperature": 4.0, "solar": 0.0, "hour": 4}

    envelope = room.envelope_conductance_and_equivalent_temp(config, weather)

    # Solo hay forjado: la temperatura equivalente es la del aire anexo, no la
    # del aire exterior.
    assert envelope[0] == pytest.approx(20.0, rel=1e-6)
    assert envelope[1] == pytest.approx(18.0, rel=1e-6)


def test_exposed_floor_transfers_to_exterior_when_disabled():
    config = _single_room_config(
        floor_against_ground=False, floor_exposed_area=20.0, floor_u=1.0,
        roof_u=0.0, wall_area=0.0, window_area=0.0,
    )
    config["adjacent_air_enabled"] = False
    room = engine.Room(config["rooms"][0])
    weather = {"temperature": 4.0, "solar": 0.0, "hour": 4}

    envelope = room.envelope_conductance_and_equivalent_temp(config, weather)

    assert envelope[1] == pytest.approx(4.0, rel=1e-6)


def test_ceiling_to_attic_uses_adjacent_air_when_enabled():
    config = _single_room_config(
        roof_area=0.0, roof_u=0.8, floor_against_ground=True,
        floor_area=20.0, floor_ground_u=0.0, wall_area=0.0,
        window_area=0.0,
    )
    config["adjacent_air_enabled"] = True
    config["adjacent_air_temperature"] = 19.0
    room = engine.Room(config["rooms"][0])
    weather = {"temperature": 5.0, "solar": 0.0, "hour": 22}

    assert room.is_partition_ceiling() is True
    envelope = room.envelope_conductance_and_equivalent_temp(config, weather)

    # Por la noche la sol-aire sería inferior a la del aire exterior; con aire
    # anexo el techo transfiere a 19 °C.
    assert envelope[3] == pytest.approx(19.0, rel=1e-6)
    assert envelope[1] == pytest.approx(19.0, rel=1e-6)


def test_adjacent_air_keeps_room_warmer_in_simulation():
    def run(enabled):
        config = _single_room_config(
            floor_against_ground=False, floor_exposed_area=15.0, floor_u=1.2,
            roof_u=0.0, wall_area=0.0, window_area=0.0,
            heater_enabled=False, air_changes_h=0.0,
        )
        config["adjacent_air_enabled"] = enabled
        config["adjacent_air_temperature"] = 18.0
        result = engine.simulate(config, hours=6, substep_minutes=60)
        return result["rooms"]["TEST"][-1]["tin"]

    assert run(True) > run(False) + 1.0


# ---------------------------------------------------------------------------
# Desglose de la envolvente para la tabla de datos del modelo
# ---------------------------------------------------------------------------


def test_envelope_breakdown_suma_las_mismas_piezas_que_la_ua():
    config = engine.load_config()
    room = engine.Room(config["rooms"][0])
    parts = room.envelope_breakdown()

    total = (
        parts["window_ua_w_k"]
        + parts["wall_ua_w_k"]
        + parts["roof_ua_w_k"]
        + parts["floor_ground_ua_w_k"]
        + parts["floor_exposed_ua_w_k"]
    )

    assert total == pytest.approx(parts["total_ua_w_k"], rel=1e-9)
    assert parts["total_ua_w_k"] == pytest.approx(room.envelope_ua(), rel=1e-9)
    assert parts["wall_ua_w_k"] == pytest.approx(
        parts["wall_area_m2"] * parts["wall_u_w_m2k"], rel=1e-9
    )


