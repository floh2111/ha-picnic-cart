"""Alexa-Gespräch (reine Logik). Nichts wird ohne "Ja" geändert, nie bestellt."""
import re

from .favorites import NUMBERS, matches, merge, parse_query

MAX_OFFERS = 5
LEADING = {"den", "die", "das", "dem", "noch", "etwas", "mal", "bitte", "mir"}
TRAILING = (" in den picknickkorb", " in den picknick korb", " in den warenkorb",
            " in den korb", " aus dem picknickkorb", " aus dem warenkorb",
            " aus dem korb", " in picknickkorb", " im picknickkorb", " bitte")


def clean(text):
    """Füllwörter entfernen, Menge erkennen: "noch zwei Butter bitte" -> (2, "Butter", True)"""
    text = " ".join((text or "").split()).strip(".!?, ")
    changed = True
    while changed:
        changed = False
        for tail in TRAILING:
            if text.lower().endswith(tail):
                text, changed = text[:-len(tail)], True
    words = text.split()
    while len(words) > 1 and words[0].lower() in LEADING:
        words = words[1:]
    first = words[0].lower() if words else ""
    count, term = parse_query(" ".join(words))
    given = bool(term) and term.split()[0].lower() != first
    words = term.split()
    while len(words) > 1 and words[0].lower() in LEADING:
        words = words[1:]
    return count, " ".join(words), given


def say(text, keep=False, attributes=None, reprompt=None):
    response = {"outputSpeech": {"type": "PlainText", "text": text},
                "shouldEndSession": not keep}
    if keep:
        response["reprompt"] = {"outputSpeech": {"type": "PlainText", "text": reprompt or text}}
    return {"version": "1.0", "sessionAttributes": attributes or {}, "response": response}


def spoken_price(cents):
    if cents is None:
        return ""
    euros, rest = divmod(int(cents), 100)
    if not euros:
        return f"{rest} Cent"
    return f"{euros} Euro {rest}" if rest else f"{euros} Euro"


def _offer(item):
    return {k: item.get(k) for k in ("id", "name", "unit", "price", "favorite", "quantity")}


def _label(item):
    return " ".join(p for p in (item.get("name"), item.get("unit")) if p)


def ask_add(state):
    item = state["queue"][0]
    count = f"{state['count']} mal " if state["count"] > 1 else ""
    price = spoken_price(item.get("price"))
    price = f" für {price}" if price else ""
    if item.get("favorite"):
        text = f"Soll ich {count}{_label(item)} nehmen, den Artikel, den du immer kaufst?"
    else:
        text = f"Ich habe {_label(item)}{price} gefunden. Soll ich {count or 'das '}in den Korb legen?"
    return say(text, True, state, "Ja oder nein?")


def _search_offers(term, cart, favorites, exclude):
    found = cart.search(term)["results"]
    return [_offer(r) for r in merge(found, favorites, term)
            if not r.get("not_found") and r["id"] not in exclude]


def start_add(spoken, cart, favorites):
    count, term, _ = clean(spoken)
    if len(term) < 2:
        return say("Was soll ich in den Picknickkorb legen?", True)
    # Stammartikel sofort anbieten, gesucht wird erst bei "nein"
    queue = [_offer({"id": pid, **entry, "favorite": True})
             for pid, entry in favorites.items() if matches(entry, term)]
    state = {"flow": "add", "term": term, "count": count, "queue": queue,
             "offered": 0, "searched": False}
    if not queue:
        state["queue"] = _search_offers(term, cart, favorites, set())[:MAX_OFFERS]
        state["searched"] = True
    if not state["queue"]:
        return say(f"Zu {term} habe ich bei Picnic nichts gefunden.")
    return ask_add(state)


def next_add(state, cart, favorites):
    done = state["queue"].pop(0)
    state["offered"] += 1
    if not state["queue"] and not state["searched"]:
        exclude = {pid for pid, e in favorites.items() if matches(e, state["term"])} | {done["id"]}
        state["queue"] = _search_offers(state["term"], cart, favorites, exclude)
        state["searched"] = True
    if not state["queue"] or state["offered"] >= MAX_OFFERS:
        return say("Dann lege ich nichts in den Korb. Schau am besten auf dem iPad nach.")
    return ask_add(state)


def ask_remove(state):
    item = state["queue"][0]
    return say(f"Soll ich {state['count_for'][item['id']]} mal {_label(item)} entfernen?",
               True, state, "Ja oder nein?")


def start_remove(spoken, cart, favorites):
    count, term, given = clean(spoken)
    if len(term) < 2:
        return say("Was soll ich aus dem Picknickkorb nehmen?", True)
    items = cart.get(True)["items"]
    queue = [_offer(i) for i in items
             if matches({**i, "keywords": favorites.get(i["id"], {}).get("keywords", [])}, term)]
    if not queue:
        return say(f"{term} habe ich im Korb nicht gefunden.")
    queue = queue[:MAX_OFFERS]
    amounts = {i["id"]: min(count, i["quantity"]) if given else i["quantity"] for i in queue}
    return ask_remove({"flow": "remove", "queue": queue, "count_for": amounts})


def read_cart(cart):
    data = cart.get(True)
    items = data["items"]
    if not items:
        return say("Dein Picknickkorb ist leer.")
    parts = [f"{i['quantity']} mal {i['name']}" for i in items[:8]]
    more = f" und {len(items) - 8} weitere Artikel" if len(items) > 8 else ""
    total = spoken_price(data.get("total"))
    total = f" Zusammen {total}." if total else ""
    return say(f"Im Korb sind: {', '.join(parts)}{more}.{total}")


