# SPDX-License-Identifier: GPL-3.0-only
"""Geometric screening of proposed access and ecological links in EPSG:5514.

A plan-view connection is a candidate for field verification. Crossings at
different levels and public right of access cannot be established by geometry.
"""
from collections import deque

from qgis.core import QgsFeature, QgsGeometry, QgsSpatialIndex
from build_helpers import geometry_parts, union_geometries


def reachable(parts, seeds, distance):
    """Flood-fill individual line parts starting at public road segments."""
    index = QgsSpatialIndex()
    for i, part in enumerate(parts):
        feature = QgsFeature()
        feature.setId(i)
        feature.setGeometry(part)
        if not index.addFeature(feature):
            raise RuntimeError(f"Cannot index road segment {i}")
    seen = set(seeds)
    queue = deque(seeds)
    while queue:
        part = parts[queue.popleft()]
        for j in index.intersects(part.boundingBox().buffered(distance)):
            if j in seen:
                continue
            if 0 <= part.distance(parts[j]) <= distance:
                queue.append(j)
                seen.add(j)
    return seen


def review(roads, fields, corridors, centres, boundary, tolerance=1.0):
    parts, seeds, owners = [], [], []
    findings = []
    for road in roads.getFeatures():
        if road["kat"] in ("zrušená", "lesná"):
            continue
        for line in geometry_parts(road.geometry()):
            if road["kat"] == "existujúca" and road["kategoria"] != "-":
                seeds.append(len(parts))
            parts.append(line)
            owners.append((road.id(), road["kod"]))
    connected = reachable(parts, seeds, tolerance)
    disconnected = {owners[i] for i in range(len(parts)) if i not in connected and owners[i][1]}
    for fid, code in sorted(disconnected):
        findings.append(dict(layer="cesty_navrh", fid=fid, code=code, reason="Overiť napojenie na verejnú cestu"))
    available = union_geometries([parts[i] for i in connected]).buffer(12, 2)
    access = []
    for field in fields.getFeatures():
        edge = QgsGeometry(field.geometry().constGet().boundary())
        length = 0 if available.isEmpty() else edge.intersection(available).length()
        access.append(dict(fid=field.id(), code=field["kod"], contact_m=round(length, 2)))
        if length < 150 and not str(field["kod"]).startswith("Z "):
            findings.append(dict(layer="hony", fid=field.id(), code=field["kod"],
                                 reason=f"Overiť prístup k honu, kontakt s napojenou sieťou {length:.0f} m"))
    nodes = [f.geometry() for f in centres.getFeatures()]
    outer = QgsGeometry(boundary.constGet().boundary())
    for corridor in corridors.getFeatures():
        geometry = corridor.geometry()
        touches = sum(0 <= geometry.distance(node) <= tolerance for node in nodes)
        reaches_edge = 0 <= geometry.distance(outer) <= tolerance
        if touches < 2 and not reaches_edge:
            findings.append(dict(layer="biokoridory", fid=corridor.id(), code=corridor["kod"],
                                 reason=f"Overiť pokračovanie biokoridoru, kontaktov s biocentrami {touches}"))
    return dict(segments=len(parts), public_seeds=len(seeds), connected=len(connected),
                tolerance_m=tolerance, access=access, issues=findings)
