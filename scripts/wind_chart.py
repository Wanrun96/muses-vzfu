# SPDX-License-Identifier: GPL-3.0-only
"""Report the design winds in Slovak, also suitable for QGIS print layouts."""
import csv
from html import escape
import math
from pathlib import Path

from wind_rose import START, END, MONTHS, SECTORS


def number(x, digits=1):
    return f"{x:.{digits}f}".replace(".", ",")


def bearings(angle):
    return " / ".join(number(round(a, 1) % 360) + "°" for a in (angle, angle + 180))


def chart(rose, name):
    """Sector area is proportional to frequency. The belt lies across the wind axis."""
    n = sum(rose.strong_counts)
    shares = [100 * value / n for value in rose.strong_counts]
    step = 5 * math.ceil(max(shares) / 15)
    ink, muted, green, orange = "#133348", "#496473", "#087774", "#c25216"
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="800" height="500" viewBox="0 0 800 500">',
           '<rect width="800" height="500" fill="#ffffff"/>',
           '<g font-family="Arial" font-size="20">']

    def label(x, y, value, size=20, color=ink, bold=False, anchor="start"):
        weight = "bold" if bold else "normal"
        svg.append(f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="{anchor}" font-size="{size}" '
                   f'font-weight="{weight}" fill="{color}">{escape(value)}</text>')

    def point(bearing, r):
        a = math.radians(bearing)
        return 193 + r * math.sin(a), 253 - r * math.cos(a)

    def line(p, q, color, width=1, dash=""):
        style = f' stroke-dasharray="{dash}"' if dash else ""
        svg.append(f'<line x1="{p[0]:.2f}" y1="{p[1]:.2f}" x2="{q[0]:.2f}" y2="{q[1]:.2f}" '
                   f'stroke="{color}" stroke-width="{width}"{style}/>')

    label(10, 36, "Veterná ružica", 29, bold=True)
    label(788, 35, name, min(25, 830 / max(1, len(name))), muted, True, "end")
    line((10, 54), (790, 54), "#acc2c9", 2)
    for angle in range(0, 180, 45):
        line(point(angle, 149), point(angle + 180, 149), "#c5d5da")
    for i, sector in enumerate(SECTORS[::2]):
        x, y = point(i * 45, 175)
        label(x, y + 7, sector, 21, ink, True, "middle")
    for i, share in enumerate(shares):
        if not share:
            continue
        r = 149 * math.sqrt(share / (3 * step))
        x, y = point(i * 22.5 - 10.5, r)
        u, v = point(i * 22.5 + 10.5, r)
        svg.append(f'<path d="M193 253 L{x:.2f} {y:.2f} A{r:.2f} {r:.2f} 0 0 1 {u:.2f} {v:.2f} Z" '
                   f'fill="{green}"/>')
    for i in range(1, 4):
        r = 149 * math.sqrt(i / 3)
        svg.append(f'<circle cx="193" cy="253" r="{r:.2f}" fill="none" stroke="#99b7c1" stroke-width="1.5"/>')
    a, b = point(rose.belt, 155), point(rose.belt + 180, 155)
    line(a, b, "#ffffff", 8)
    line(a, b, orange, 5, "12 6")
    label(193, 467, "Kruhy  " + " · ".join(f"{i * step} %" for i in range(1, 4)), 18, muted, anchor="middle")
    months = "celý rok" if rose.months == MONTHS else "mesiace " + ", ".join(map(str, rose.months))
    label(396, 95, f"{START.year} – {END.year - 1}   /   {months}", min(21, 710 / (len(months) + 13)), muted)
    label(396, 142, "Silný vietor od " + number(rose.p90, 2) + " m/s", 24, green, True)
    count = lambda x: f"{x:,}".replace(",", " ")
    label(396, 174, f"{count(n)} z {count(sum(rose.all_counts))} hodín s vetrom", 20)
    label(396, 205, "Podiel podľa smeru, odkiaľ fúka", 20)
    line((396, 230), (790, 230), "#c5d5da")
    label(396, 268, "Os silného vetra", 21, green, True)
    label(396, 306, bearings(rose.direction), 30, ink, True)
    label(396, 352, "Os vetrolamu", 21, orange, True)
    label(396, 390, bearings(rose.belt), 30, ink, True)
    label(396, 429, "Azimuty od geografického severu", 19, muted)
    label(396, 466, "ERA5  ·  10 m  ·  Open-Meteo.com", 19, muted)
    svg.append("</g></svg>")
    return "\n".join(svg)


def write_report(rose, tab, name):
    root = Path(tab)
    (root / "veterna_ruzica.svg").write_text(chart(rose, name), encoding="utf-8")
    with (root / "veterna_ruzica.csv").open("w", newline="", encoding="utf-8-sig") as out:
        w = csv.writer(out, delimiter=";")
        w.writerow(["smer", "stred (°)", "vietor (h)", "vietor (%)", "od P90 (h)", "od P90 (%)"])
        for i, (name, all_h, strong_h) in enumerate(zip(SECTORS, rose.all_counts, rose.strong_counts)):
            w.writerow([name, number(i * 22.5), all_h, number(100 * all_h / sum(rose.all_counts), 2),
                        strong_h, number(100 * strong_h / sum(rose.strong_counts), 2)])
        w.writerow([])
        w.writerows([
            ["Zdroj", "ERA5 (ECMWF) · https://open-meteo.com/ · CC BY 4.0"],
            ["Bod mriežky (šírka, dĺžka)", *rose.grid],
            ["Roky (UTC)", START.year, END.year - 1],
            ["Mesiace", *rose.months],
            ["Platné hodiny", rose.valid], ["Bezvetrie (h)", rose.calm],
            ["P90 vo výške 10 m (m/s)", number(rose.p90, 2)],
            ["Sústredenosť smerov (R2)", number(rose.concentration, 3)],
            ["Os silného vetra", bearings(rose.direction)], ["Os vetrolamu", bearings(rose.belt)]])
