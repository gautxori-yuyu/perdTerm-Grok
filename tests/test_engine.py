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
