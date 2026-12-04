"""Mengenerkennung und Stammartikel (reine Logik, ohne Home Assistant)."""
import re

NUMBERS = {
    "ein": 1, "eine": 1, "einen": 1, "einmal": 1, "zwei": 2, "zwo": 2, "zweimal": 2,
    "drei": 3, "dreimal": 3, "vier": 4, "viermal": 4, "fünf": 5, "fünfmal": 5,
    "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12,
}
FILLER = {"mal", "x", "×", "stück", "packung", "packungen", "becher"}


def parse_query(text):
    """"zwei Vanillequark." -> (2, "Vanillequark")"""
    words = text.strip().strip(".!?,").split()
    count = 1
    if len(words) > 1:
        first = words[0].lower()
        digits = re.fullmatch(r"(\d{1,2})[x×]?", first)
        number = int(digits.group(1)) if digits else NUMBERS.get(first)
        if number and 1 <= number <= 20:
            count, words = number, words[1:]
            if len(words) > 1 and words[0].lower() in FILLER:
                words = words[1:]
    return count, " ".join(words)


def _norm(text):
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def set_favorite(favorites, product_id, favorite, name=None, unit=None, image_id=None, keyword=None):
    """Ändert das Dict {Produkt-ID: Eintrag} direkt."""
    if not favorite:
        favorites.pop(product_id, None)
        return
    entry = favorites.get(product_id, {"keywords": []})
    entry.update({k: v for k, v in (("name", name), ("unit", unit), ("image_id", image_id)) if v})
    key = _norm(keyword)
    if key and key not in entry["keywords"]:
        entry["keywords"].append(key)
    favorites[product_id] = entry


def matches(entry, term):
    wanted = _norm(term)
    if not wanted:
        return False
    if wanted in entry.get("keywords", []):
        return True
    name = _norm(entry.get("name"))
    return all(_contains(name, _norm(word)) for word in term.split())


def _contains(name, word):
    """Auch zusammengesetzt: "vanillequark" passt auf "Fruchtquark Vanille"."""
    if word in name:
        return True
    return any(word[:cut] in name and word[cut:] in name for cut in range(4, len(word) - 3))


def merge(results, favorites, term):
    """Passende Stammartikel nach oben; fehlende werden als solche markiert."""
    found = {r["id"]: r for r in results}
    top = []
    for product_id, entry in favorites.items():
        if not matches(entry, term):
            continue
        if product_id in found:
            top.append({**found[product_id], "favorite": True})
        else:
            top.append({"id": product_id, "name": entry.get("name"), "unit": entry.get("unit"),
                        "image_id": entry.get("image_id"), "price": None,
                        "favorite": True, "not_found": True})
    top.sort(key=lambda r: r.get("not_found", False))
    used = {r["id"] for r in top}
    rest = [{**r, "favorite": r["id"] in favorites} for r in results if r["id"] not in used]
    return top + rest
