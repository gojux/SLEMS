# Wallbox mit evcc an SLEMS anbinden

[English](wallbox-evcc.md)

Diese Anleitung verbindet eine Wallbox, die von [evcc](https://evcc.io) gesteuert
wird, mit SLEMS. evcc kennt die Wallbox und das Fahrzeug, SLEMS entscheidet, wie
viel Leistung das Auto bekommt und woher sie kommt: aus dem PV-Überschuss, aus den
Batterien (nur so weit sie es sich leisten können) oder aus dem Netz.

## Vorteile

evcc allein lädt das Auto gut mit PV-Überschuss, kennt aber die Pläne von SLEMS
nicht. Zusammen:

- **Batterie und Auto regeln nicht gegeneinander.** Ohne Abstimmung sieht evcc
  das Laden der Hausbatterie als Überschuss oder ihr Entladen als Bezug, und
  zwei Regler kämpfen um dieselben Watt. Mit SLEMS gibt es einen Regler am
  Netzanschluss, der den Überschuss auf Batterien, Auto und andere Verbraucher
  verteilt.
- **Erst die Batterie, dann das Auto, wenn es sich ausgeht.** SLEMS weiß aus der
  PV-Prognose, ob die Batterien heute noch voll werden. Ist das gesichert,
  bekommt das Auto seinen Anteil; sonst haben die Batterien Vorrang. evcc allein
  arbeitet nur mit festen Ladezustands-Schwellen.
- **Die Batterie hilft nur mit Energie, die sie übrig hat.** Mit der
  Batterie-Unterstützung **Automatisch** lädt das Auto aus der Batterie nur so
  viel, wie bis zur nächsten PV-Ladung übrig bleibt, und das Haus kommt trotzdem
  durch die Nacht. Den Rest liefert das Netz.
- **Tagesziele mit Prognose.** Z. B. „10 kWh bis 7:00“: SLEMS lädt zuerst mit
  Überschuss und erst so spät wie nötig aus dem Netz, was noch fehlt.
- **Mittagsspitzen abfangen.** Bei einer Einspeisebegrenzung nimmt das
  angesteckte Auto die Spitzen auf, bevor PV abgeregelt wird.
- **Alles in einem Bild.** Energiefluss, Tagesdiagramm und Prognosen von SLEMS
  zeigen die Wallbox mit; ihre Ladungen verfälschen die Prognose des
  Hausverbrauchs nicht.

evcc bleibt dabei für das zuständig, was es am besten kann: die Wallbox selbst
und das Fahrzeug. Zwischen 1 und 3 Phasen schaltet evcc nur um, wenn es selbst
über das Laden entscheidet (Betriebsart B, siehe
[Wie die Teile zusammenspielen](#wie-die-teile-zusammenspielen)).

> Getestet mit evcc 0.316 und einer Demo-Wallbox, noch nicht mit einer echten
> Wallbox. Rückmeldungen bitte als [Issue](https://github.com/gojux/SLEMS/issues).

## Wie die Teile zusammenspielen

```
Home Assistant / SLEMS ──(Netz, PV, Batterien; nur lesend)──▶ evcc
SLEMS ──(Max. Ladestrom, Modus; über ha-evcc)──▶ evcc ──▶ Wallbox
```

- **evcc liest** Netzleistung, PV-Leistung und die Summe der Batterien aus den
  SLEMS-Sensoren in Home Assistant. Damit rechnen evcc und SLEMS mit denselben
  Werten. evcc steuert die Batterien **nicht**, das macht SLEMS.
- **SLEMS steuert** den Ladepunkt über die Home-Assistant-Integration
  [ha-evcc](https://github.com/marq24/ha-evcc): den **Max. Ladestrom** (ganze
  Ampere, abgerundet) und, wenn gewünscht, den **Modus** (`now` zum Laden, `off`
  zum Stoppen).

Es gibt zwei Betriebsarten:

| | **A: SLEMS steuert** | **B: evcc entscheidet, SLEMS begrenzt** |
|---|---|---|
| Start und Stopp | SLEMS über den evcc-Modus (`now` / `off`) | evcc selbst (z. B. Modus **Smart**) |
| Ladestrom | SLEMS | SLEMS begrenzt den Höchststrom, evcc regelt darunter |
| 1 oder 3 Phasen (Wallbox, die umschalten kann) | immer 3 Phasen, außer sie stehen in evcc fest auf 1 | evcc schaltet nach dem Überschuss um |
| Batterie-Unterstützung und Prognosen von SLEMS | wirken vollständig | wirken nur als Obergrenze |
| Ladepläne und Fahrzeuglogik von evcc | nicht nutzen (stattdessen ein Tagesziel in SLEMS) | bleiben nutzbar |

**Welche Betriebsart?**

- **A**, wenn SLEMS den ganzen Haushalt optimieren soll: Batterien,
  Einspeisegrenze, Preise und mehrere Verbraucher, mit dem Auto als einem
  davon. Nur einer regelt, und SLEMS kann das Laden einplanen (Tagesziel, das
  Auto als Puffer vor der Einspeisegrenze) und ganz stoppen.
- **B**, wenn das Auto die Hauptsache ist und du die Bedienung von evcc willst:
  Modi und Ladepläne in der evcc-App, Ziele nach Ladestand („80 % bis 7:00“),
  „jetzt schnell laden“ mit einem Knopf. Dafür regeln zwei Systeme am selben
  Zähler: evcc entscheidet selbst über Start und Stopp, SLEMS begrenzt nur.
  Will SLEMS nichts zuteilen, bleibt der kleinste Strom (z. B. 6 A, 1,4 kW
  einphasig, 4,1 kW dreiphasig); lädt evcc dann trotzdem, z. B. nach seinem
  Ladeplan, kommt der Strom aus dem Netz oder der Hausbatterie. Batterie und
  Auto können sich beim Überschuss gegenseitig ablösen, weil beide Regler auf
  dieselbe Netzleistung reagieren.

Auch Betriebsart A kennt ein Tagesziel nach Ladestand („80 % bis 7:00“, mit
dem Ladestand des Autos aus evcc) und **Sofort laden** mit voller Leistung.

**Phasen in Betriebsart A:** Im Modus **Schnell** (`now`) schaltet evcc eine
Wallbox, die umschalten kann, auf 3 Phasen und wechselt nicht nach dem
Überschuss; SLEMS schaltet die Phasen nicht selbst um. Das Laden mit Überschuss
beginnt damit erst ab 4,1 kW (6 A). Soll das Auto schon ab 1,4 kW laden, wähle
in evcc in den Einstellungen des Ladepunkts (Hauptansicht) bei **Phasen**
**1-phasig** aus; dann lädt es mit höchstens 3,7 kW (16 A), bis du wieder
**3-phasig** oder **automatischer Wechsel** auswählst. SLEMS folgt dem über die
**Entität der aktiven Phasen**.

## Voraussetzungen

- SLEMS mit der Steuerung **Stromvorgabe (A)** und Verbrauchertyp **Wallbox**.
- evcc ab Version 0.320, eingerichtet über die Weboberfläche, mit deiner Wallbox
  als Ladepunkt. Bis 0.319.1 konnte jede im Browser geöffnete Website evcc
  auslesen und Einstellungen ändern
  ([Sicherheitsmeldung](https://github.com/evcc-io/evcc/security/advisories/GHSA-whjp-9vmj-qjrc)).
- Home Assistant ist von evcc aus erreichbar, und du öffnest evcc im Browser
  über dieselbe Adresse, die evcc selbst verwendet (z. B. `http://192.168.1.20:7070`,
  nicht `localhost`). Sonst schlägt die Anmeldung an Home Assistant fehl.
- Den Marktplatz von Home Assistant (ab 2026.11, **Einstellungen →
  Marktplatz**) oder davor [HACS](https://hacs.xyz), um ha-evcc zu installieren.

## Schritt 1: evcc liest die Werte von SLEMS

In evcc über **Mehr** (unten rechts) → **Konfiguration**.

### Netzzähler

1. **Netzanschluss** → **Netzzähler hinzufügen**.
2. **Hersteller**: **Home Assistant**. evcc findet Home Assistant im Netzwerk
   selbst; sonst die Adresse eintragen.
3. **Verbindung vorbereiten** → **Mit … verbinden**. Ein neuer Tab öffnet die
   Anmeldung von Home Assistant; dort anmelden und den Zugriff für evcc
   erlauben, dann zurück zu evcc.

   ![evcc: Netzzähler mit Home Assistant verbinden](images/evcc_ha_connect_de.png)
   ![Home Assistant: Zugriff für evcc erlauben](images/evcc_ha_login_de.png)

4. Den Dialog erneut öffnen (Schritt 1–2), falls die Felder nicht erscheinen.
   **Leistungsentität**: **SLEMS Netzleistung** (`sensor.slems_grid_power`;
   positiv = Bezug, wie evcc es erwartet).
5. **prüfen** zeigt die aktuelle Leistung; dann **Speichern**.

   ![evcc: Netzzähler mit der SLEMS-Netzleistung](images/evcc_grid_de.png)

### PV

**PV & Batterie** → **PV oder Hausbatterie hinzufügen** → **PV-Anlage hinzufügen**, Titel
z. B. „PV“, Hersteller **Home Assistant**, **Leistungsentität**: **SLEMS
PV-Leistung** (`sensor.slems_pv_power`). **prüfen**, **Speichern**.

### Hausbatterie

**PV oder Hausbatterie hinzufügen** → **Hausbatterie hinzufügen**:

1. Titel z. B. „Hausbatterie (SLEMS)“, Hersteller **Home Assistant**.
2. **Leistungsentität**: **SLEMS Batterieleistung gesamt (Entladen positiv)**. evcc
   erwartet beim Entladen einen positiven Wert; der Sensor **Batterieleistung
   gesamt** hat das umgekehrte Vorzeichen und passt deshalb nicht. Die
   Entitäts-ID hängt von der Sprache von Home Assistant ab (z. B.
   `sensor.slems_batterieleistung_gesamt_entladen_positiv`).

   ![evcc: Hausbatterie mit der SLEMS-Batterieleistung](images/evcc_battery_top_de.png)

3. **Erweiterte Einstellungen anzeigen** → **Batterieladestand**: **SLEMS
   Ladezustand gesamt** (`sensor.slems_battery_state_of_charge_total`).
   Zusätzlich **Minimaler Ladestand (Entität)**: **SLEMS
   Minimaler Ladezustand gesamt** und **Maximaler Ladestand (Entität)**:
   **SLEMS Maximaler Ladezustand gesamt**. So kennt evcc den nutzbaren Bereich
   der Batterien, wie er in SLEMS eingestellt ist (über mehrere Batterien nach
   Kapazität gemittelt). Die Entitäts-IDs hängen von der Sprache von Home
   Assistant ab (z. B. `sensor.slems_minimaler_ladezustand_gesamt`).
4. **Alle Skript-Felder leer lassen** (**Normalbetrieb**, **Halten**, **Netzladung**
   …). Mit ihnen würde evcc die Batterie selbst steuern, und SLEMS und evcc
   würden gegeneinander regeln.

   ![evcc: Ladestand gesetzt, Skripte leer](images/evcc_battery_soc_de.png)

5. **prüfen**, **Speichern**.

   ![evcc: Prüfung erfolgreich](images/evcc_battery_status_de.png)

Zum Schluss evcc neu starten (Hinweis oben auf der Seite oder **System** → **Neu
starten**), damit die Zähler aktiv werden.

**Batterie-Einstellungen von evcc:** In Betriebsart A spielen **Vorrang** und
**Puffer** keine Rolle, weil SLEMS über Start und Stopp entscheidet. In
Betriebsart B nutzt evcc sie für seinen Smart-Modus. **Batterie-Boost** und die
Entladesperre nicht verwenden: Sie brauchen die Steuer-Skripte, und die Batterie
steuert SLEMS.

**Optimizer von evcc:** **Automatische Steuerung** aus lassen. Mit
**Hausbatterie** plant evcc Batteriemodi wie „Halten“ oder „Laden“, die ohne
Steuer-Skripte nichts bewirken, sein Plan stimmt dann nicht. Mit **Hausbatterie
& Ladepunkte** startet und stoppt evcc das Laden im Smart-Modus selbst; in
Betriebsart B würden dann zwei Planer über die Wallbox entscheiden. Betriebsart A
schaltet nur zwischen **Schnell** und **Aus**, die der Optimizer nicht ändert.

## Schritt 2: ha-evcc in Home Assistant

1. Im Marktplatz (oder in HACS) **evcc ☀️🚘 Solar Charging** (marq24/ha-evcc)
   installieren und Home Assistant neu starten.
2. **Einstellungen** → **Geräte & Dienste** → **Integration hinzufügen** → **evcc**.
3. **Deine lokale evcc-Server Adresse**: die Adresse von evcc mit Port, z. B.
   `http://192.168.1.20:7070`. WebSocket anlassen. Das Admin-Passwort braucht
   SLEMS nicht.

   ![Home Assistant: ha-evcc einrichten](images/ha_evcc_add_de.png)

Je Ladepunkt (hier „Garage“) entstehen u. a. **Max. Ladestrom**
(`select.evcc_garage_max_current`), **Modus** (`select.evcc_garage_mode`),
**Phasen in Verwendung** (`sensor.evcc_garage_phases_active`), **Ladeleistung**
(`sensor.evcc_garage_charge_power`) sowie **Geladen (Gesamt)** bzw.
**Ladeenergie**.

## Schritt 3: die Wallbox als Verbraucher in SLEMS

**Einstellungen** → **Geräte & Dienste** → **SLEMS** → **Verbraucher hinzufügen**.

1. **Verbraucher** (Typ und Gerät)
   - **Typ**: **Wallbox (Elektroauto)**.
   - **Gerät**: der Ladepunkt (z. B. **Garage**; mit nur einem Ladepunkt und
     ha-evcc vor 2026.12.4 das evcc-Gerät). SLEMS schlägt daraus die
     Entitäten der nächsten Schritte vor; prüfe sie wie unten beschrieben.

2. **Verbraucher**
   - **Leistungssensor**: **Ladeleistung** des Ladepunkts.
   - **Energiesensor**: **Geladen (Gesamt)** des Ladepunkts (Zählerstand der
     Wallbox, bis ha-evcc 2026.9 **Netzbezug**); hat deine Wallbox keinen
     eigenen Zähler, **Ladeenergie**.
   - **Im Smart Meter enthalten**: an.
   - **Steuerung**: **Stromvorgabe (A)**.

   ![SLEMS: Wallbox als Verbraucher](images/slems_wallbox_step1_de.png)

3. **Steuerung**
   - **Steuer-Entität**: **Max. Ladestrom** des Ladepunkts.
   - **Mindeststrom** / **Höchststrom**: wie in evcc (meist 6 / 16 A).
   - **Phasen**: wie die Wallbox angeschlossen ist (meist 3).
   - **Entität der aktiven Phasen**: **Phasen in Verwendung**. Schaltet evcc
     zwischen 1 und 3 Phasen um, folgt SLEMS dem (in Betriebsart A schaltet
     evcc nicht von selbst um, siehe
     [Wie die Teile zusammenspielen](#wie-die-teile-zusammenspielen)).
   - **Start/Stopp-Entität**: Betriebsart A: **Modus** des Ladepunkts
     (vorgeschlagen); Betriebsart B: leeren.
   - **Mindestlaufzeit** / **Mindestpause**: 5 Minuten sind vorgegeben, damit die
     Wallbox bei Wolken nicht ständig startet und stoppt.
   - **Ladestand des Fahrzeugs**: **Fahrzeug Ladestand** des Ladepunkts
     (vorgeschlagen). evcc kennt ihn, wenn das Auto in evcc mit seiner
     Anbindung (Cloud des Herstellers) eingerichtet ist, und weiß, welches Auto
     angesteckt ist. Nach dem Abstecken setzt evcc ihn auf 0 %, bis es den
     Ladestand des nächsten Autos gelesen hat; SLEMS wertet 0 % als unbekannt
     und plant ein Tagesziel nach Ladestand erst mit dem echten Wert.
   - **Batteriekapazität des Autos**: für ein Tagesziel nach Ladestand, z. B.
     60 kWh.
   - **Auto angesteckt**: **Verbunden** des Ladepunkts (vorgeschlagen). Ohne
     Auto steuert SLEMS die Wallbox nicht und plant nichts für sie ein.

   ![SLEMS: Stromvorgabe über ha-evcc](images/slems_wallbox_step2_de.png)

4. **Optionen für Start und Stopp** (nur Betriebsart A, vorgeschlagen): **Option für ein**:
   **now**, **Option für aus**: **off**.

   ![SLEMS: Modus now / off](images/slems_wallbox_step3_de.png)

## Schritt 4: prüfen und einstellen

Im SLEMS-Dashboard unter **Verbraucher** zeigt die Karte der Wallbox die gemessene
und die geplante Leistung mit Strom und Phasen, z. B. **10.440 W (15 A, 3
Phasen)**.

![SLEMS: Karte der Wallbox](images/slems_wallbox_card_de.png)

Eingestellt wird im Reiter **Einstellungen** unter **Verbraucher** › die Wallbox
(**Sofort laden** ist auf ihrer Karte):

- **Batterie-Unterstützung**: Für eine Wallbox ist **Automatisch** vorgegeben. Die
  Batterien decken das Laden nur mit dem Spielraum, den sie bis zur nächsten
  Ladung aus PV übrig haben; den Rest liefert das Netz. **Nie** lädt das Auto ohne
  Überschuss nur aus dem Netz, **Immer** auch aus den Batterien. Siehe
  [Batterie-Unterstützung](guide/consumers.de.md#batterie-unterstützung).
- **Tagesziel** statt Ladeplan in evcc (Betriebsart A): z. B. **Ladestand** 80 %
  oder **Energie** 10 kWh bis 07:00 mit Quelle **Überschuss + Batterie + Netz**. SLEMS lädt zuerst mit
  Überschuss und rechtzeitig aus dem Netz, was noch fehlt. Siehe
  [Tagesziel](guide/consumers.de.md#tagesziel).
- **Sofort laden** statt evcc-Modus **Schnell** (Betriebsart A): lädt mit voller
  Leistung, bis das Auto abgesteckt wird oder den Ladestand **Sofort laden
  bis** erreicht. Siehe [Auto an der Wallbox](guide/consumers.de.md#auto-an-der-wallbox).
- **Einspeisebegrenzung**: Mit dem Einsatz **Unterstützend** nimmt die Wallbox
  Mittagsspitzen auf, wenn ein Auto angesteckt ist.

## Was SLEMS genau tut

- Es plant die Wallbox in Watt (Strom × 230 V × aktive Phasen) und sendet ganze
  Ampere, abgerundet, damit die Ladung im geplanten Rahmen bleibt. Ein Ampere sind
  230 W je Phase; bei 3 Phasen beginnt das Laden erst ab 6 A = 4,1 kW Überschuss,
  bei 1 Phase ab 1,4 kW. In Betriebsart A sind es immer 3 Phasen, solange die
  Phasen in evcc nicht fest auf 1 stehen.
- Unter dem Mindeststrom stoppt es: Betriebsart A setzt den Modus auf `off`,
  Betriebsart B setzt den kleinsten Strom, und evcc entscheidet selbst.
- Ist das Auto nicht angesteckt (**Auto angesteckt**), steuert SLEMS die
  Wallbox nicht und plant nichts für sie ein. Ist das Auto voll, nimmt die
  Wallbox nichts ab; SLEMS erkennt das wie bei anderen Verbrauchern und gibt
  die Leistung den Batterien.

## Fehlersuche

- **evcc meldet nach der Anmeldung einen Fehler oder fragt erneut nach dem
  Passwort**: evcc im Browser über dieselbe Adresse öffnen, die evcc selbst nutzt
  (IP statt `localhost`), und die Verbindung erneut herstellen.
- **Die Felder für Entities erscheinen nach der Anmeldung nicht**: den Dialog
  schließen und erneut öffnen.
- **Die Batterieleistung in evcc hat das falsche Vorzeichen**: Es muss der Sensor
  **Batterieleistung gesamt (Entladen positiv)** sein.
- **SLEMS startet die Wallbox nicht**: Reicht der Überschuss für den
  Mindeststrom (3 Phasen: 4,1 kW; in Betriebsart A lädt auch eine Wallbox, die
  umschalten kann, mit 3 Phasen)? Läuft noch die Mindestpause? Steht die
  Batterie-Unterstützung auf **Nie** und es gibt keinen Überschuss?
