# Alexa-Skill "Picknickkorb" einrichten

Ab Version 0.6.0. Der Skill bleibt im Entwicklungsmodus und wird nicht veröffentlicht.

1. https://developer.amazon.com/alexa/console/ask mit dem Amazon-Konto öffnen, an dem die Echos hängen.
2. **Create Skill**: Name `Picknickkorb`, Sprache `German (DE)`, Modell `Custom`, Hosting `Provision your own`, Vorlage `Start from Scratch`.
3. **Interaction Model → JSON Editor**: Inhalt von `de-DE.json` einfügen, speichern, **Build skill**.
4. **Endpoint → HTTPS**, Default Region: `https://DEINE-DOMAIN/api/picnic_cart/alexa`
   Zertifikatstyp bei Cloudflare in der Regel: "sub-domain of a domain that has a wildcard certificate".
5. Skill-ID kopieren (beginnt mit `amzn1.ask.skill.`).
6. In Home Assistant: Einstellungen → Geräte & Dienste → Picnic Warenkorb → **Konfigurieren** → Skill-ID eintragen.
7. In der Konsole unter **Test** auf `Development` stellen.

## Testsätze

1. "Alexa, packe Vanillequark in den Picknickkorb" (Wunschsatz, noch ungetestet)
2. "Alexa, suche Vanillequark im Picknickkorb"
3. "Alexa, öffne Picknickkorb", danach "packe Vanillequark"
4. "Alexa, frage Picknickkorb, was im Korb ist"

Alexa ändert den Korb nur nach "Ja" und bestellt nie.

## Sicherheit

Der Endpunkt ist ohne Anmeldung erreichbar. Er antwortet nur, wenn eine Skill-ID eingetragen ist,
und prüft Skill-ID, Zeitstempel, Amazon-Zertifikat und Signatur jeder Anfrage.
