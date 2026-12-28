"""Tests fuer Einheiten- und Klassen-Zuordnung."""

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from custom_components.eltako_zgw16.mapping import (
    classify_sensor,
    needs_confirmation,
    normalize_unit,
    resolve_unit,
    unit_matches,
    values_agree,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Volt", "V"),
        ("Watt", "W"),
        ("Ampere", "A"),
        ("A", "A"),
        ("kWh", "kWh"),
        ("", None),
        (None, None),
        ("  ", None),
        ("Unbekannt", "Unbekannt"),
    ],
)
def test_normalize_unit(raw, expected):
    assert normalize_unit(raw) == expected


@pytest.mark.parametrize(
    ("unit", "name", "device_class", "state_class"),
    [
        ("Volt", "Voltage of L1 to N", SensorDeviceClass.VOLTAGE, SensorStateClass.MEASUREMENT),
        ("A", "L1 Current", SensorDeviceClass.CURRENT, SensorStateClass.MEASUREMENT),
        ("Watt", "L1 active power", SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT),
        ("Hz", "Frequency", SensorDeviceClass.FREQUENCY, SensorStateClass.MEASUREMENT),
        ("kWh", "Imported active energy", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING),
        ("kWh", "Net active energy", SensorDeviceClass.ENERGY, SensorStateClass.TOTAL),
        (None, "Total power factor", SensorDeviceClass.POWER_FACTOR, SensorStateClass.MEASUREMENT),
        ("", "Something else", None, None),
    ],
)
def test_classify_sensor(unit, name, device_class, state_class):
    assert classify_sensor(unit, name) == (device_class, state_class)


@pytest.mark.parametrize(
    ("unit", "name", "expected"),
    [
        ("kWh", "Total exported active energy", "kWh"),
        ("A", "Total exported active energy", "kWh"),  # falsche Einheit vom Gateway
        ("Watt", "L1 active power", "W"),
        ("kW", "Total active power", "kW"),  # gleiche Groesse: nicht ueberschreiben
        ("V", "L1 Current", "A"),
        ("", "Current tariff", None),  # kein Messwert -> keine Einheit erfinden
        ("", "L1 Current", "A"),  # fehlende Einheit aus dem Namen ableiten
        (None, "Total exported active energy", "kWh"),
        ("", "Frequency", "Hz"),
        ("", "Voltage of L1 to N", "V"),
        ("A", "Current tariff", "A"),  # unbekannte Zuordnung bleibt unveraendert
        ("Unbekannt", "Total exported active energy", "Unbekannt"),
        (None, "Total power factor", None),
        ("W", "Total power factor", None),  # Leistungsfaktor hat nie eine Einheit
        ("Watt", "L1 power factor", None),
    ],
)
def test_resolve_unit(unit, name, expected):
    assert resolve_unit(unit, name) == expected


@pytest.mark.parametrize(
    ("unit", "name", "ok"),
    [
        ("kWh", "Total imported active energy", True),
        ("A", "Total imported active energy", False),  # Eintraege vermischt
        ("W", "Voltage of L3 to N", False),
        ("Volt", "Voltage of L1 to N", True),
        (None, "L1 Current", True),  # fehlende Einheit ist kein Fehler
        ("kWh", "L3 power factor", False),
        ("V", "Meter type", False),
        (None, "Meter type", True),
        ("kW", "Total active power", True),
    ],
)
def test_unit_matches(unit, name, ok):
    assert unit_matches(unit, name) is ok


def test_values_agree():
    assert values_agree(1000, 1100)
    assert not values_agree(1500, 23000)


@pytest.mark.parametrize(
    ("device_class", "unit", "prev", "new", "expected"),
    [
        (SensorDeviceClass.POWER, "W", 1500, 1700, False),
        (SensorDeviceClass.POWER, "W", 1500, 23046, True),  # typischer Ausreisser
        (SensorDeviceClass.POWER, "W", 100, 6000, True),  # grosser Sprung: erst bestaetigen
        (SensorDeviceClass.POWER, "W", 1500, 0, True),  # Abfall auf 0
        (SensorDeviceClass.POWER, "W", 3, 0, False),
        (SensorDeviceClass.POWER, "kW", 1.5, 23.0, True),
        (SensorDeviceClass.POWER, "W", None, 23000, False),
        (SensorDeviceClass.VOLTAGE, "V", 230.1, 231.0, False),
        (SensorDeviceClass.VOLTAGE, "V", 230.1, 23012.0, True),
        (SensorDeviceClass.CURRENT, "A", 5.0, 120.0, True),
        (SensorDeviceClass.ENERGY, "kWh", 12000.5, 12000.9, False),
        (SensorDeviceClass.ENERGY, "kWh", 12000.5, 641865000.0, True),
        (SensorDeviceClass.ENERGY, "kWh", 12000.5, 3.0, True),  # Rueckgang
        (SensorDeviceClass.ENERGY, "Wh", 12000000, 12000400, False),
        (None, "kWh", 1, 1000000, False),
    ],
)
def test_needs_confirmation(device_class, unit, prev, new, expected):
    assert needs_confirmation(device_class, unit, prev, new) is expected


@pytest.mark.parametrize(
    ("unit", "name", "key", "expected"),
    [
        ("A", "irgendein Name", "30073", "kWh"),  # Registertabelle hat Vorrang
        (None, "Total power factor", "30063", None),
        ("W", "Total power factor", "30063", None),
        ("Volt", "Voltage of L1 to N", "30001", "V"),
        ("kWh", "Total active power", "30053", "W"),
        ("W", "Meter type", "464525", None),
        ("kWh", "Unbekanntes Register", "99999", "kWh"),  # nicht in Tabelle: wie bisher
    ],
)
def test_resolve_unit_by_register(unit, name, key, expected):
    assert resolve_unit(unit, name, key) == expected


@pytest.mark.parametrize(
    ("unit", "name", "key", "ok"),
    [
        ("V", "Voltage of L1 to N", "30001", True),
        ("kWh", "Voltage of L1 to N", "30001", False),
        (None, "Voltage of L1 to N", "30001", True),
        ("W", "L3 power factor", "30035", False),
        (None, "L3 power factor", "30035", True),
        ("V", "Meter type", "464525", False),
    ],
)
def test_unit_matches_by_register(unit, name, key, ok):
    assert unit_matches(unit, name, key) is ok
