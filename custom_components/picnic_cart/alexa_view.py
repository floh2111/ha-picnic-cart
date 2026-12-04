"""Öffentlicher Endpunkt für den eigenen Alexa-Skill. Ohne Skill-ID abgeschaltet."""
import json
import logging

from aiohttp import web

from homeassistant.components.http import HomeAssistantView

from .alexa_verify import AlexaRejected, Verifier, check_request
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)
ALEXA_URL = f"/api/{DOMAIN}/alexa"
MAX_BODY = 65536


class PicnicAlexaView(HomeAssistantView):
    url = ALEXA_URL
    name = f"api:{DOMAIN}:alexa"
    requires_auth = False  # Alexa meldet sich nicht an, geprüft wird die Signatur

    def __init__(self, hass):
        self.hass = hass
        self.verifier = Verifier()

    async def post(self, request):
        runtime = self.hass.data.get(DOMAIN)
        skill_id = runtime["skill_id"]() if runtime else None
        if not skill_id:
            return web.Response(status=404)
        if (request.content_length or 0) > MAX_BODY:
            return web.Response(status=413)
        body = await request.read()
        try:
            if len(body) > MAX_BODY:
                raise AlexaRejected("Anfrage zu groß")
            payload = json.loads(body)
            check_request(payload, skill_id)
            await self.hass.async_add_executor_job(
                self.verifier.check_signature,
                request.headers.get("SignatureCertChainUrl"),
                request.headers.get("Signature-256"), body)
        except (AlexaRejected, ValueError) as err:
            _LOGGER.warning("Alexa-Anfrage abgelehnt: %s", err)
            return web.Response(status=400)
        return self.json(await runtime["handle"](payload))
