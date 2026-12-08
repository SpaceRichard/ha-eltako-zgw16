"""Einheiten- und Klassen-Zuordnung fuer Eltako-Register (ohne HA-Entity-Logik)."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass

# Das Gateway liefert teils ausgeschriebene Einheiten ("Volt"), HA erwartet Symbole.
_UNIT_MAP = {
    "volt": "V", "v": "V",
    "watt": "W", "w": "W", "kw": "kW",
    "ampere": "A", "amp": "A", "a": "A",
    "hertz": "Hz", "hz": "Hz",
    "kwh": "kWh", "wh": "Wh", "mwh": "MWh",
    "var": "var", "kvar": "kvar",
    "va": "VA", "kva": "kVA",
    "varh": "varh", "kvarh": "kvarh",
}

_M = SensorStateClass.MEASUREMENT
_TI = SensorStateClass.TOTAL_INCREASING

# Neuere HA-Versionen haben mehr Klassen; fehlende werden uebersprungen.
_REACTIVE_POWER = getattr(SensorDeviceClass, "REACTIVE_POWER", None)
_APPARENT_POWER = getattr(SensorDeviceClass, "APPARENT_POWER", None)
_REACTIVE_ENERGY = getattr(SensorDeviceClass, "REACTIVE_ENERGY", None)

_BY_UNIT: dict[str, tuple[SensorDeviceClass | None, SensorStateClass | None]] = {
    "V": (SensorDeviceClass.VOLTAGE, _M),
    "A": (SensorDeviceClass.CURRENT, _M),
    "W": (SensorDeviceClass.POWER, _M),
    "kW": (SensorDeviceClass.POWER, _M),
    "Hz": (SensorDeviceClass.FREQUENCY, _M),
    "var": (_REACTIVE_POWER, _M),
    "kvar": (_REACTIVE_POWER, _M),
    "VA": (_APPARENT_POWER, _M),
    "kVA": (_APPARENT_POWER, _M),
    "kWh": (SensorDeviceClass.ENERGY, _TI),
    "Wh": (SensorDeviceClass.ENERGY, _TI),
    "MWh": (SensorDeviceClass.ENERGY, _TI),
    "varh": (_REACTIVE_ENERGY, _TI),
    "kvarh": (_REACTIVE_ENERGY, _TI),
}


def normalize_unit(unit: str | None) -> str | None:
    """Ausgeschriebene Einheit in HA-Symbol umwandeln (Volt -> V)."""
    if not unit or not unit.strip():
        return None
    unit = unit.strip()
    return _UNIT_MAP.get(unit.lower(), unit)


def classify_sensor(
    unit: str | None, name: str
) -> tuple[SensorDeviceClass | None, SensorStateClass | None]:
    """Device-/State-Class bestimmen: primaer ueber die Einheit, sonst ueber den Namen."""
    lname = name.lower()

    if "power factor" in lname:
        return SensorDeviceClass.POWER_FACTOR, _M

    device_class, state_class = _BY_UNIT.get(normalize_unit(unit) or "", (None, None))

    # Netto-/Saldo-Zaehler koennen sinken -> TOTAL statt TOTAL_INCREASING
    if state_class is _TI and any(w in lname for w in ("net", "balance", "saldo")):
        state_class = SensorStateClass.TOTAL

    if device_class is None:
        return None, None
    return device_class, state_class


# Register mit diesen Woertern im Namen sind keine Messwerte mit Einheit.
_NO_UNIT_WORDS = ("time", "date", "status", "mode", "counter", "number", "address", "baud", "parity", "index")


def _expected_unit(name: str) -> str | None:
    """Erwartete Einheit laut Registerbeschreibung (statisch, aus /api/devices/types)."""
    lname = name.lower()
    if "factor" in lname or any(w in lname for w in _NO_UNIT_WORDS):
        return None
    if "energy" in lname:
        return "kvarh" if "reactive" in lname else "kWh"
    if "power" in lname:
        if "reactive" in lname:
            return "var"
        if "apparent" in lname:
            return "VA"
        return "W"
    if "voltage" in lname:
        return "V"
    if "current" in lname and "tariff" not in lname:
        return "A"
    if "frequency" in lname:
        return "Hz"
    return None


def resolve_unit(unit: str | None, name: str) -> str | None:
    """Einheit bestimmen und gegen die Registerbeschreibung pruefen.

    Liefert das Gateway fuer ein Register eine Einheit aus einer anderen
    physikalischen Groesse (z. B. "A" fuer ein Energie-Register), wird die
    aus dem Namen abgeleitete Einheit verwendet. So bleibt die Einheit pro
    Sensor stabil und HA meldet keine staendigen "Einheit geaendert"-Hinweise.
    Fehlt die Einheit, wird sie aus dem Namen abgeleitet. Unbekannte Einheiten
    werden nicht ueberschrieben.
    """
    # Leistungsfaktor ist dimensionslos: eine vom Gateway gemeldete Einheit
    # (z. B. "W") ist falsch und wird ignoriert.
    if "power factor" in name.lower():
        return None

    api_unit = normalize_unit(unit)
    expected = _expected_unit(name)
    if expected is None:
        return api_unit
    if api_unit is None:
        # Das Gateway liefert die Einheit nicht immer mit -> aus dem Namen ableiten
        return expected
    api_class = _BY_UNIT.get(api_unit, (None, None))[0]
    expected_class = _BY_UNIT.get(expected, (None, None))[0]
    if api_class is not None and expected_class is not None and api_class != expected_class:
        return expected
    return api_unit
