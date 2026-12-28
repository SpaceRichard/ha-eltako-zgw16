"""Coordinator for the Eltako ZGW16-IP integration."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import time
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import EltakoApi, EltakoAuthError

_LOGGER = logging.getLogger(__name__)

# Die Zaehlerliste aendert sich selten: nicht bei jeder Abfrage neu laden.
DEVICE_LIST_TTL = 600  # Sekunden
# Das Gateway ist ein kleines Geraet: Anfragen nacheinander und mit Pause senden.
REQUEST_PAUSE = 0.5  # Sekunden


class EltakoCoordinator(DataUpdateCoordinator[dict[int, dict[str, Any]]]):
    """Coordinator: liefert {busAddress: Geraetedaten} fuer alle Zaehler."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        api: EltakoApi,
        scan_interval: int,
    ) -> None:
        self.api = api
        self._addresses: list[int] | None = None
        self._addresses_ts = 0.0
        super().__init__(
            hass=hass,
            logger=_LOGGER,
            config_entry=entry,
            name="Eltako ZGW16-IP",
            update_interval=timedelta(seconds=scan_interval),
        )

    async def _async_get_addresses(self) -> list[int]:
        now = time.monotonic()
        if self._addresses is None or now - self._addresses_ts > DEVICE_LIST_TTL:
            try:
                devices = await self.api.async_get_devices()
            except EltakoAuthError:
                raise
            except Exception:
                if self._addresses is None:
                    raise
                _LOGGER.debug("Zaehlerliste nicht abrufbar, verwende die letzte bekannte")
                return self._addresses
            self._addresses = [d["busAddress"] for d in devices if "busAddress" in d]
            self._addresses_ts = now
        return self._addresses

    async def _async_update_data(self) -> dict[int, dict[str, Any]]:
        try:
            await self.api.async_ensure_login()
            addresses = await self._async_get_addresses()
        except EltakoAuthError as err:
            # Startet den Reauth-Flow (neues Passwort abfragen)
            raise ConfigEntryAuthFailed(str(err)) from err
        except Exception as err:
            raise UpdateFailed(f"Error fetching Eltako device list: {err}") from err

        data: dict[int, dict[str, Any]] = {}
        for index, addr in enumerate(addresses):
            if index:
                await asyncio.sleep(REQUEST_PAUSE)
            try:
                data[addr] = await self.api.async_get_device_data(addr)
            except EltakoAuthError as err:
                raise ConfigEntryAuthFailed(str(err)) from err
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning(
                    "Eltako: Zaehler (Bus %s) nicht abrufbar: %s %s",
                    addr, type(err).__name__, err,
                )
                # Letzte bekannte Daten behalten, damit die Sensoren nicht kurz ausfallen
                if self.data and addr in self.data:
                    data[addr] = self.data[addr]

        if addresses and not data:
            raise UpdateFailed("Kein Zaehler am Gateway abrufbar")
        return data

    def update_scan_interval(self, seconds: int) -> None:
        """Update polling interval live (no HA restart)."""
        self.update_interval = timedelta(seconds=seconds)
        _LOGGER.info("Eltako scan interval updated to %s seconds", seconds)
