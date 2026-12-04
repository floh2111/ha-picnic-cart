"""Kleiner Picnic-Client. Kein Hintergrundabruf, kein Bestellen.

Endpunkte und Antwortformat nach python-picnic-api2 (Apache-2.0),
https://github.com/codesalatdev/python-picnic-api
"""
import hashlib
import secrets
import time
from urllib.parse import quote

import requests

AGENT = "30100;1.252.0-#15626;"
TIMEOUT = 15


class PicnicError(Exception):
    pass


class PicnicAuthError(PicnicError):
    pass


class Picnic2FARequired(PicnicError):
    pass


class PicnicClient:
    def __init__(self, country="DE", token=None, device_id=None):
        self.base = f"https://storefront-prod.{country.lower()}.picnicinternational.com/api/15"
        self.device_id = device_id or secrets.token_hex(8).upper()
        self.token = token
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": "okhttp/4.9.0",
            "Content-Type": "application/json; charset=UTF-8",
            "x-picnic-agent": AGENT,
            "x-picnic-did": self.device_id,
        })

    def _request(self, method, path, data=None):
        headers = {"x-picnic-auth": self.token} if self.token else {}
        try:
            resp = self.session.request(
                method, self.base + path, json=data, headers=headers, timeout=TIMEOUT
            )
        except requests.RequestException as err:
            raise PicnicError(f"Picnic nicht erreichbar ({type(err).__name__})") from err
        self.token = resp.headers.get("x-picnic-auth") or self.token
        if resp.status_code == 401:
            raise PicnicAuthError("Anmeldung abgelaufen")
        if not resp.content:
            if resp.ok:
                return {}
            raise PicnicError(f"Picnic-Fehler HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as err:
            raise PicnicError(f"Unerwartete Antwort (HTTP {resp.status_code})") from err
        error = body.get("error") if isinstance(body, dict) else None
        if error:
            if error.get("code") in ("AUTH_ERROR", "AUTH_INVALID_CRED"):
                raise PicnicAuthError(error.get("message") or "Anmeldung fehlgeschlagen")
            raise PicnicError(error.get("message") or error.get("code") or "Picnic-Fehler")
        if not resp.ok:
            raise PicnicError(f"Picnic-Fehler HTTP {resp.status_code}")
        return body

    def login(self, username, password):
        self.token = None
        body = self._request("POST", "/user/login", {
            "key": username,
            "secret": hashlib.md5(password.encode()).hexdigest(),
            "client_id": 30100,
        })
        if body.get("second_factor_authentication_required") is True:
            raise Picnic2FARequired()
        if not self.token:
            raise PicnicAuthError("Kein Anmelde-Token erhalten")

    def send_code(self, channel):
        self._request("POST", "/user/2fa/generate", {"channel": channel})

    def verify_code(self, code):
        self._request("POST", "/user/2fa/verify", {"otp": code})

    def get_cart(self):
        return parse_cart(self._request("GET", "/cart"))

    def add(self, product_id, count):
        return parse_cart(self._request(
            "POST", "/cart/add_product", {"product_id": product_id, "count": count}))

    def remove(self, product_id, count):
        return parse_cart(self._request(
            "POST", "/cart/remove_product", {"product_id": product_id, "count": count}))

    def delivery_summaries(self):
        summaries = self._request("POST", "/deliveries/summary", [])
        if not isinstance(summaries, list):
            raise PicnicError("Lieferungen in unbekanntem Format")
        return summaries

    def delivery_open(self):
        """Nur die Übersicht: ist eine Lieferung noch nicht geliefert?"""
        return any(is_open(d) for d in self.delivery_summaries())

    def deliveries(self):
        """Offene Lieferungen, sonst die letzte gelieferte."""
        summaries = self.delivery_summaries()
        chosen = pick_deliveries(summaries)
        result = []
        for summary in chosen:
            delivery_id = str(summary.get("delivery_id") or summary.get("id") or "")
            if delivery_id.replace("-", "").isalnum():
                result.append(parse_delivery(self._request("GET", f"/deliveries/{delivery_id}")))
        return result

    def search(self, term, limit=12):
        page = self._request("GET", f"/pages/search-page-results?search_term={quote(term)}")
        return parse_search(page, limit)


def parse_cart(raw):
    if not isinstance(raw, dict) or "items" not in raw:
        raise PicnicError("Warenkorb in unbekanntem Format")
    items = []
    for line in raw.get("items") or []:
        for art in line.get("items") or []:
            decorators = art.get("decorators") or []
            qty = next((d.get("quantity") for d in decorators if d.get("type") == "QUANTITY"), 1)
            unavailable = any("UNAVAILABLE" in str(d.get("type", "")) for d in decorators)
            single = len(line.get("items") or []) == 1
            price = line.get("display_price") if single else art.get("price")
            items.append({
                "id": art.get("id"),
                "name": art.get("name"),
                "unit": art.get("unit_quantity"),
                "quantity": qty or 1,
                "price": price,
                "image_id": (art.get("image_ids") or [None])[0],
                "max": art.get("max_count"),
                "unavailable": unavailable,
            })
    total = raw.get("checkout_total_price")
    return {
        "items": items,
        "count": raw.get("total_count"),
        "total": total if total is not None else raw.get("total_price"),
    }


def parse_delivery(raw):
    """Nur Anzeigefelder; Zahlungsdaten werden bewusst verworfen."""
    orders = raw.get("orders") or []
    lines = [line for order in orders for line in order.get("items") or []]
    totals = [o.get("checkout_total_price", o.get("total_price")) for o in orders]
    slot, eta = raw.get("slot") or {}, raw.get("eta2") or {}
    return {
        "status": raw.get("status"),
        "window_start": slot.get("window_start"),
        "window_end": slot.get("window_end"),
        "eta_start": eta.get("start"),
        "eta_end": eta.get("end"),
        "total": sum(t for t in totals if t is not None) if totals else None,
        "items": parse_cart({"items": lines})["items"],
    }


def is_open(delivery):
    return delivery.get("status") not in (None, "COMPLETED", "CANCELLED")


def pick_deliveries(summaries):
    def start(d):
        return (d.get("slot") or {}).get("window_start") or d.get("creation_time") or ""

    current = sorted((d for d in summaries if is_open(d)), key=start)
    if current:
        return current[:3]
    done = [d for d in summaries if d.get("status") == "COMPLETED"]
    return [max(done, key=start)] if done else []


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def parse_search(page, limit=12):
    results, seen = [], set()
    for node in _walk(page):
        unit = node.get("sellingUnit")
        if node.get("type") != "SELLING_UNIT_TILE" or not isinstance(unit, dict):
            continue
        if not unit.get("id") or unit["id"] in seen:
            continue
        seen.add(unit["id"])
        results.append({
            "id": unit["id"],
            "name": unit.get("name"),
            "unit": unit.get("unit_quantity"),
            "price": unit.get("display_price"),
            "image_id": unit.get("image_id"),
        })
        if len(results) >= limit:
            break
    return results


class OnDemandCart:
    """Zwischenspeicher mit Bremse. Ruft nur ab, wenn jemand fragt."""

    def __init__(self, client, cache_s, force_s, search_gap_s, clock=time.monotonic):
        self.client = client
        self.cache_s, self.force_s, self.search_gap_s = cache_s, force_s, search_gap_s
        self.clock = clock
        self.cart = None
        self.fetched = 0.0
        self.fetched_wall = None
        self.last_search = None
        self.orders = None
        self.orders_fetched = 0.0
        self.state = None
        self.state_fetched = 0.0

    def _store(self, cart):
        self.cart = cart
        self.fetched = self.clock()
        self.fetched_wall = int(time.time())
        return self._result(False)

    def _result(self, cached):
        return {**self.cart, "fetched_at": self.fetched_wall, "cached": cached}

    def get(self, force=False):
        wait = self.force_s if force else self.cache_s
        if self.cart is not None and self.clock() - self.fetched < wait:
            return self._result(True)
        return self._store(self.client.get_cart())

    def change(self, method, product_id, count):
        try:
            cart = getattr(self.client, method)(product_id, count)
        except PicnicError:
            self.cart = None  # Stand unklar, beim nächsten Mal neu laden
            raise
        return self._store(cart)

    def delivery_state(self):
        if self.state is None or self.clock() - self.state_fetched >= self.cache_s:
            self.state = {"open": self.client.delivery_open()}
            self.state_fetched = self.clock()
        return self.state

    def deliveries(self):
        if self.orders is None or self.clock() - self.orders_fetched >= self.cache_s:
            self.orders = {"deliveries": self.client.deliveries(),
                           "fetched_at": int(time.time())}
            self.orders_fetched = self.clock()
        return self.orders

    def search(self, term):
        if self.last_search is not None and self.clock() - self.last_search < self.search_gap_s:
            raise PicnicError("Bitte kurz warten und erneut suchen")
        self.last_search = self.clock()
        return {"results": self.client.search(term)}
