#!/usr/bin/env python3
"""Compile public OCHA boundaries and the static Tryvoha catalogue (not alerts)."""

import argparse
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

OCHA = 'https://gis.unocha.org/server/rest/services/Hosted/'
BOUNDARIES = OCHA + 'UKR_Simplified_Boundaries/FeatureServer'
COMMUNITIES = OCHA + 'cod_ab_ukr/FeatureServer/6'
CATALOGUE = 'https://tryvoha.online/api/v1/regions'
# Verified renamed districts (Ukrainian resolutions 2405-IX and 3984-IX).
RAION_NAMES = {'Володимир-Волинський район': 'Володимирський', 'Красноградський район': 'Берестинський'}
# Municipal alerts, not oblast-wide alerts (even if the API calls one a state).
CITY_PARENTS = {
    'm-xarkiv-ta-xarkivska-teritorialna-gromada': 'UA63',
    'm-zaporizzia-ta-zaporizka-teritorialna-gromada': 'UA23',
    'm-mikolayiv-ta-mikolayivska-teritorialna-gromada': 'UA48',
}


def norm(name):
    name = unicodedata.normalize('NFKC', name).casefold()
    return ''.join(c for c in re.sub(r'\b(?:район|область)\b', '', name) if c.isalnum())


def query(layer, fields, geometry=False, centroid=False):
    data = dict(
        where='1=1',
        outFields=fields,
        returnGeometry=str(geometry).lower(),
        f='geojson' if geometry else 'json',
        outSR=4326,
    )
    if geometry:
        data['geometryPrecision'] = 4
    if centroid:
        data['returnCentroid'] = 'true'
    return layer + '/query?' + urlencode(data)


def load(path, url):
    if path and path.is_file():
        data = json.loads(path.read_text())
    else:
        with urlopen(url, timeout=25) as response:
            data = json.load(response)
    if isinstance(data, dict) and ('error' in data or data.get('exceededTransferLimit')):
        raise ValueError(f'incomplete data from {url}')
    return data


def ring_contains(ring, point):
    x, y = point
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def contains(geometry, point):
    coords = geometry['coordinates']
    polygons = [coords] if geometry['type'] == 'Polygon' else coords
    return any(
        ring_contains(shell, point) and not any(ring_contains(hole, point) for hole in holes)
        for shell, *holes in polygons
    )


def community_codes(attributes, raions):
    """Match the boundary layer's UA identifiers, not a different P-code namespace."""
    # Current COD-AB exposes national codes as srcid; older exports used pcode.
    for suffix in ('srcid', 'pcode'):
        parent, district, community = (attributes.get(f'adm{n}_{suffix}') for n in (1, 2, 3))
        if district in raions and raions[district][0] == parent and isinstance(community, str) and community:
            return {'adm1_pcode': parent, 'adm2_pcode': district, 'adm3_pcode': community}
    raise ValueError('community has no matching oblast and district identifiers in the boundary layer')


