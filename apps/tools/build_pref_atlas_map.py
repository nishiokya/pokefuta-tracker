"""Build preview map paths from the local _japan.geojson cache used by generate_social_ogp.

Source: 地球地図日本（国土地理院）, converted to GeoJSON by dataofjapan/land.
https://www.gsi.go.jp/kankyochiri/gm_jpn.html
https://github.com/dataofjapan/land
Run manually: python3 apps/tools/build_pref_atlas_map.py [path/to/_japan.geojson]
"""
import json
import sys
from collections import defaultdict
from math import cos, log, pi, radians, sin, tan
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def cone(lat):
    return tan(pi / 4 + radians(lat) / 2)


# Spherical Lambert conformal conic, standard parallels 33°N and 43°N.
N = log(cos(radians(33)) / cos(radians(43))) / log(cone(43) / cone(33))
F = cos(radians(33)) * cone(33)**N / N


def project(point):
    lon, lat = point
    theta = N * radians(lon - 138)
    r = 6371 * F / cone(lat)**N
    return (round(r * sin(theta)), round(r * cos(theta) - 6371 * F / cone(38)**N))


def simplify(line):
    # Canonical orientation keeps both copies of a shared boundary identical.
    if line[0] > line[-1]:
        return simplify(line[::-1])[::-1]
    x, y = line[0]
    dx, dy = line[-1][0] - x, line[-1][1] - y
    size = dx*dx + dy*dy
    def distance(p):
        a, b = p[0]-x, p[1]-y
        t = max(0, min(1, (a*dx + b*dy) / size)) if size else 0
        return (a-t*dx)**2 + (b-t*dy)**2
    i = max(range(len(line)), key=lambda j: distance(line[j]))
    if distance(line[i]) <= 1.5**2:
        return [line[0], line[-1]]
    return simplify(line[:i+1])[:-1] + simplify(line[i:])


def build(data):
    neighbors = defaultdict(set)
    rings = defaultdict(list)
    for feature in data['features']:
        geometry = feature['geometry']
        parts = geometry['coordinates']
        if geometry['type'] == 'Polygon':
            parts = [parts]
        for polygon in parts:
            for ring in polygon:
                points = [tuple(p) for p in ring]
                for a, b in zip(points, points[1:]):
                    neighbors[a].add(b)
                    neighbors[b].add(a)
                rings[feature['properties']['nam_ja']].append(points)

    paths = {}
    for name, polygons in rings.items():
        chunks = []
        for ring in polygons:
            # Start at a junction so no source ring seam splits a shared arc.
            cuts = [i for i,p in enumerate(ring[:-1]) if len(neighbors[p]) > 2]
            if cuts:
                ring = ring[cuts[0]:-1] + ring[:cuts[0]+1]
            points = list(map(project, ring))
            start = 0
            outline = []
            for i in range(1, len(ring)):
                if i == len(ring)-1 or len(neighbors[ring[i]]) > 2:
                    outline.extend(simplify(points[start:i+1])[:-1])
                    start = i
            if len(set(outline)) >= 3:
                chunks.append('M' + ' '.join(f'{x},{y}' for x,y in outline) + 'Z')
        paths[name] = ''.join(chunks)
    if len(paths) != 47 or not all(paths.values()):
        raise ValueError('Expected all 47 prefectures')
    return paths


if __name__ == '__main__':
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT/'dataset/prefecture_boundaries/_japan.geojson'
    paths = build(json.loads(source.read_text()))
    (ROOT/'apps/web/assets/pref-atlas-map.json').write_text(
        json.dumps(paths, indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
