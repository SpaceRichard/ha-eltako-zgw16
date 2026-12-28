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


# Registertabelle des Gateways (Zaehlertyp DSZ15DZMOD, laut Weboberflaeche).
# Schluessel = Registernummer, Wert = Einheit (None = dimensionslos/keine).
REGISTER_UNITS: dict[str, str | None] = {
    "30001": "V", "30003": "V", "30005": "V",
    "30007": "A", "30009": "A", "30011": "A",
    "30013": "W", "30015": "W", "30017": "W",
    "30031": None, "30033": None, "30035": None,
    "30053": "W", "30063": None,
    "30073": "kWh", "30075": "kWh", "30097": "kWh", "30099": "kWh",
    "40019": None, "40021": None, "40029": None,
    "464513": None, "464515": None, "464525": None, "464527": None,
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


def resolve_unit(unit: str | None, name: str, key: str | None = None) -> str | None:
    """Einheit bestimmen und gegen die Registerbeschreibung pruefen.

    Liefert das Gateway fuer ein Register eine Einheit aus einer anderen
    physikalischen Groesse (z. B. "A" fuer ein Energie-Register), wird die
    aus dem Namen abgeleitete Einheit verwendet. So bleibt die Einheit pro
    Sensor stabil und HA meldet keine staendigen "Einheit geaendert"-Hinweise.
    Fehlt die Einheit, wird sie aus dem Namen abgeleitet. Unbekannte Einheiten
    werden nicht ueberschrieben.
    """
    # Bekannte Register: Einheit aus der Registertabelle (die Antwort des Gateways
    # ist nicht zuverlaessig).
    if key is not None and key.strip() in REGISTER_UNITS:
        return REGISTER_UNITS[key.strip()]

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


# Register mit diesen Woertern sind Konfigurations-/Kennwerte ohne Einheit.
_CONFIG_WORDS = ("type", "version", "code", "setting", "baud", "parity", "address", "status", "mode", "number")

_POWER_TO_W = {"W": 1.0, "kW": 1000.0}
_ENERGY_TO_KWH = {"kWh": 1.0, "Wh": 0.001, "MWh": 1000.0}


def unit_matches(unit: str | None, name: str, key: str | None = None) -> bool:
    """False, wenn das Gateway eine Einheit meldet, die nicht zum Register passt.

    Das Gateway vermischt gelegentlich Eintraege (z. B. "kWh" bei einer
    Spannung). Solche Antworten sind unzuverlaessig. Eine fehlende Einheit
    gilt nicht als Fehler.
    """
    api_unit = normalize_unit(unit)
    if key is not None and key.strip() in REGISTER_UNITS:
        return api_unit in (None, REGISTER_UNITS[key.strip()])
    if api_unit is None:
        return True
    lname = name.lower()
    if "factor" in lname or any(w in lname for w in _CONFIG_WORDS):
        return False  # diese Register haben nie eine Einheit
    expected = _expected_unit(name)
    if expected is None:
        return True
    return resolve_unit(unit, name) == api_unit


def values_agree(a: float, b: float) -> bool:
    """Zwei aufeinanderfolgende Messwerte gelten als uebereinstimmend (20 % + 1)."""
    return abs(a - b) <= 0.2 * max(abs(a), abs(b)) + 1.0


def needs_confirmation(
    device_class: SensorDeviceClass | None,
    unit: str | None,
    prev: float | None,
    new: float,
) -> bool:
    """True, wenn ein neuer Wert unplausibel weit vom letzten abweicht.

    Solche Werte werden erst uebernommen, wenn die naechste Abfrage sie
    bestaetigt. Einzelne Ausreisser des Gateways verschwinden so, ohne dass
    echte Sprunge dauerhaft verloren gehen.
    """
    if prev is None:
        return False
    unit = normalize_unit(unit)

    if device_class == SensorDeviceClass.VOLTAGE:
        return not 0 <= new <= 600 or abs(new - prev) > 100

    if device_class == SensorDeviceClass.CURRENT:
        return abs(new) > 1000 or abs(new - prev) > 60

    if device_class == SensorDeviceClass.POWER:
        factor = _POWER_TO_W.get(unit or "", 1.0)
        p, n = prev * factor, new * factor
        if abs(n) <= 5 and abs(p) >= 100:
            return True  # ploetzlicher Abfall auf ~0 W
        return abs(n - p) > 5000 and abs(n) > 5 * max(abs(p), 500)

    if device_class == SensorDeviceClass.ENERGY:
        delta = (new - prev) * _ENERGY_TO_KWH.get(unit or "", 1.0)
        return delta < -0.01 or delta > 100  # Rueckgang oder >100 kWh pro Abfrage

    return False
