"""Eltako ZGW16-IP sensors"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import gateway_identifier
from .const import DOMAIN, CONF_DEVICE_ID
from .coordinator import EltakoCoordinator
from .mapping import (
    classify_sensor,
    needs_confirmation,
    normalize_unit,
    resolve_unit,
    values_agree,
)

_LOGGER = logging.getLogger(__name__)


def _device_identifier(entry: ConfigEntry, address: int) -> tuple[str, str]:
    """Der urspruenglich konfigurierte Zaehler behaelt seinen alten Identifier."""
    legacy_id = entry.data.get(CONF_DEVICE_ID)
    if legacy_id is not None and int(legacy_id) == int(address):
        return (DOMAIN, entry.entry_id)
    return (DOMAIN, f"{entry.entry_id}_{address}")


def _device_name(device: dict[str, Any], address: int) -> str:
    device_type = device.get("deviceType", "Eltako Device")
    friendly_id = (device.get("friendlyId") or "").strip()
    return f"{friendly_id or device_type} (Bus {address})"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Sensoren fuer alle Zaehler anlegen; neue Zaehler werden automatisch ergaenzt."""
    coordinator: EltakoCoordinator = hass.data[DOMAIN][entry.entry_id]
    known: set[int] = set()

    async def _async_add_new_devices() -> None:
        new_addrs = [a for a in (coordinator.data or {}) if a not in known]
        known.update(new_addrs)  # sofort markieren, vor dem ersten await

        dev_reg = dr.async_get(hass)
        try:
            gateway_id = dr.async_get_device_id_by_identifier(
                hass, gateway_identifier(entry), config_entry_id=entry.entry_id
            )
        except Exception:  # noqa: BLE001
            gateway_id = None

        entities: list[EltakoFunctionSensor] = []
        for addr in new_addrs:
            device = coordinator.data[addr].get("device", {})
            dev_reg.async_get_or_create(
                config_entry_id=entry.entry_id,
                identifiers={_device_identifier(entry, addr)},
                name=_device_name(device, addr),
                manufacturer=device.get("manufacturer", "Eltako"),
                model=device.get("deviceType", "Eltako Device"),
                via_device_id=gateway_id,
            )
            type_id = device.get("deviceTypeId")
            try:
                names = (
                    await coordinator.api.async_get_register_names(type_id)
                    if type_id
                    else {}
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Eltako: Register-Namen nicht ladbar: %s", err)
                names = {}

            for func in device.get("functions", []):
                key = func.get("key")
                if not key:
                    continue
                entities.append(
                    EltakoFunctionSensor(
                        coordinator=coordinator,
                        entry=entry,
                        address=addr,
                        function_key=key,
                        friendly_name=names.get(key.strip(), key),
                        unit=func.get("unit"),
                    )
                )

        if entities:
            async_add_entities(entities)
            _LOGGER.info("Eltako: %d sensors added", len(entities))

    @callback
    def _handle_coordinator_update() -> None:
        if any(a not in known for a in (coordinator.data or {})):
            hass.async_create_task(_async_add_new_devices())

    entry.async_on_unload(coordinator.async_add_listener(_handle_coordinator_update))
    await _async_add_new_devices()


class EltakoFunctionSensor(CoordinatorEntity[EltakoCoordinator], SensorEntity):
    """Eine Funktion (Register) eines Eltako-Zaehlers."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: EltakoCoordinator,
        entry: ConfigEntry,
        address: int,
        function_key: str,
        friendly_name: str,
        unit: str | None,
    ) -> None:
        super().__init__(coordinator)
        self._address = address
        self._function_key = function_key.strip()

        # Bestehende Installationen (mit device_id im Entry) behalten das
        # Praefix "Eltako", damit sich Anzeigenamen nicht aendern. Neue
        # Installationen bekommen den sauberen Namen ohne Praefix.
        has_legacy_entry = CONF_DEVICE_ID in entry.data
        self._attr_name = f"Eltako {friendly_name}" if has_legacy_entry else friendly_name

        api_unit = normalize_unit(unit)
        resolved_unit = resolve_unit(unit, friendly_name, self._function_key)
        if resolved_unit != api_unit:
            _LOGGER.warning(
                "Eltako: Das Gateway meldet fuer '%s' (Bus %s, Register %s) die Einheit %r, "
                "erwartet wird %r. Es wird %r verwendet.",
                friendly_name,
                address,
                self._function_key,
                api_unit,
                resolved_unit,
                resolved_unit,
            )
        self._api_unit = api_unit
        self._unit_warned = False
        self._friendly_name = friendly_name
        self._value: Any | None = None
        self._pending: float | None = None
        self._pending_count = 0
        self._glitch_warned = False
        self._attr_native_unit_of_measurement = resolved_unit
        self._attr_device_class, self._attr_state_class = classify_sensor(
            resolved_unit, friendly_name
        )

        identifier = _device_identifier(entry, address)
        if identifier == (DOMAIN, entry.entry_id):
            # Legacy-Zaehler: alte unique_id beibehalten (Historie bleibt)
            self._attr_unique_id = f"{entry.entry_id}_{self._function_key}"
        else:
            self._attr_unique_id = f"{entry.entry_id}_{address}_{self._function_key}"

        device = coordinator.data[address].get("device", {})
        # via_device_id wird beim Registrieren des Geraets gesetzt (siehe oben)
        self._attr_device_info = DeviceInfo(
            identifiers={identifier},
            name=_device_name(device, address),
            manufacturer=device.get("manufacturer", "Eltako"),
            model=device.get("deviceType", "Eltako Device"),
        )

        self._update_value()

    def _raw_function(self) -> dict[str, Any] | None:
        data = (self.coordinator.data or {}).get(self._address) or {}
        for func in data.get("device", {}).get("functions", []):
            if func.get("key", "").strip() == self._function_key:
                return func
        return None

    def _update_value(self) -> None:
        """Neuen Wert uebernehmen und offensichtliche Ausreisser des Gateways verwerfen."""
        func = self._raw_function()
        if func is None:
            return
        value = func.get("value")

        # Die Einheit der Antwort wird bewusst nicht zum Verwerfen genutzt: Das Gateway
        # liefert sie oft falsch, der Wert selbst ist dann meist korrekt. Die Einheit
        # kommt aus der Registertabelle; Ausreisser faengt die Plausibilitaetspruefung ab.
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self._value = value  # Text-/Statuswerte unveraendert uebernehmen
            return

        prev = self._value
        is_energy = self._attr_device_class == SensorDeviceClass.ENERGY
        if prev is None:
            # Zaehlerstaende: ersten Wert erst nach Bestaetigung uebernehmen,
            # sonst entstehen im Energie-Dashboard falsche Spruenge.
            suspicious = is_energy
        else:
            suspicious = needs_confirmation(
                self._attr_device_class,
                self._attr_native_unit_of_measurement,
                prev,
                value,
            )

        if suspicious:
            confirmed = self._pending is not None and values_agree(self._pending, value)
            self._pending_count += 1
            if not confirmed and self._pending_count < 3:
                self._pending = value
                self._log_glitch("Sprung nicht bestaetigt", value)
                return

        self._value = value
        self._pending = None
        self._pending_count = 0

    def _log_glitch(self, reason: str, value: Any) -> None:
        level = logging.DEBUG if self._glitch_warned else logging.WARNING
        self._glitch_warned = True
        _LOGGER.log(
            level,
            "Eltako: Wert von %s (Bus %s, Register %s) verworfen (%s): %r. "
            "Weitere solche Faelle fuer diesen Sensor werden nur im Debug-Log gezeigt.",
            self._friendly_name,
            self._address,
            self._function_key,
            reason,
            value,
        )

    def _current_api_unit(self) -> str | None:
        data = (self.coordinator.data or {}).get(self._address) or {}
        for func in data.get("device", {}).get("functions", []):
            if func.get("key", "").strip() == self._function_key:
                return normalize_unit(func.get("unit"))
        return None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._update_value()
        # Diagnose: einmalig warnen, wenn das Gateway die Einheit spaeter aendert.
        if not self._unit_warned:
            current = self._current_api_unit()
            if current is not None and current != self._api_unit:
                self._unit_warned = True
                _LOGGER.debug(
                    "Eltako: Einheit von %s (Bus %s, Register %s) hat sich von %r auf %r "
                    "geaendert; es wird weiter %r verwendet.",
                    self.name,
                    self._address,
                    self._function_key,
                    self._api_unit,
                    current,
                    self._attr_native_unit_of_measurement,
                )
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        return super().available and self._address in (self.coordinator.data or {})

    @property
    def native_value(self) -> Any | None:
        return self._value
