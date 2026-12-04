"""Picnic-Warenkorb auf Abruf: keine Entitäten, kein Polling, kein Bestellen."""
import asyncio
from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .alexa_dialog import handle as alexa_handle, say
from .alexa_list import AlexaList
from .alexa_view import PicnicAlexaView
from .api import OnDemandCart, PicnicAuthError, PicnicClient, PicnicError
from .favorites import merge, parse_query, set_favorite
from .const import (CACHE_SECONDS, CONF_ALEXA_LIST, CONF_ALEXA_PLAYER, CONF_COUNTRY, CONF_DEVICE_ID, CONF_SKILL_ID, CONF_TOKEN,
                    DOMAIN, FORCE_SECONDS, SEARCH_GAP_SECONDS)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

CHANGE_SCHEMA = vol.Schema({
    vol.Required("product_id"): vol.All(cv.string, vol.Match(r"^[A-Za-z0-9_-]+$")),
    vol.Optional("count", default=1): vol.All(vol.Coerce(int), vol.Range(min=1, max=50)),
})
SERVICES = ("get_cart", "search", "add_product", "remove_product", "set_favorite",
            "get_deliveries", "get_delivery_state")
FAVORITE_SCHEMA = vol.Schema({
    vol.Required("product_id"): vol.All(cv.string, vol.Match(r"^[A-Za-z0-9_-]+$")),
    vol.Optional("favorite", default=True): cv.boolean,
    vol.Optional("name"): vol.Any(None, cv.string),
    vol.Optional("unit"): vol.Any(None, cv.string),
    vol.Optional("image_id"): vol.Any(None, cv.string),
    vol.Optional("keyword"): vol.Any(None, cv.string),
})


CARD_URL = f"/{DOMAIN}/ipad-picnic-card.js"


async def async_setup(hass: HomeAssistant, config) -> bool:
    """Karte mitliefern, damit keine Ressource von Hand nötig ist."""
    path = Path(__file__).parent / "frontend" / "ipad-picnic-card.js"
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), False)])
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
    hass.http.register_view(PicnicAlexaView(hass))
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    client = PicnicClient(entry.data[CONF_COUNTRY], entry.data[CONF_TOKEN],
                          entry.data[CONF_DEVICE_ID])
    store = OnDemandCart(client, CACHE_SECONDS, FORCE_SECONDS, SEARCH_GAP_SECONDS)
    lock = asyncio.Lock()
    storage = Store(hass, 1, f"{DOMAIN}.favorites")
    favorites = await storage.async_load() or {}

    def with_favorites(cart):
        return {**cart, "favorite_ids": list(favorites)}

    async def run(func, *args):
        async with lock:
            try:
                return await hass.async_add_executor_job(func, *args)
            except PicnicAuthError as err:
                entry.async_start_reauth(hass)
                raise HomeAssistantError(
                    "Picnic-Anmeldung abgelaufen. Bitte unter Geräte & Dienste neu anmelden."
                ) from err
            except PicnicError as err:
                raise HomeAssistantError(str(err)) from err
            finally:
                if client.token and client.token != entry.data[CONF_TOKEN]:
                    hass.config_entries.async_update_entry(
                        entry, data={**entry.data, CONF_TOKEN: client.token})

    # Optional: neue Einträge einer Alexa-Liste, Alexa fragt dann selbst nach
    options = entry.options
    watcher = None
    if all(options.get(k) for k in (CONF_ALEXA_LIST, CONF_ALEXA_PLAYER, CONF_SKILL_ID)):
        watcher = AlexaList(hass, options[CONF_ALEXA_LIST], options[CONF_ALEXA_PLAYER],
                            options[CONF_SKILL_ID])
        await watcher.async_start(entry)

    async def alexa(payload):
        try:
            return await run(alexa_handle, payload, store, dict(favorites),
                             watcher.pending if watcher else None)
        except HomeAssistantError as err:
            return say(f"Das hat nicht geklappt. {err}")
        finally:
            if watcher and watcher.pending.finished:
                hass.async_create_task(watcher.async_remove_finished())

    hass.data[DOMAIN] = {"handle": alexa,
                         "skill_id": lambda: entry.options.get(CONF_SKILL_ID)}

    async def get_cart(call: ServiceCall):
        return with_favorites(await run(store.get, call.data["force"]))

    async def search(call: ServiceCall):
        count, term = parse_query(call.data["query"])
        if len(term) < 2:
            raise HomeAssistantError("Suchbegriff zu kurz")
        found = await run(store.search, term)
        return {"query": term, "count": count,
                "results": merge(found["results"], favorites, term)}

    async def add_product(call: ServiceCall):
        return with_favorites(
            await run(store.change, "add", call.data["product_id"], call.data["count"]))

    async def remove_product(call: ServiceCall):
        return with_favorites(
            await run(store.change, "remove", call.data["product_id"], call.data["count"]))

    async def get_deliveries(call: ServiceCall):
        return with_favorites(await run(store.deliveries))

    hass.services.async_register(
        DOMAIN, "get_deliveries", get_deliveries, schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY)

    async def get_delivery_state(call: ServiceCall):
        return await run(store.delivery_state)

    hass.services.async_register(
        DOMAIN, "get_delivery_state", get_delivery_state, schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY)

    async def favorite(call: ServiceCall):
        set_favorite(favorites, **call.data)
        await storage.async_save(favorites)
        return {"favorite_ids": list(favorites)}

    hass.services.async_register(
        DOMAIN, "set_favorite", favorite, schema=FAVORITE_SCHEMA,
        supports_response=SupportsResponse.OPTIONAL)
    hass.services.async_register(
        DOMAIN, "get_cart", get_cart,
        schema=vol.Schema({vol.Optional("force", default=False): cv.boolean}),
        supports_response=SupportsResponse.ONLY)
    hass.services.async_register(
        DOMAIN, "search", search,
        schema=vol.Schema({vol.Required("query"): vol.All(cv.string, vol.Length(min=2, max=80))}),
        supports_response=SupportsResponse.ONLY)
    for name, handler in (("add_product", add_product), ("remove_product", remove_product)):
        hass.services.async_register(
            DOMAIN, name, handler, schema=CHANGE_SCHEMA,
            supports_response=SupportsResponse.OPTIONAL)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.pop(DOMAIN, None)
    for name in SERVICES:
        hass.services.async_remove(DOMAIN, name)
    return True
