"""Tests fuer Einheiten- und Klassen-Zuordnung."""

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

from custom_components.eltako_zgw16.mapping import classify_sensor, normalize_unit, resolve_unit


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
