# Dashboard

[Zurück zur README](../../README.de.md#dashboard) · [English](dashboard.md)

<!-- toc -->

- [Übersicht](#übersicht)
- [Reiter Batterien](#reiter-batterien)
- [Reiter Verbraucher](#reiter-verbraucher)
- [Reiter Historie](#reiter-historie)
- [Simulation](#simulation)
- [Reiter Einstellungen](#reiter-einstellungen)
  - [Assistent](#assistent)
- [Bedienung des Dashboards](#bedienung-des-dashboards)

<!-- /toc -->

SLEMS fügt der Seitenleiste von Home Assistant den Eintrag **SLEMS** hinzu.

## Übersicht

![Prognose-Diagramm an einem Wintertag: Netzbezug unter der Nulllinie, geplante Last der Verbraucher am Mittag, Grenze Bezugsspitzen](../images/dashboard_forecast_chart_de.png)

- **Energiefluss** zwischen Netz, PV, Haus, jeder Batterie (mit ihrem
  Ladezustand) und den Verbrauchern; die animierten Punkte laufen in
  Flussrichtung, je höher die Leistung, desto schneller und auf einer dickeren
  Linie. Das SLEMS-Logo in der Mitte öffnet ein Menü: den
  [Schlechtwetter-Modus](control.de.md#schlechtwetter-modus) und die **Details der
  Regelung** (Status, Regelverstärkung, Regelintervall und Mittelungsfenster,
  Quelle und Aktualisierungsintervall des Smart Meters, bei Modbus mit
  Antwortzeit, Fehlern und der Zeit über die Entität heute, und die
  Reaktionszeiten der Batterien).
  Mit einer Batterie mit eigener PV (Hybrid-Wechselrichter, Balkonkraftwerk
  mit Batterie) kannst du oben rechts zwischen **Summiert** und **Nach
  Geräten** wählen; die Wahl merkt sich der Browser. **Summiert** zeigt alle
  PV in einer Box, die Batterie mit der Leistung, die ihr Wechselrichter
  einschließlich ihrer PV aufnimmt. **Nach Geräten** zeigt jede PV-Anlage
  einzeln und eine solche Batterie so, wie die Energie fließt: ihren
  Wechselrichter mit der Leistung an seinem Anschluss (**Abgabe** ins Haus
  oder **Aufnahme** aus dem Haus), darunter ihre PV und die Batterie mit
  ihrer Leistung auf der DC-Seite. Was dabei fehlt, sind die Verluste des
  Wechselrichters.
- **Kennzahlen**: Status (zuerst Probleme – Smart Meter ohne Werte, Batterie
  nicht lesbar oder reagiert nicht –, sonst der Betriebsmodus), Strategie
  (ein Wechsel erscheint erst, wenn er 30 Sekunden besteht; die Regelung
  wechselt sofort), Ladezustand, Einspeisegrenze, gespeicherte Energie und Kapazität, Prognosen
  und die **erwartete Einspeisung heute**: die seit Mitternacht gemessene
  Einspeisung plus die, die der Plan noch erwartet (die blaue Linie des
  Diagramms).
- **Prognose-Diagramm** (mittlere Leistung je halbe Stunde in kW):
  - **Heute** zeigt PV- und Verbrauchsprognose (gestrichelt), die bisher
    gemessenen Werte (durchgezogen), die erwartete und die gemessene
    Einspeisung ins Netz (blau; die erwartete aus dem Plan, einschließlich
    Nachtentladung, höchstens bis zur Einspeisebegrenzung), den erwarteten und
    den gemessenen Netzbezug (blau, unter der Nulllinie; nur wenn es welchen
    gibt), das geplante Laden
    der Batterien (helle Balken) und das gemessene Laden (kräftige Balken),
    unter der Nulllinie dasselbe für das Entladen (was die Batterien neben dem
    Netzbezug liefern), die
    geplante Last der Tagesziele der Verbraucher (rosa, gestrichelt; Teil der
    Verbrauchsprognose; die Prognosen sind Stundenwerte in der Stundenmitte,
    um den Warmwasserlauf einer Wärmepumpe stehen Verbrauch, diese Last und
    was der Plan von Netz und Batterien erwartet je halbe Stunde), dazu den prognostizierten Gesamt-Ladezustand
    (gestrichelt) und den gemessenen (durchgezogen) mit ihrer Skala in %
    rechts.
  - **Grenzlinien**, je in der Farbe der Kurve, die sie begrenzen, gedämpft
    und mit eigener Strichart: die **PV-Grenze der Einspeisebegrenzung**
    (orange-grau), die **Grenze netzdienliches Laden** (grün-grau, heute ab
    jetzt, solange PV erwartet wird: Darüber laden die Batterien) und die
    **Grenze Bezugsspitzen** (blau-grau, unter der Nulllinie); die beiden
    waagrechten Grenzen tragen ihren Wert am rechten Ende der Linie. Sind mehrere
    davon aktiv, sind alle ausgeblendet, bis du sie in der Legende einschaltest;
    eine einzelne ist sichtbar. Die Auswahl in der Legende merkt sich der
    Browser. Die Simulation zeichnet die Grenzen mit ihren eigenen
    Einstellungen.
  - Laden aus dem Netz ist blau: beim geplanten Laden der Teil aus dem Netz
    oben auf dem Teil aus PV. Das gemessene Laden ist grün, wenn es fast nur
    aus PV kam, blau, wenn es fast nur aus dem Netz kam (geladen bei
    gleichzeitigem Netzbezug), und grün-blau gestreift, wenn beides zugleich
    lud. Der Netzanteil wird aus 5-Minuten-Mittelwerten geschätzt und bei
    schwankender Leistung überschätzt; unter 20 % oder unter 50 Wh je halbe
    Stunde gilt das Laden daher als PV.
  - **Morgen** zeigt Prognosen, geplantes Laden und Ladezustand des nächsten
    Tages, fortgeführt aus der Prognose von heute.
  - Die Prognose folgt der Planung: Laden nur mit dem geplanten Überschuss,
    Defizite aus den Batterien, Bezugsspitzen abfangen und Nachtentladung,
    falls aktiviert.
  - Beim Überfahren erscheinen die Werte einer halben Stunde (am Handy durch
    Antippen, Tippen daneben schließt sie), je mit dem Strich ihrer Linie wie
    in der Legende (gestrichelt: Prognose, durchgezogen: gemessen, gefülltes
    Feld: Balken); das Auswählen eines Eintrags der
    Legende blendet diese Kurve aus oder ein (die Skala folgt den angezeigten
    Kurven; der Browser merkt sich die Auswahl; **PV über der Grenze** der
    Einspeisebegrenzung ist ausgeblendet, bis du es einschaltest); **Tabelle
    anzeigen** schaltet auf eine Tabelle um.
- **Preisdiagramm** (nur mit einem [Tarif](tariffs.de.md), dessen Preise
  sich über den Tag ändern, mit Börsenpreisen oder mit preisbewusster
  Steuerung), unter dem
  Prognose-Diagramm auf derselben Zeitachse: je Viertelstunde der Preis einer
  bezogenen kWh mit dem aktuellen Tarif und die Einspeisevergütung (ct/kWh
  inkl. USt., mit Zeitfenstern und dynamischen Preisen, ohne Grundgebühren)
  und der Börsenpreis, wenn Börsenpreise abgerufen werden, mit seiner Quelle.

## Reiter Batterien

![Reiter Batterien: eine Karte je Batterie mit Ladezustand, Leistung, Vorgabe und Zell-Delta](../images/dashboard_batteries_de.png)

Ladezustand, gespeicherte Energie und Kapazität (kWh), netzseitige Leistung
(AC) mit Richtung (eine stehende Batterie ist **Voll** oder **Leer**, wenn SLEMS
sie wegen ihres Ladezustands oder ihres BMS nicht weiter lädt oder entlädt,
sonst **Standby**), die Vorgabe von SLEMS, Wirkungsgrad, Status und der
Schalter **Aktiviert** jeder Batterie (das Deaktivieren muss bestätigt werden),
das Zell-Delta mit seinem Status, eine Empfehlung für den aktiven
Zellausgleich und die Phase eines laufenden Ausgleichs.

## Reiter Verbraucher

![Reiter Verbraucher: Wärmepumpe mit Warmwasser-Steuerung, Heizstab, zwei Wallboxen](../images/dashboard_consumers_de.png)

Eine Karte je Verbraucher mit den wichtigen Werten: aktuelle Leistung,
Temperatur, **Freigabe geplant** (das geplante Fenster; sonst **Zeitfenster** mit
der eingestellten Zeit),
**Energiebedarf** (der noch nötige, bei erreichtem Ziel der der nächsten
Periode), Stand des Tagesziels und die Freigabe; bei einer Wallbox das Auto.
Eine Wärmepumpe zeigt oben ihren **Status** und die Prognose des Tages (mit
gesteuertem Warmwasser **Heizen heute**: ohne die Warmwasser-Energie, nur bei
einer einzigen Wärmepumpe) und die Werte des Warmwassers im Abschnitt
**Warmwasser-Steuerung**. Die Einstellungen der Verbraucher stehen im Reiter
**Einstellungen** unter **Verbraucher**; auf der Karte bleibt nur **Bis**,
solange **Sofort laden** läuft.

Das Menü (⋮) neben dem Namen, das auch eine Verbraucher-Box im Energiefluss
öffnet, schaltet die Steuerung, startet oder beendet **Sofort laden**, lernt die
Phase neu und öffnet den **Verlauf** und die Geräteseite. Seine **Details**
zeigen die geplante Leistung, die Phase, die gelernten Reaktionszeiten beim Ein-
und Ausschalten (eigener Sensor und am Zähler; das Einschalten enthält eine
Anlaufverzögerung des Geräts, z. B. eines Kompressors), den ganzen Stand und
Plan des Tagesziels und die Batterie-Unterstützung.

## Reiter Historie

Wie die Regelungen an den letzten Tagen gepasst haben und was sie gespart
haben. Der Vergleich ist die *ungeregelte Anlage*: dieselbe Anlage mit denselben
Batterien, die jeden Überschuss laden und jeden Bezug decken, ohne
preisbewusste Steuerung, Spitzenabfang, Einspeisebegrenzung, netzdienliches
Laden und Morgenreserve. Den Zeitraum wählst du oben aus: 7, 14 oder 30 Tage
oder der laufende Monat.

**Kosten und Ersparnis** beginnt mit dem, was SLEMS und die Batterien im
Zeitraum zusammen gegenüber einer Anlage ohne Batterien gespart haben, Energie
und Leistungspreis, in großer Schrift: grün mit Plus, orange mit Minus, wenn es
mehr gekostet hat. Darunter die beiden Teile: **SLEMS**, die ungeregelte Anlage
gegenüber SLEMS, und **Batterien**, was sie allein sparen, die ungeregelte
Anlage gegenüber der Anlage ohne Batterien. Sind die Kosten ohne Batterien nicht
für jeden Tag bekannt, steht dort die Ersparnis durch SLEMS allein. Dann die
Energiekosten der abgeschlossenen Tage in drei Stufen: **ohne Batterien**,
**ungeregelt** und **mit SLEMS**, und die Ersparnis durch SLEMS im Einzelnen:

- **Ersparnis Energie durch SLEMS**: die ungeregelte Anlage gegenüber SLEMS,
- **Ersparnis Leistungspreis** mit dem Monat: was der Spitzenabfang beim
  Leistungspreis des Monats bisher gespart hat, mit der Monatsspitze mit und
  ohne SLEMS (siehe unten); enthält der Zeitraum nur einen Teil davon, auch
  dieser Teil.

Gab es eine Schutzladung (eine Batterie fiel unter ihren Mindest-Ladezustand
und wurde aus dem Netz zurückgeladen), sagt eine Zeile, wie oft je Batterie
und wie viel Energie sie aus dem Netz gebraucht hat; die Tabelle nennt sie an
ihrem Tag, die Einzelheiten des Tages je Batterie.

Die Ersparnis Energie durch SLEMS ist die Summe dessen, was die Regelungen
getan haben:

- **Preisbewusste Steuerung**: die gemessene Ersparnis jedes Laufs, in dem sie
  eingegriffen hat (Energie gehalten, aus dem Netz geladen, aus den Batterien
  eingespeist), mit dem Verschleiß und der Energie, die am Ende übrig ist; sie
  kann bis zu einen Tag brauchen, bis sie erscheint,
- **Einspeisebegrenzung**: die Energie, die die ungeregelte Anlage über der
  Grenze verloren hätte, zur Einspeisevergütung, abzüglich der Verluste und
  des Verschleißes der Batterieenergie, die vor einer Spitze eingespeist
  wurde, um Platz dafür zu schaffen,
- **Vorhalten für Spitzen**: die Verluste und der Verschleiß der Energie, die
  für den Spitzenabfang aus dem Netz geladen wurde, als Kosten (während eines
  Laufs der preisbewussten Steuerung stecken sie in deren Ersparnis), und der
  PV-Überschuss, für den die vorgehaltene Energie keinen Platz ließ: bei vollen
  Batterien eingespeist, höchstens so viel, wie die Batterien am Morgen mehr
  enthielten als in der ungeregelten Anlage, zum Bezugspreis, den er gespart
  hätte, abzüglich der Einspeisevergütung, die er eingebracht hat.

**Unschärfe des Modells** sagt, wie weit die Läufe der preisbewussten
Steuerung danebenliegen können: An Tagen ohne Eingriff müsste das
Batteriemodell die aufgezeichneten Kosten ergeben; seine mittlere Abweichung an
diesen Tagen, für die Stunden der Läufe. Spitzenabfang und Einspeisebegrenzung
halten ihre Strategie den größten Teil eines Tages, deshalb gilt ein Tag als
ohne Eingriff, solange sie weniger als 0,3 kWh bewegt haben. Ohne Läufe der
preisbewussten Steuerung stammt nichts aus dem Modell, das sagt dann auch die
Kachel. Mit einem
Leistungspreis werden die höchsten Intervalle der abgeschlossenen Tage der
Anlagen Monat für Monat verglichen. Abgerechnet wird der höchste Bezug des
Monats, deshalb zählt von der Spitze eines Tages nur der Teil, der über der
Monatsspitze mit SLEMS gelegen wäre. Nach diesem Teil wird die Ersparnis des
Monats auf seine Tage verteilt: Je weiter eine verhinderte Spitze darüber
gelegen wäre, desto mehr bekommt der Tag. Die Tage eines Monats ergeben
zusammen seine Ersparnis. Frühere Tage können sich noch ändern, wenn ein
späterer Tag eine höhere Spitze bringt. Tage des Monats vor Beginn dieser
Aufzeichnung zählen mit ihrer gemessenen Spitze, für alle Anlagen gleich. In
der Energie allein zeigt der
Spitzenabfang nur seine Kosten (die dafür aus dem Netz geladene Energie). Die
Anlage ohne Batterien wird je 5 Minuten gerechnet,
damit sich Bezug und Einspeisung innerhalb einer Stunde nicht aufheben.

**Ersparnis je Tag** zeigt die Tage als gestapelte Balken je Regelung: über der
Linie, was sie gespart hat, darunter, was sie gekostet hat. Die Legende nennt
die Regelungen mit einem Geldbetrag, die im Zeitraum eingeschaltet waren, auch
wenn sie nichts gespart haben; ihr Symbol zeigt die Farbe für einen Gewinn
(Plus) und für einen Verlust (Minus). Wähle einen Eintrag aus, um ihn auszublenden: Die Zahlen über den
Balken zeigen dann nur die sichtbaren Teile, der Rest des Reiters bleibt gleich,
und beim nächsten Öffnen ist wieder alles zu sehen. **Batterien** in der Legende
ist dasselbe wie der Wechsel zwischen **Durch SLEMS** und **Batterien und
SLEMS**; sind alle Teile von SLEMS ausgeblendet, siehst du die Batterien allein.
Die Spalte **Ersparnis** der
Tabelle nennt Energie und Leistungspreis. **Batterien
und SLEMS** über dem Diagramm zeigt die Balken stattdessen gegenüber der Anlage
ohne Batterien: unten, was die Batterien allein sparen, darüber, was SLEMS
dazubringt. Der Anteil der Batterien verschiebt sich zwischen den Tagen: Was
heute gespeichert und morgen verbraucht wird, spart erst morgen. **Spitzen**
(mit einem Leistungspreis) zeigt den höchsten Bezug jedes Tages: gemessen, und
darüber, was SLEMS verhindert hat. Grün schraffiert hätte die Monatsspitze
erhöht, gestrichelt hatte keinen Einfluss auf die Abrechnung; die Linien sind
die Monatsspitze mit und ohne SLEMS.

![Reiter Historie, Ansicht Spitzen: der höchste Bezug jedes Tages und was SLEMS verhindert hat, mit der Monatsspitze mit und ohne SLEMS](../images/dashboard_history_peaks_de.png)

**Regelungen je Tag** hat eine Zeile je Tag mit einem Urteil je Regelung; ein
Strich heißt, die Regelung war aus oder hatte nichts zu tun:

| Spalte | Urteil |
|---|---|
| **Spitzenabfang** | *gehalten*: die höchste Viertelstunde blieb unter der Grenze; *knapp*: die Batterien fast am Minimum oder fast die ganze vorgehaltene Energie gebraucht; *zu viel vorgehalten*: viel mehr Energie vorgehalten als gebraucht, über das absichtlich vorgehaltene Polster für Überraschungen hinaus, und auch viel mehr, als die Tage davor erwarten ließen (ein Tag, der wenig vom Erwarteten gebraucht hat, ist *gehalten* mit *ruhiger Tag*), oder mindestens 0,3 kWh PV verdrängt; *über der Grenze* / *Spitze gestiegen*: die Grenze wurde überschritten, mit gestiegener Monatsspitze |
| **Preisbewusste Steuerung** | die gemessene Ersparnis der Läufe, die an dem Tag endeten; ein Verlust in Orange (meist eine Prognose, die danebenlag). Mit Spitzenabfang nennen die Einzelheiten die Energie, die während der Läufe bezogen wurde, während die Batterien an seiner Schwelle standen: Die Pläne rechnen nicht mit der Energie darunter. Sie nennen auch PV-Überschuss, der bei vollen Batterien eingespeist wurde, weil aus dem Netz geladene Energie den Platz belegte; das ist in der Ersparnis der Läufe enthalten und zählt nicht als vom Spitzenabfang verdrängt |
| **Einspeisebegrenzung** | die Ersparnis, mit der Energie, die die Batterien über der Grenze aufgenommen haben; *über der Grenze*, wenn trotzdem Energie darüber ging |
| **Netzdienliches Laden** | *voll* mit der Uhrzeit oder *nicht voll* mit der fehlenden Energie; grau, wenn auch die ungeregelte Anlage nicht voll geworden wäre |
| **Morgenreserve** | *gepasst*, *zu klein* (Bezug, bis die PV übernommen hat) oder *zu groß* (Energie in den Batterien übrig) |
| **Tagesziele** | erreichte Ziele der Verbraucher, die SLEMS die ganze Zeit gesteuert hat (nicht bei ausgeschalteter Steuerung), mit dem Anteil ihrer Energie, der nicht aus dem Netz kam |
| **Prognose PV** | der Ertrag des Tages gegenüber der Prognose vom Morgen |

Wähle einen Tag aus, um unter der Tabelle seine Einzelheiten zu lesen: Zeiten,
Energien und die Läufe der preisbewussten Steuerung; bei der
Einspeisebegrenzung auch die Energie über der Grenze, wie sie in der Nacht
vorhergesagt und dann gemessen wurde – über einige Wochen zeigt das, ob der
Puffer passt. Ein Tag mit einer
Unterbrechung (z. B. einem Neustart von Home Assistant) nennt die beobachteten
Stunden.

Die Werte eines Tages erscheinen in der Nacht danach. Die Aufzeichnung beginnt
mit der Version, die den Reiter gebracht hat; frühere Tage zeigen nur den
Spitzenabfang. Sie enthält nur Tageswerte und wird von SLEMS selbst gespeichert:
Sie legt keine Entität an und schreibt nichts in die Recorder-Datenbank von
Home Assistant.

## Simulation

![Simulation: der Rest des Tages mit doppelter PV-Prognose im Vergleich zu den aktuellen Einstellungen](../images/dashboard_simulation_de.png)

Andere Einstellungen ausprobieren, ohne etwas zu ändern. Oben zwei
Ansichten: **Tagesplan** (Tagesdiagramm, Preisdiagramm und Kennzahlen von
heute oder morgen) und **Aufgezeichnete Monate** (der Tarifvergleich, mit der
simulierten Hardware, wenn sie abweicht); die Einstellungen daneben gelten
für beide.

- **Was sich ändern lässt**: Neben dem Tagesdiagramm (heute ab jetzt oder
  morgen) lassen sich netzdienliches Laden, Nachtentladung, Bezugsspitzen
  abfangen und Einspeisebegrenzung ein- und ausschalten; ihre Werte erscheinen
  wie in den Einstellungen unter dem jeweiligen Schalter. Auch die Batterien
  (Kapazität, minimaler/maximaler Ladezustand, Lade- und Entladeleistung;
  vorgegeben ist die Leistung der Batterien ohne die momentanen Grenzen durch
  den Ladezustand), der Batterievorrang (automatisch oder ein fester
  Ladezustand; darunter die heute und morgen wirksame Schwelle), der
  Sicherheitspuffer der Nachtentladung, die maximale Einspeisung beim Entladen
  und die PV- und Verbrauchsprognose (±%) lassen sich ändern. Mit
  Vergleichstarifen ([Tarife](tariffs.de.md)) wählt die Gruppe **Tarif**
  ganz oben einen anderen **Tarif für Bezug** und **Tarif für Einspeisung**
  (z. B. einen dynamischen Tarif, einen mit günstigerem Netzpreis zu Mittag
  oder einen mit Leistungspreis). Alles, was Preise nutzt, plant damit: die
  preisbewusste Steuerung, die Läufe der Tagesziele im günstigsten Fenster
  und Bezugsspitzen abfangen mit Leistungspreis; das Preisdiagramm zeigt dann
  deren Preise.
- **Ergebnis**: SLEMS rechnet die Tagespläne wie die echten, ab dem aktuellen
  Ladezustand mit den aktuellen Prognosen; der Plan mit den aktuellen
  Einstellungen ist zum Vergleich grau gepunktet, darunter stehen Kennzahlen
  nebeneinander (Einspeisung, Netzbezug, höchster Bezug und höchste
  Einspeisung, abgeregelte Energie, Ladezustand um Mitternacht; mit einem
  Tarif auch Bezugskosten, Einspeisevergütung und beides zusammen, aus den
  Preisen je kWh inkl. USt. ohne Jahresgebühren; mit Leistungspreis die
  höchste geplante Stunde und eine Schätzung der verrechneten Leistung und
  des Leistungspreises des Monats, weil der Plan in Stunden rechnet).
- **Nichts davon wird gespeichert** oder für die Regelung verwendet; jeder
  Besuch beginnt mit den aktuellen Einstellungen.
- **Heute** wird ab jetzt simuliert (die Werte davor sind gemessen); am
  Nachmittag schlägt ein Hinweis **Morgen** für einen ganzen simulierten Tag
  vor.
- Die Tagesziele der Verbraucher werden mit den simulierten Einstellungen und
  dem simulierten Tarif neu geplant (z. B. ein Lauf im günstigeren Fenster
  eines anderen Tarifs); sonst
  werden von SLEMS gesteuerte Verbraucher nicht simuliert.
- **Batterievorrang automatisch**: Heute gilt der Nachtverbrauch, den SLEMS
  heute früh bei der Übernahme durch die PV berechnet hat, geändert um die
  Verbrauchsprognose (±%) und mit den simulierten Batterien; morgen der Wert
  aus den jetzigen Prognosen.

**Tarifvergleich**: Mit [Tarifen](tariffs.de.md) zeigt
**Aufgezeichnete Monate** für jeden Monat des letzten Jahres (und den
laufenden Monat bis heute) den aufgezeichneten Netzbezug und die Einspeisung
und je Tarif inklusive Umsatzsteuer die Kosten des Bezugs und die Vergütung
der Einspeisung (abzüglich ihrer Gebühren; ein Schalter zeigt beides
summiert), unter jedem Vergleichstarif die Differenz zum aktuellen (grün
besser, rot schlechter). Die Vergleichstarife lassen sich durch Auswählen
ihres Namens ein- und ausblenden (im Browser gemerkt). Es ist ein passiver
Vergleich: die aufgezeichnete Energie anders bepreist, nicht das, was SLEMS
mit einem anderen Tarif anders gemacht hätte (z. B. die Batterien in
günstigen Stunden laden). Dynamische Tarife nutzen die gespeicherten
Börsenpreise; Energie ohne Börsenpreis wird markiert. Mit Batterien steht
unter den Kosten eines Tarifs eine Schätzung, was die
[preisbewusste Steuerung](tariffs.de.md) gespart hätte:
Aufgezeichneter Hausverbrauch und PV laufen stündlich durch ein einfaches
Batteriemodell, einmal wie üblich und einmal geplant wie die preisbewusste
Steuerung (mit Laden aus dem Netz und Einspeisen aus den Batterien, wenn sie
eingeschaltet sind). Der Plan kennt Verbrauch und PV genau, die Schätzung ist
daher eine Obergrenze. Tarife, bei denen die Steuerung nichts spart
(Fixpreis), haben keine solche Zeile.

**Simulierte Hardware**: Weicht in der Simulation PV, Verbrauch oder ein
Batteriewert (Kapazität, minimaler/maximaler Ladezustand, Lade- oder
Entladeleistung) vom heutigen ab, schaltet **Hardware** neben dem Titel des
Tarifvergleichs zwischen **Simuliert** (dann gewählt) und **Heute** um. Mit
**Simuliert** ist jeder Wert der Tabelle der aufgezeichnete plus die
Änderung, die ein Batteriemodell für die simulierte Hardware berechnet; die
Änderung steht als **Hardware …** darunter (grün günstiger, rot teurer), bei
Netzbezug und Einspeisung als Zahl. Die Differenzen zwischen den Tarifen, die
Summe und die ausgeblendeten Tarife wirken wie gewohnt; die Tabelle zeigt
also, welcher Tarif zur anderen Hardware passt. Die Zeile **Preissteuerung
spart …** stammt dann aus der simulierten Hardware und den simulierten
Preis-Einstellungen (nur mit eingeschalteter **Preisbewusster Steuerung** in
der Simulation); den Spitzenabfang schätzt dieser Vergleich nicht. Monate
ohne aufgezeichneten Hausverbrauch und PV bleiben unverändert und stehen
unter der Tabelle. Von der Simulation wirken hier nur PV, Verbrauch, die
Batteriewerte und die Preissteuerung mit ihren Einstellungen; alle anderen
Einstellungen ändern nur den Tagesplan. Während eine Änderung daran
berechnet wird (einige Sekunden), dreht sich neben **Hardware** ein Symbol,
und die Tabelle zeigt abgeblendet den letzten Stand.

![Tarifvergleich mit simulierter Hardware: 20 kWh statt 15,36 kWh nutzbarer Kapazität und 30 % mehr PV](../images/dashboard_hardware_de.png)

Aufgezeichneter stündlicher Hausverbrauch und PV laufen durch dasselbe
einfache Batteriemodell wie die Schätzung der preisbewussten Steuerung,
einmal mit den heutigen Batterien und einmal mit den simulierten Werten; PV
und Verbrauch werden um ihre Änderung in der Simulation skaliert. Nur die
Differenz beider Läufe kommt zu den aufgezeichneten Werten dazu; was das
Modell auf beiden Seiten gleich verfehlt, hebt sich also auf. Ist in der
Simulation die **Preisbewusste Steuerung** eingeschaltet, werden beide
zusätzlich wie die preisbewusste Steuerung mit den Stundenpreisen jedes
Tarifs und den simulierten Preis-Einstellungen geplant (Laden aus dem Netz,
Einspeisen aus den Batterien); ihre Ersparnis ist die Differenz zum üblichen
Lauf der simulierten Hardware. Es ist eine Schätzung mit Grenzen:

- **Stundenwerte**: Spitzen innerhalb einer Stunde werden gemittelt; mehr
  Lade- oder Entladeleistung bringt daher eher etwas mehr als angezeigt, eine
  größere Batterie eher etwas weniger.
- **Ohne netzdienliches Laden und Einspeisebegrenzung**: Die Batterien nehmen
  jeden Überschuss zuerst (wie unter dem Batterievorrang), das Modell speist
  den Rest ein; mit mehr PV fällt die Einspeisevergütung daher zu hoch aus, wo
  eine Einspeisebegrenzung abregeln würde.
- **Preissteuerung**: Ihr Plan kennt Verbrauch und PV genau, ihre Ersparnis
  ist daher eine Obergrenze; in der Simulation ausgeschaltet ist sie nicht
  enthalten, und mit einem dynamischen Tarif kann eine größere Batterie dann
  mehr bringen als angezeigt.
- **Die PV-Änderung skaliert die aufgezeichnete PV-Kurve**: Zusätzliche
  Module nach Osten oder Westen würden die Kurve breiter machen, nicht nur
  höher; schon abgeregelte Stunden werden mitskaliert.
- Verbraucher, die nach Überschuss schalten (z. B. Heizstab, Wallbox),
  behalten ihre aufgezeichnete Energie; Anschaffungskosten und Verschleiß der
  Hardware sind nicht eingerechnet.

## Reiter Einstellungen

![Reiter Einstellungen: Suche, Assistent, Navigation der Bereiche mit je einem Eintrag pro Batterie und Verbraucher, Bereich Betrieb mit den wichtigen Funktionen](../images/dashboard_settings_de.png)

Alle Einstellwerte, direkt änderbar. Die Navigation links listet die Bereiche
(**Betrieb**, **Laden aus PV**, **Netzanschluss**, **Entladen**, **Preise**,
**Batterien**, **Verbraucher**, **Regelung**); unter **Batterien** hat jede
Batterie einen eigenen Eintrag mit ihren Einstellungen, **Batterien** selbst
enthält, was für alle gilt. Unter **Verbraucher** hat jeder Verbraucher mit
Einstellungen einen Eintrag (Steuerung, Freigabe, Tagesziel,
Batterie-Unterstützung, Einsatz in der Einspeisebegrenzung, Lernen);
**Verbraucher** öffnet den ersten. Am Handy stehen die Bereiche als Schaltflächen
über dem Bereich; die Batterien oder Verbraucher erscheinen in einer zweiten
Zeile, sobald **Batterien** oder **Verbraucher** offen ist. **Betrieb** zeigt
außerdem den Block **Wichtige Funktionen** mit Kacheln für **Netzdienliches
Laden**, **Einspeisebegrenzung**, **Nachtentladung**, **Bezugsspitzen
abfangen** und, mit Marktpreisen im Tarif, **Preisbewusste Steuerung**, jeweils
an oder aus mit ihrem aktuellen Stand (z. B. der Einspeisegrenze). Eine Kachel
auswählen öffnet ihre Einstellungen.

**Einstellungen durchsuchen** über der Navigation findet Einstellungen nach
Name, Block oder einem Wort ihrer Erklärung (z. B. „Puffer“): Die Treffer stehen
statt des Bereichs da, sind direkt änderbar und zeigen jeweils den Weg zu ihrem
Bereich. Einen Bereich auswählen oder **Suche leeren** (bzw. Esc) beendet die
Suche.

Unter einer Einstellung steht der wirksame Wert; wird ein Wert gelernt
(Schalter **… automatisch**), steht dort der gelernte Wert. Das Info-Symbol
neben einem Namen öffnet die Erklärung. **Gemessene Werte** in **Regelung**
zeigt das Aktualisierungsintervall des Smart Meters und die Reaktionszeit der
Batterie. Einstellungen, die gerade nichts bewirken (kein Tarif, keine
steuerbare Batterie, für den Batteriewechsel weniger als zwei), folgen am Ende
unter **Aktuell nicht nutzbar**: ausgegraut, gesperrt und mit dem Hinweis, was
sie brauchen.

### Assistent

Über den Einstellungen schlägt der **Assistent** Werte vor: **Ausgewogen** aus
Grundregeln, dem Tarif und den Beobachtungen der aufgezeichneten Monate, oder
mit einem Ziel (**Eigenverbrauch**, **Kosten sparen**, **Netzdienlich**,
**Batterie zuerst**, **Batterie schonen**), das eigene Werte dazu setzt. Jeder
Vorschlag nennt seine Quelle (Grundregel, Tarif, Ziel, Beobachtung). Ein Häkchen
neben einer Einstellung heißt, dass sie zum Vorschlag passt; eine Zahl nahe am
Wert eines Ziels zählt auch (innerhalb von 5 Prozentpunkten, andere Werte
innerhalb eines Zehntels), sodass ein Wert, den du bewusst etwas anders
eingestellt hast, keinen Vorschlag auslöst. Sonst setzt
**Übernehmen** den Wert und **Im Simulator zeigen** probiert ihn aus, ohne etwas
zu ändern; **Alle Vorschläge im Simulator zeigen** probiert sie gemeinsam aus.
Hinweise nennen, woran keine Einstellung etwas ändert, z. B. zu kleine Batterien
für den PV-Überschuss (**Grenzen der Anlage**, mit der Simulation anderer
Batterien), oder warum ein Ziel einen Wert auslässt. Die Navigation zählt die
offenen Vorschläge und Hinweise je Bereich. Die Auswahl merkt sich der Browser;
**Aus** blendet den Assistenten aus.

## Bedienung des Dashboards

Das Auswählen eines Werts (Kachel, Kasten im Energiefluss außer dem eines
Verbrauchers, der sein Menü öffnet, Zeile einer Karte) öffnet den Home-Assistant-Dialog der zugehörigen Entität mit Verlauf und
Einstellungen.

Das Dashboard folgt der Sprache und dem hellen/dunklen Design von Home
Assistant und funktioniert auch am Handy (bei wenig Platz stehen die Batterien
im Energiefluss untereinander).