def build(inputs):
    def source(filename, url):
        return load(inputs / filename if inputs else None, url)

    catalog = source('regions.json', CATALOGUE)
    catalog = catalog if isinstance(catalog, list) else catalog['regions']
    if len({r['slug'] for r in catalog}) != len(catalog):
        raise ValueError('duplicate catalogue slug')
    oblast_rows = source('ocha-oblasts.geojson', query(BOUNDARIES + '/1', 'adm1_pcode,adm1_name1', True))[
        'features'
    ]
    raion_rows = source(
        'ocha-raions.geojson', query(BOUNDARIES + '/2', 'adm2_pcode,adm2_name1,adm1_pcode', True)
    )['features']
    community_rows = source(
        'ocha-centroids.json',
        query(
            COMMUNITIES,
            'adm3_name1,adm3_pcode,adm2_pcode,adm1_pcode,adm1_srcid,adm2_srcid,adm3_srcid',
            centroid=True,
        ),
    )['features']
    oblasts = {x['properties']['adm1_pcode']: x['geometry'] for x in oblast_rows}
    raions = {
        x['properties']['adm2_pcode']: [x['properties']['adm1_pcode'], x['geometry']] for x in raion_rows
    }
    if len(oblasts) != len(oblast_rows) or len(raions) != len(raion_rows):
        raise ValueError('duplicate P-code in geometry')
    if len(oblasts) < 27 or len(raions) < 139:
        raise ValueError('incomplete OCHA geometry')
    if any(parent not in oblasts for parent, _ in raions.values()):
        raise ValueError('district references an unknown oblast')
    for g in list(oblasts.values()) + [g for _, g in raions.values()]:
        if g['type'] not in ('Polygon', 'MultiPolygon') or not g['coordinates']:
            raise ValueError('invalid boundary geometry')

    oblast_names = {norm(f['properties']['adm1_name1']): f['properties']['adm1_pcode'] for f in oblast_rows}
    raion_names = defaultdict(list)
    for f in raion_rows:
        p = f['properties']
        raion_names[p['adm1_pcode'], norm(p['adm2_name1'])].append(p['adm2_pcode'])
    community_names = defaultdict(list)
    for f in community_rows:
        p = f['attributes']
        codes = community_codes(p, raions)
        if p['adm3_name1']:
            community_names[norm(p['adm3_name1'])].append(dict(f, attributes=codes))

    routes, state_parents, points = {}, {}, {}
    for r in catalog:
        slug, kind = r['slug'], r['type']
        if kind != 'state' or slug in CITY_PARENTS:
            continue
        parent = 'UA80' if slug == 'kyiv' else oblast_names.get(norm(r['name_uk']))
        if not parent:
            raise ValueError(f'unmapped oblast: {slug}')
        state_parents[slug] = parent
        routes[slug] = [
            kind,
            'raion' if slug == 'kyiv' else 'oblast',
            'UA8000' if slug == 'kyiv' else parent,
            parent,
        ]

    used_raions = set()
    for r in catalog:
        slug, kind = r['slug'], r['type']
        if slug in routes:
            continue
        parent = CITY_PARENTS.get(slug) or state_parents.get(r['oblast_slug'])
        name = r['name_uk']
        if kind == 'district':
            matches = raion_names[parent, norm(RAION_NAMES.get(name, name))]
            if len(matches) != 1 or matches[0] in used_raions:
                raise ValueError(f'unmapped/duplicate district: {slug}, {matches}')
            used_raions.add(matches[0])
            routes[slug] = [kind, 'raion', matches[0], parent]
        elif kind == 'community' or slug in CITY_PARENTS:
            short = name.rsplit(' та ', 1)[-1].removesuffix(' територіальна громада')
            options = [
                f
                for f in community_names[norm(short)]
                if parent is None or f['attributes']['adm1_pcode'] == parent
            ]
            if len(options) == 1:
                f = options[0]
                p, center = f['attributes'], f.get('centroid')
                if center:
                    pos = [center['x'], center['y']]
                    if contains(raions[p['adm2_pcode']][1], pos):
                        points[p['adm3_pcode']] = [round(x, 5) for x in pos]
                        routes[slug] = [kind, 'point', p['adm3_pcode'], p['adm1_pcode']]
                        continue
            # A shared name is not an identity. Keep candidates for uncertainty only.
            candidates = sorted({f['attributes']['adm2_pcode'] for f in options})
            routes[slug] = [kind, 'unlocated', candidates, parent]
        else:
            raise ValueError(f'unsupported catalogue type: {kind}')

    if not points:
        raise ValueError('no community centroids matched; refusing to replace the map')
    return {
        'schema': 1,
        'sources': {
            'oblasts': BOUNDARIES + '/1',
            'raions': BOUNDARIES + '/2',
            'community_centroids': COMMUNITIES,
            'catalogue': CATALOGUE,
        },
        'oblasts': oblasts,
        'raions': raions,
        'points': points,
        'routes': routes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inputs', type=Path, help='use cached API files when present')
    parser.add_argument('--output', type=Path, required=True)
    opts = parser.parse_args()
    data = build(opts.inputs)
    opts.output.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':'), sort_keys=True) + '\n')
    counts = {
        k: sum(r[1] == k for r in data['routes'].values()) for k in ('oblast', 'raion', 'point', 'unlocated')
    }
    print(len(data['oblasts']), 'oblast outlines;', len(data['raions']), 'district polygons;', counts)
    print(
        'Unlocated catalogue entries:',
        ', '.join(slug for slug, route in data['routes'].items() if route[1] == 'unlocated'),
    )


if __name__ == '__main__':
    main()
