"""Tariff templates for Austria: grid fees of every grid area (network level 7)
and the federal levies, from the published regulations.

Sources:
* grid fees 2026: SNE-V 2018 – Novelle 2026, BGBl. II Nr. 305/2025, § 5 Abs. 1
  Z 6 (network level 7) and § 6 lit. b (grid loss fee); metering: SNE-V 2018
  § 10 (maximum price, operators may charge less),
* grid fees 2027: SNE-T-V 2027, BGBl. II Nr. 381/2026, § 5 (network level 7)
  and § 11 (grid loss fee). Until its switch date (SNE-G-V § 6 Abs. 3a, § 7
  Abs. 4a in the version of BGBl. II Nr. 372/2026) a household without power
  metering pays a flat fee per month with its own working prices; from that
  day the monthly power price in two tiers (up to 10 kW and above, at least
  2 kW, SNE-G-V § 6 Abs. 2 and 3). The metering fee is part of the grid fee.
  The winter low price (WiNAP) applies from 1 October 2027,
* levies of a whole grid area its operator lists (``AREA_LEVIES``),
* levies: Erneuerbaren-Förderpauschale and -Förderbeitrag 2026 and the
  Elektrizitätsabgabe for households 2026, as published by the grid operators
  (e.g. Netz Niederösterreich, Salzburg Netz price sheets 01/2026),
* levies 2027: Elektrizitätsabgabe from § 4 Abs. 2 ElAbgG, no
  Erneuerbaren-Förderpauschale (§ 73 Abs. 1 EAG, BGBl. I Nr. 112/2026).

Run from the repository root: ``python3 tools/at_grid_templates.py``. For a new
year add its values; earlier files stay.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "custom_components" / "slems" / "templates" / "tariffs" / "at"
VAT = "vat_pct:\n  import: {energy: 20, grid: 20, levies: 20}\n  export: {energy: 0, grid: 20, levies: 20}\n"
SUMMER = "months: [4, 5, 6, 7, 8, 9], time_from: '10:00', time_to: '16:00'"
# WiNAP: 1 October to 31 March, 23 to 5 o'clock; the templates of a year reach its October to December.
WINTER = "months: [10, 11, 12], time_from: '23:00', time_to: '05:00'"
WINTER_FROM = "2027-10-01"

# Grid area -> (slug, main grid operator).
OPERATORS = {
    "Burgenland": ("burgenland", "Netz Burgenland GmbH"),
    "Kärnten": ("kaernten", "KNG-Kärnten Netz GmbH"),
    "Klagenfurt": ("klagenfurt", "Energie Klagenfurt GmbH"),
    "Niederösterreich": ("niederoesterreich", "Netz Niederösterreich GmbH"),
    "Oberösterreich": ("oberoesterreich", "Netz Oberösterreich GmbH"),
    "Linz": ("linz", "LINZ NETZ GmbH"),
    "Salzburg": ("salzburg", "Salzburg Netz GmbH"),
    "Steiermark": ("steiermark", "Energienetze Steiermark GmbH"),
    "Graz": ("graz", "Stromnetz Graz GmbH & Co KG"),
    "Tirol": ("tirol", "TINETZ-Tiroler Netze GmbH"),
    "Innsbruck": ("innsbruck", "Innsbrucker Kommunalbetriebe AG"),
    "Vorarlberg": ("vorarlberg", "Vorarlberger Energienetze GmbH"),
    "Wien": ("wien", "Wiener Netze GmbH"),
    "Kleinwalsertal": ("kleinwalsertal", "Energieversorgung Kleinwalsertal GesmbH"),
}

SOURCE_GRID_2026 = (
    "SNE-V 2018 – Novelle 2026, BGBl. II Nr. 305/2025 (§ 5, § 6); Messentgelt: Preisblatt des Netzbetreibers "
    "oder Höchstpreis § 10 SNE-V 2018"
)
# Grid area -> (flat fee €/year, AP, SNAP, AP interruptible, SNAP interruptible, loss fee),
# network level 7; ct/kWh unless noted. SNAP: 1 April to 30 September, 10 to 16 o'clock (smart meter read).
AREAS_2026 = {
    "Burgenland": (54.00, 8.46, 6.77, 5.30, 4.24, 0.000),
    "Kärnten": (54.00, 9.67, 7.74, 5.47, 4.38, 0.368),
    "Klagenfurt": (54.00, 6.90, 5.52, 4.36, 3.49, 0.578),
    "Niederösterreich": (54.00, 8.79, 7.03, 6.65, 5.32, 0.384),
    "Oberösterreich": (54.00, 6.29, 5.03, 4.09, 3.27, 0.528),
    "Linz": (54.00, 5.57, 4.46, 4.85, 3.88, 0.487),
    "Salzburg": (54.00, 6.59, 5.27, 3.91, 3.13, 0.357),
    "Steiermark": (54.00, 8.82, 7.06, 5.60, 4.48, 0.336),
    "Graz": (54.00, 5.17, 4.14, 3.16, 2.53, 0.658),
    "Tirol": (54.00, 6.81, 5.45, 5.50, 4.40, 0.293),
    "Innsbruck": (54.00, 8.03, 6.42, 4.61, 3.69, 0.453),
    "Vorarlberg": (54.00, 4.96, 3.97, 3.60, 2.88, 0.393),
    "Wien": (54.00, 6.98, 5.58, 4.21, 3.37, 0.700),
    "Kleinwalsertal": (54.00, 17.73, 14.18, 8.70, 6.96, 0.401),
}
# Maximum metering price (three-phase meter): 2.40 €/month and metering direction.
# Metering fee of the main operator of a grid area (€/year, three-phase meter
# without control functions), from its price sheet 2026:
# Vorarlberger Energienetze "Preisblatt Messpreise für Verbraucher" 01/2026.
METERING_BY_AREA_2026 = {"Vorarlberg": 19.20}
METERING_YEAR_2026 = 28.80

SOURCE_GRID_2027 = (
    "SNE-T-V 2027, BGBl. II Nr. 381/2026 (§ 5, § 11); Umstellung auf den Leistungspreis nach SNE-G-V "
    "§ 6 Abs. 3a idF BGBl. II Nr. 372/2026; Messentgelt im Netznutzungsentgelt enthalten"
)
# Grid area -> (flat fee €/year, AP, SNAP/WiNAP, AP interruptible, SNAP/WiNAP interruptible, loss fee) on network
# level 7, the flat fee and its working prices for customers without power metering (690 ct/month).
AREAS_2027 = {
    "Burgenland": (82.80, 8.43, 6.74, 6.10, 4.88, 0.000),
    "Kärnten": (82.80, 10.52, 8.42, 6.39, 5.11, 0.667),
    "Klagenfurt": (82.80, 6.26, 5.01, 4.79, 3.83, 0.629),
    "Niederösterreich": (82.80, 7.52, 6.02, 6.80, 5.44, 0.269),
    "Oberösterreich": (82.80, 6.42, 5.14, 4.85, 3.88, 0.559),
    "Linz": (82.80, 5.96, 4.77, 5.70, 4.56, 0.306),
    "Salzburg": (82.80, 6.40, 5.12, 4.49, 3.59, 0.494),
    "Steiermark": (82.80, 8.29, 6.63, 6.42, 5.14, 0.346),
    "Graz": (82.80, 5.36, 4.29, 4.10, 3.28, 0.707),
    "Tirol": (82.80, 6.66, 5.33, 5.82, 4.66, 0.514),
    "Innsbruck": (82.80, 8.31, 6.65, 5.45, 4.36, 0.612),
    "Vorarlberg": (82.80, 4.21, 3.37, 3.95, 3.16, 0.487),
    "Wien": (82.80, 6.58, 5.26, 4.88, 3.90, 0.588),
    "Kleinwalsertal": (82.80, 16.67, 13.34, 9.60, 7.68, 0.350),
}
# Grid areas that switch to the power price in 2027 (SNE-T-V 2027 § 5 Abs. 2) -> (from, €/kW and month up to
# 10 kW, above 10 kW, AP, SNAP/WiNAP). The prices for interruptible supply stay those of AREAS_2027.
SWITCH_2027 = {
    "Kärnten": ("2027-07-01", 3.51, 5.27, 7.79, 6.23),
    "Klagenfurt": ("2027-07-01", 2.50, 3.75, 5.68, 4.54),
    "Salzburg": ("2027-10-01", 2.10, 3.15, 5.18, 4.14),
}

# Levies of a grid area on network level 7 that its grid operator lists for all
# its customers (ct/kWh, net): year -> name -> price.
AREA_LEVIES = {
    # Salzburger Gebrauchsabgabe (Salzburg Netz price sheet "Zuschläge zum Systemnutzungsentgelt" 01/2026);
    # 2027: the value of 2026 until the sheet for 2027 is published.
    "Salzburg": {2026: {"Gebrauchsabgabe": 0.3789}, 2027: {"Gebrauchsabgabe": 0.3789}},
}
AREA_LEVIES_NOTE = {("Salzburg", 2027): "Gebrauchsabgabe Salzburg: Wert 2026 (Preisblatt Salzburg Netz 01/2026)"}

SOURCE_LEVIES = {
    2026: "Erneuerbaren-Förderpauschale und -Förderbeitrag 2026, Elektrizitätsabgabe (0,1 ct/kWh für Haushalte 2026); "
    "Preisblätter der Netzbetreiber 01/2026",
    2027: "Elektrizitätsabgabe 1,5 ct/kWh (§ 4 Abs. 2 ElAbgG); keine Erneuerbaren-Förderpauschale 2027 "
    "(§ 73 Abs. 1 EAG idF BGBl. I Nr. 112/2026); Erneuerbaren-Förderbeitrag 2027: Verordnung noch nicht kundgemacht "
    "(Stand 28.12.2026)",
}
# Year -> items (name, unit, price) of a household and of interruptible supply, network level 7.
LEVIES = {
    2026: {
        False: [
            ("Erneuerbaren-Förderpauschale", "year", "19.02"),
            ("Erneuerbaren-Förderbeitrag Netznutzung Pauschale", "year", "3.796"),
            ("Erneuerbaren-Förderbeitrag Netznutzung", "kwh", "0.583"),
            ("Erneuerbaren-Förderbeitrag Netzverlust", "kwh", "0.037"),
            ("Elektrizitätsabgabe", "kwh", "0.1"),
        ],
        True: [
            ("Erneuerbaren-Förderpauschale", "year", "19.02"),
            ("Erneuerbaren-Förderbeitrag Netznutzung", "kwh", "0.347"),
            ("Erneuerbaren-Förderbeitrag Netzverlust", "kwh", "0.037"),
            ("Elektrizitätsabgabe", "kwh", "0.1"),
        ],
    },
    2027: {
        False: [("Elektrizitätsabgabe", "kwh", "1.5")],
        True: [("Elektrizitätsabgabe", "kwh", "1.5")],
    },
}


def _number(value: float) -> str:
    return f"{value:.4f}".rstrip("0").rstrip(".") if value % 1 else f"{value:.1f}"


def _kwh(price: float, extra: str = "") -> str:
    return f"  - {{name: Netznutzungsentgelt, side: import, group: grid, unit: kwh, price: {_number(price)}{extra}}}"


def _template(
    area: str, interruptible: bool, year: int, valid_from: str, valid_to: str, source: str, items: list[str]
) -> tuple[Path, str]:
    slug, operator = OPERATORS[area]
    kind = "ne7-unterbrechbar" if interruptible else "ne7"
    title = f"Netzbereich {area}, Netzebene 7" + (" unterbrechbar" if interruptible else "")
    for name, price in AREA_LEVIES.get(area, {}).get(year, {}).items():
        items.append(f"  - {{name: {name}, side: import, group: levies, unit: kwh, price: {_number(price)}}}")
    if note := AREA_LEVIES_NOTE.get((area, year)):
        source = f"{source}; {note}"
    text = (
        "format: slems-tariff\nversion: 1\n"
        f"id: at/grid/{slug}/{kind}\n"
        f"name: {title}\n"
        f"grid_operator: {operator}\n"
        f"grid_area: {title}\n"
        f"household: {'false' if interruptible else 'true'}\n"
        f"country: AT\ncurrency: EUR\nyear: {year}\nparts: [grid]\n"
        f"valid_from: {valid_from}\nvalid_to: {valid_to}\n"
        f"source: \"{source}\"\n" + VAT + "items:\n" + "\n".join(items) + "\n"
    )
    return OUT / "grid" / slug / f"{valid_from}_{kind}.yaml", text


def grid_2026(area: str, interruptible: bool) -> tuple[Path, str]:
    flat, ap, snap, ap_int, snap_int, loss = AREAS_2026[area]
    items = []
    if not interruptible:
        items.append(f"  - {{name: Netznutzungsentgelt Pauschale, side: import, group: grid, unit: year, price: {_number(flat)}}}")
    work, summer = (ap_int, snap_int) if interruptible else (ap, snap)
    items += [
        _kwh(work),
        _kwh(summer, f", {SUMMER}"),
        f"  - {{name: Netzverlustentgelt, side: import, group: grid, unit: kwh, price: {_number(loss)}}}",
    ]
    if not interruptible:
        # The metering fee of the operator's price sheet where known, else the legal maximum.
        metering = METERING_BY_AREA_2026.get(area)
        name = "Messentgelt" if metering is not None else "Messentgelt (Höchstpreis)"
        items.append(
            f"  - {{name: {name}, side: import, group: grid, unit: year, price: {_number(metering or METERING_YEAR_2026)}}}"
        )
    return _template(area, interruptible, 2026, "2026-01-01", "2026-12-31", SOURCE_GRID_2026, items)


def _low_prices(price: float, first: str, last: str) -> list[str]:
    """SNAP and WiNAP items of a price level from ``first`` to ``last``, as far as it reaches their seasons."""
    items = []
    if first[5:7] <= "09":
        items.append(_kwh(price, f", {SUMMER}"))
    if last >= WINTER_FROM:
        start = f", valid_from: {WINTER_FROM}" if first < WINTER_FROM else ""
        items.append(_kwh(price, f", {WINTER}{start}"))
    return items


def grid_2027(area: str, interruptible: bool) -> list[tuple[Path, str]]:
    flat, ap, low, ap_int, low_int, loss = AREAS_2027[area]
    loss_item = f"  - {{name: Netzverlustentgelt, side: import, group: grid, unit: kwh, price: {_number(loss)}}}"
    switch = None if interruptible else SWITCH_2027.get(area)
    first_end = (date.fromisoformat(switch[0]) - timedelta(days=1)).isoformat() if switch else "2027-12-31"
    if interruptible:
        items = [_kwh(ap_int), *_low_prices(low_int, "2027-01-01", first_end), loss_item]
    else:
        items = [
            f"  - {{name: Netznutzungsentgelt Pauschale, side: import, group: grid, unit: year, price: {_number(flat)}}}",
            _kwh(ap),
            *_low_prices(low, "2027-01-01", first_end),
            loss_item,
        ]
    files = [_template(area, interruptible, 2027, "2027-01-01", first_end, SOURCE_GRID_2027, items)]
    if switch:
        start, tier1, tier2, ap_power, low_power = switch
        power = "side: import, group: grid, unit: kw_month, peak: {interval_min: 15}, min_kw: 2"
        items = [
            f"  - {{name: Netznutzungsentgelt Leistung bis 10 kW, {power}, price: {_number(tier1)}, kw_to: 10}}",
            f"  - {{name: Netznutzungsentgelt Leistung über 10 kW, {power}, price: {_number(tier2)}, kw_from: 10}}",
            _kwh(ap_power),
            *_low_prices(low_power, start, "2027-12-31"),
            loss_item,
        ]
        files.append(_template(area, interruptible, 2027, start, "2027-12-31", SOURCE_GRID_2027, items))
    return files


def levies(year: int, interruptible: bool) -> tuple[Path, str]:
    kind = "ne7-unterbrechbar" if interruptible else "ne7"
    title = "Abgaben Österreich, Netzebene 7" + (" unterbrechbar" if interruptible else " (Haushalt)")
    items = [
        f"  - {{name: {name}, side: import, group: levies, unit: {unit}, price: {price}}}"
        for name, unit, price in LEVIES[year][interruptible]
    ]
    text = (
        "format: slems-tariff\nversion: 1\n"
        f"id: at/levies/{kind}\n"
        f"name: {title}\n"
        f"household: {'false' if interruptible else 'true'}\n"
        f"country: AT\ncurrency: EUR\nyear: {year}\nparts: [levies]\n"
        f"valid_from: {year}-01-01\nvalid_to: {year}-12-31\n"
        f"source: \"{SOURCE_LEVIES[year]}\"\n" + VAT + "items:\n" + "\n".join(items) + "\n"
    )
    return OUT / "levies" / f"{year}-01-01_{kind}.yaml", text


def main() -> None:
    files = [grid_2026(area, interruptible) for area in OPERATORS for interruptible in (False, True)]
    files += [file for area in OPERATORS for interruptible in (False, True) for file in grid_2027(area, interruptible)]
    files += [levies(year, interruptible) for year in LEVIES for interruptible in (False, True)]
    for path, text in files:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    print(f"{len(files)} templates written to {OUT}")


if __name__ == "__main__":
    main()
