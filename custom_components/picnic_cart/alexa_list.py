"""Alexa-Liste beobachten und bei neuen Einträgen den Skill auf einem Echo starten."""
import asyncio
import logging
import time

from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event

from .pending import Pending

_LOGGER = logging.getLogger(__name__)
SETTLE_SECONDS = 2
GONE = (None, "unavailable", "unknown")
SPOKEN_AGE = 60       # Sekunden: so frisch muss der Sprachbefehl sein
ECHO_TRIES = 8        # so oft wird auf die Meldung "zuletzt angesprochen" gewartet
ECHO_PAUSE = 0.5


class AlexaList:
    def __init__(self, hass: HomeAssistant, list_id, player_id, skill_id):
        self.hass = hass
        self.list_id, self.player_id, self.skill_id = list_id, player_id, skill_id
        self.pending = Pending()
        self._lock = asyncio.Lock()

    async def _items(self):
        response = await self.hass.services.async_call(
            "todo", "get_items", {"entity_id": self.list_id, "status": ["needs_action"]},
            blocking=True, return_response=True)
        return response[self.list_id]["items"]

    def _spoken_echo(self):
        """Echo (Alexa Media Player), auf dem der Satz gerade gesagt wurde."""
        found = []
        for state in self.hass.states.async_all("media_player"):
            attrs = state.attributes
            stamp = attrs.get("last_called_timestamp")
            if (state.state not in GONE and attrs.get("last_called") and stamp
                    and time.time() - stamp / 1000 < SPOKEN_AGE
                    and "picknickkorb" in (attrs.get("last_called_summary") or "").lower()):
                found.append((stamp, state.entity_id))
        return max(found)[1] if found else None

    async def _target(self):
        # Die Meldung kommt kurz nach dem Listeneintrag; sonst der eingestellte Echo
        for attempt in range(ECHO_TRIES):
            echo = self._spoken_echo()
            if echo:
                return echo
            if attempt < ECHO_TRIES - 1:
                await asyncio.sleep(ECHO_PAUSE)
        return self.player_id

    async def async_start(self, entry):
        entry.async_on_unload(
            async_track_state_change_event(self.hass, [self.list_id], self._changed))
        state = self.hass.states.get(self.list_id)
        if state is not None and state.state not in GONE:
            await self._read(True)

    @callback
    def _changed(self, event: Event):
        old, new = event.data.get("old_state"), event.data.get("new_state")
        if new is None or new.state in GONE:
            return
        # Nach Neustart oder Ausfall nur den Stand merken, nicht nachfragen
        fresh = old is None or old.state in GONE
        self.hass.async_create_task(self._read(fresh))

    async def _read(self, baseline):
        async with self._lock:
            try:
                if not baseline:
                    await asyncio.sleep(SETTLE_SECONDS)
                items = await self._items()
                if baseline:
                    self.pending.baseline(items)
                    return
                if not self.pending.update(items) or self.pending.busy:
                    return
                self.pending.talking(True)
                player = await self._target()
                await self.hass.services.async_call(
                    "media_player", "play_media",
                    {"entity_id": player, "media_content_type": "skill",
                     "media_content_id": self.skill_id}, blocking=True)
            except Exception:  # noqa: BLE001 - darf die Integration nicht stören
                self.pending.talking(False)
                _LOGGER.exception("Alexa-Liste konnte nicht verarbeitet werden")

    async def async_remove_finished(self):
        for uid in self.pending.take_finished():
            try:
                await self.hass.services.async_call(
                    "todo", "remove_item", {"entity_id": self.list_id, "item": uid},
                    blocking=True)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Eintrag konnte nicht von der Alexa-Liste gestrichen werden")
