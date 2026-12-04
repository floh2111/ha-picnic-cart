"""Neue Einträge der Alexa-Liste, zu denen Alexa noch fragen soll (reine Logik)."""
import re
import time

MAX_AGE = 300      # Sekunden: danach wird nicht mehr nachgefragt
SESSION = 45       # Sekunden Ruhe, bis ein offenes Gespräch als beendet gilt


class Pending:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.seen = None       # uids der Liste; None = noch kein Ausgangsstand
        self.waiting = {}      # uid -> (Text, Zeitpunkt)
        self.finished = []     # in den Korb gelegt, von der Liste zu streichen
        self.busy_until = 0.0

    def baseline(self, items):
        self.seen = {i["uid"] for i in items}
        self.waiting.clear()

    def update(self, items):
        """Gibt True zurück, wenn etwas Neues dazugekommen ist."""
        if self.seen is None:
            self.baseline(items)
            return False
        current = {i["uid"] for i in items}
        new = [i for i in items if i["uid"] not in self.seen]
        for item in new:
            # "füge Bananen bei Picknickkorb hinzu" landet als "bananen bei"
            text = re.sub(r"\s+bei$", "", (item.get("summary") or "").strip())
            self.waiting[item["uid"]] = (text, self.clock())
        for uid in list(self.waiting):
            if uid not in current:
                del self.waiting[uid]
        self.seen = current
        return bool(new)

    def next(self):
        for uid, (text, since) in list(self.waiting.items()):
            if self.clock() - since > MAX_AGE or len(text.strip()) < 2:
                del self.waiting[uid]
                continue
            return uid, text
        return None

    def done(self, uid, added):
        self.waiting.pop(uid, None)
        if added:
            self.finished.append(uid)

    def take_finished(self):
        finished, self.finished = self.finished, []
        return finished

    @property
    def busy(self):
        return self.clock() < self.busy_until

    def talking(self, active):
        self.busy_until = self.clock() + SESSION if active else 0.0
