"""Anmeldung inkl. 2-Faktor-Code. Das Passwort wird nicht gespeichert."""
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import (EntitySelector, EntitySelectorConfig,
                                            SelectSelector, SelectSelectorConfig,
                                            TextSelector, TextSelectorConfig,
                                            TextSelectorType)

from .api import Picnic2FARequired, PicnicAuthError, PicnicClient, PicnicError
from .const import (CONF_ALEXA_LIST, CONF_ALEXA_PLAYER, CONF_COUNTRY, CONF_DEVICE_ID,
                    CONF_SKILL_ID, CONF_TOKEN, DOMAIN)

USER_SCHEMA = vol.Schema({
    vol.Required("username"): TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL)),
    vol.Required("password"): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
    vol.Required(CONF_COUNTRY, default="DE"): SelectSelector(
        SelectSelectorConfig(options=["DE", "NL", "FR"])),
})


class PicnicCartFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return PicnicOptionsFlow()

    def __init__(self):
        self._client = None
        self._country = "DE"

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            self._country = user_input[CONF_COUNTRY]
            device_id = None
            if self.source == config_entries.SOURCE_REAUTH:
                device_id = self._get_reauth_entry().data[CONF_DEVICE_ID]
            self._client = PicnicClient(self._country, device_id=device_id)
            try:
                await self.hass.async_add_executor_job(
                    self._client.login, user_input["username"], user_input["password"])
            except Picnic2FARequired:
                return await self.async_step_channel()
            except PicnicAuthError:
                errors["base"] = "invalid_auth"
            except PicnicError:
                errors["base"] = "cannot_connect"
            else:
                return self._finish()
        return self.async_show_form(step_id="user", data_schema=USER_SCHEMA, errors=errors)

    async def async_step_channel(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(
                    self._client.send_code, user_input["channel"])
            except PicnicError:
                errors["base"] = "cannot_connect"
            else:
                return await self.async_step_code()
        schema = vol.Schema({vol.Required("channel", default="SMS"): SelectSelector(
            SelectSelectorConfig(options=["SMS", "EMAIL"]))})
        return self.async_show_form(step_id="channel", data_schema=schema, errors=errors)

    async def async_step_code(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(
                    self._client.verify_code, user_input["code"].strip())
            except PicnicError:
                errors["base"] = "invalid_code"
            else:
                return self._finish()
        return self.async_show_form(
            step_id="code", data_schema=vol.Schema({vol.Required("code"): str}), errors=errors)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_user()

    def _finish(self):
        data = {CONF_COUNTRY: self._country, CONF_TOKEN: self._client.token,
                CONF_DEVICE_ID: self._client.device_id}
        if self.source == config_entries.SOURCE_REAUTH:
            return self.async_update_reload_and_abort(self._get_reauth_entry(), data=data)
        return self.async_create_entry(title="Picnic Warenkorb", data=data)


class PicnicOptionsFlow(config_entries.OptionsFlowWithReload):
    """Skill-ID für Alexa (leer = Zugang aus), optional Liste und Echo für Rückfragen."""

    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            skill_id = user_input.get(CONF_SKILL_ID, "").strip()
            if skill_id and not skill_id.startswith("amzn1.ask.skill."):
                errors["base"] = "invalid_skill_id"
            else:
                return self.async_create_entry(data={
                    CONF_SKILL_ID: skill_id,
                    **{k: user_input[k] for k in (CONF_ALEXA_LIST, CONF_ALEXA_PLAYER)
                       if user_input.get(k)}})
        schema = vol.Schema({
            vol.Optional(CONF_SKILL_ID): str,
            vol.Optional(CONF_ALEXA_LIST): EntitySelector(EntitySelectorConfig(domain="todo")),
            vol.Optional(CONF_ALEXA_PLAYER): EntitySelector(
                EntitySelectorConfig(domain="media_player")),
        })
        return self.async_show_form(
            step_id="init", errors=errors,
            data_schema=self.add_suggested_values_to_schema(schema, self.config_entry.options))