def answer(yes, state, cart, favorites):
    if not state.get("queue"):
        return say("Was soll ich in den Picknickkorb legen?", True)
    item = state["queue"][0]
    if state.get("flow") == "add":
        if not yes:
            return next_add(state, cart, favorites)
        cart.change("add", item["id"], state["count"])
        count = f"{state['count']} mal " if state["count"] > 1 else ""
        return say(f"Okay, {count}{item['name']} liegt im Picknickkorb.")
    if yes:
        cart.change("remove", item["id"], state["count_for"][item["id"]])
        return say(f"Okay, ich habe {item['name']} entfernt.")
    state["queue"].pop(0)
    return ask_remove(state) if state["queue"] else say("Okay, ich lasse alles im Korb.")


def spoken_reply(text):
    """"ja, drei mal" -> (True, 3), "nein danke" -> (False, None), sonst None."""
    words = re.sub(r"[.,!?]", " ", (text or "").lower()).split()
    if not words:
        return None
    first, rest = words[0], [w for w in words[1:] if w not in ("bitte", "gerne", "danke", "mal", "x", "stück")]
    if first in ("nein", "nee"):
        return None if rest else (False, None)
    if first not in ("ja", "jawohl", "jo"):
        return None
    if not rest:
        return True, None
    if len(rest) != 1:
        return None
    number = re.sub(r"(?<=.)(mal|x)$", "", rest[0])
    count = int(number) if number.isdigit() else NUMBERS.get(number)
    return (True, count) if count and 1 <= count <= 20 else None


def _as_answer(payload):
    """Alexa hält "ja, drei mal" für einen Artikel; offene Frage damit beantworten."""
    request = payload["request"]
    intent = request.get("intent") or {}
    session = payload.get("session") or {}
    state = session.get("attributes") or {}
    if intent.get("name") != "AddIntent" or not state.get("queue"):
        return payload
    reply = spoken_reply(((intent.get("slots") or {}).get("artikel") or {}).get("value"))
    if reply is None:
        return payload
    yes, count = reply
    if count:
        if state.get("flow") == "add":
            state = {**state, "count": count}
        else:
            item = state["queue"][0]["id"]
            amounts = state["count_for"]
            state = {**state, "count_for": {**amounts, item: min(count, amounts[item])}}
    name = "AMAZON.YesIntent" if yes else "AMAZON.NoIntent"
    return {**payload, "session": {**session, "attributes": state},
            "request": {**request, "intent": {"name": name}}}


def _speech(response):
    return response["response"]["outputSpeech"]["text"]


def ask_pending(pending, cart, favorites, before=""):
    """Zum nächsten neuen Listeneintrag fragen. None, wenn nichts wartet."""
    while True:
        entry = pending.next()
        if not entry:
            return None
        uid, text = entry
        response = start_add(text, cart, favorites)
        spoken = f"{before} {_speech(response)}".strip()
        if response["response"]["shouldEndSession"]:   # nichts gefunden
            pending.done(uid, False)
            before = spoken
            if not pending.next():
                return say(spoken)
            continue
        state = {**response["sessionAttributes"], "uid": uid}
        return say(spoken, True, state, "Ja oder nein?")


def handle(payload, cart, favorites, pending=None):
    """cart: OnDemandCart, favorites: Dict {Produkt-ID: Eintrag}, pending: Alexa-Liste."""
    payload = _as_answer(payload)
    if pending is None:
        return _handle(payload, cart, favorites)
    request = payload["request"]
    state = (payload.get("session") or {}).get("attributes") or {}
    name = (request.get("intent") or {}).get("name")
    if request["type"] == "LaunchRequest":
        response = ask_pending(pending, cart, favorites)
        if response is None:
            response = _handle(payload, cart, favorites)
    else:
        response = _handle(payload, cart, favorites)
        uid = state.get("uid")
        if uid and name in ("AMAZON.YesIntent", "AMAZON.NoIntent"):
            if response["response"]["shouldEndSession"]:
                pending.done(uid, name == "AMAZON.YesIntent")
                try:
                    following = ask_pending(pending, cart, favorites, _speech(response))
                except Exception:  # das Erledigte trotzdem bestätigen
                    following = None
                response = following or response
            else:
                response["sessionAttributes"]["uid"] = uid
        elif uid and name in ("AMAZON.StopIntent", "AMAZON.CancelIntent"):
            pending.waiting.clear()
        elif uid and request["type"] == "SessionEndedRequest":
            pending.done(uid, False)
    pending.talking(not response["response"].get("shouldEndSession", True))
    return response


def _handle(payload, cart, favorites):
    request = payload["request"]
    state = (payload.get("session") or {}).get("attributes") or {}
    if request["type"] == "SessionEndedRequest":
        return {"version": "1.0", "response": {}}
    if request["type"] == "LaunchRequest":
        return say("Was soll ich in den Picknickkorb legen?", True)
    intent = request.get("intent") or {}
    name = intent.get("name")
    spoken = ((intent.get("slots") or {}).get("artikel") or {}).get("value")
    if name == "AddIntent":
        return start_add(spoken, cart, favorites)
    if name == "RemoveIntent":
        return start_remove(spoken, cart, favorites)
    if name == "CartIntent":
        return read_cart(cart)
    if name in ("AMAZON.YesIntent", "AMAZON.NoIntent"):
        return answer(name == "AMAZON.YesIntent", state, cart, favorites)
    if name in ("AMAZON.StopIntent", "AMAZON.CancelIntent"):
        return say("Okay.")
    return say("Sag zum Beispiel: packe Vanillequark. Oder: was ist im Korb?", True, state)
