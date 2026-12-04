# Picnic Warenkorb für Home Assistant (auf Abruf)

> Inoffiziell und nicht von Picnic freigegeben. Nutzung auf eigenes Risiko (Kontosperre möglich).

Warenkorb, Suche, Stammartikel und Lieferung als Karte. Kein Polling, kein Bestellen.

## Installation (HACS / Marketplace)
1. Dieses Repository als benutzerdefiniertes Repository vom Typ "Integration" hinzufügen und herunterladen.
2. Home Assistant neu starten.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → "Picnic Warenkorb (auf Abruf)".
   Das Passwort wird nicht gespeichert, nur das Anmelde-Token.
4. Browser bzw. App-Cache neu laden. Die Karte wird automatisch eingebunden.

Die Standard-Integration "Picnic" nicht zusätzlich einrichten.

## Karte
```yaml
type: custom:ipad-picnic-card
# optional
favorites:
  - id: s1234567
    name: Hafermilch
    count: 2
```
Am besten in ein Popup oder eine eigene Ansicht legen, dann wird nur beim Öffnen geladen.

## Funktionen
- Reiter "Warenkorb" und "Aktuelle/Letzte Lieferung" (nur lesend)
- Suche mit Mengenerkennung ("zwei Vanillequark") und Mikrofonknopf: nutzt eine deutsche Assist-Pipeline mit Spracherkennung (z. B. die App "Whisper"), sonst die Spracherkennung des Browsers (nicht überall verfügbar)
- Stammartikel per Stern, bei passender Suche oben

## Alexa (optional)
Eigener Skill "Picknickkorb" mit Rückfrage bei Stammartikeln, siehe [alexa/ANLEITUNG.md](alexa/ANLEITUNG.md).

## Aktionen
`picnic_cart.get_cart`, `search`, `add_product`, `remove_product`, `set_favorite`,
`get_deliveries`, `get_delivery_state`

## Herkunft
Endpunkte nach [python-picnic-api2](https://github.com/codesalatdev/python-picnic-api) (Apache-2.0).

## Alexa-Liste mit Rückfrage (ab 0.8.0)

„Alexa, füge Äpfel zum Picknickkorb hinzu“: Home Assistant sieht den neuen Eintrag, startet den Skill auf dem angesprochenen Echo (sonst auf dem eingestellten), und Alexa fragt wie gewohnt nach. Erst nach „Ja“ kommt das Produkt in den Korb und der Eintrag wird gestrichen.

Voraussetzungen: eigene Liste in der Alexa-App, Alexa Media Player, Skill-ID. Einrichten unter Geräte & Dienste → Picnic Warenkorb → Konfigurieren. Bestehende Einträge werden nicht nachgefragt; neue nur bis zu 5 Minuten lang.
