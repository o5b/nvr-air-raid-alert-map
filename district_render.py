"""Paint confirmed regional, district, and community statuses without target data."""

import json
from dataclasses import dataclass
from functools import lru_cache
from math import cos, radians
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

SIZE = (1280, 720)
DATA = Path(__file__).resolve().parent / 'data' / 'ukraine-raion-map.json'
BG = '#0B1324'
COLORS = {'none': '#285166', 'unknown': '#495363', 'red': '#E65363', 'yellow': '#F0BE57'}
LEVELS = {'none': 0, 'unknown': 1, 'yellow': 2, 'red': 3}
# Rectangles use left/top/right/bottom. The corner panels sit outside the
# actual silhouette, not just outside a rectangular crop of it.
MAP_BOX = (110, 14, 1170, 706)
LEGEND_BOX = (14, 438, 444, 644)
CREDIT_BOX = (14, 650, 444, 712)
CLOCK_BOX = (1038, 16, 1270, 198)
NOTICE_BOX = (1000, 520, 1270, 710)
DEMO_BOX = (14, 16, 202, 124)
OVERLAY_BOXES = (LEGEND_BOX, CREDIT_BOX, CLOCK_BOX, NOTICE_BOX, DEMO_BOX)


# Labels are intentionally short: the map often occupies only a quarter screen.
LABELS = {
    'en': {
        'levels': ('Red level', 'Yellow level', 'No alert reported', 'No data'),
        'point': 'Dot: community alert',
        'borders': 'Boundaries: OCHA COD-AB',
        'city': 'Kyiv',
        'data': 'Data',
        'unlocated': 'Not mapped:',
        'notice': ('Not a substitute for', 'sirens or official', 'alerts'),
        'demo': ('DEMO', 'NOT LIVE', 'DATA'),
        'missing': 'NO CURRENT DATA',
    },
    'uk': {
        'levels': ('Червоний рівень', 'Жовтий рівень', 'Про тривогу не повідомлено', 'Немає даних'),
        'point': 'Точка — тривога в громаді',
        'borders': 'Межі: OCHA COD-AB',
        'city': 'Київ',
        'data': 'Дані',
        'unlocated': 'Не нанесено:',
        'notice': ('Не замінює сирени', 'та офіційні', 'сповіщення'),
        'demo': ('ДЕМО', 'НЕ ПОТОЧНІ', 'ТРИВОГИ'),
        'missing': 'НЕМАЄ АКТУАЛЬНИХ ДАНИХ',
    },
    'ru': {
        'levels': ('Красный уровень', 'Жёлтый уровень', 'Нет сообщения о тревоге', 'Нет данных'),
        'point': 'Точка — тревога в громаде',
        'borders': 'Границы: OCHA COD-AB',
        'city': 'Киев',
        'data': 'Данные',
        'unlocated': 'Не отображено тревог:',
        'notice': ('Не заменяет сирены', 'и официальные', 'оповещения'),
        'demo': ('ДЕМО', 'НЕ ТЕКУЩИЕ', 'ТРЕВОГИ'),
        'missing': 'НЕТ АКТУАЛЬНЫХ ДАННЫХ',
    },
}


@dataclass(frozen=True)
class Statuses:
    fills: tuple
    dots: tuple
    unlocated: int


@lru_cache(maxsize=1)
def data():
    package = json.loads(DATA.read_text(encoding='utf-8'))
    if package['schema'] != 1 or not package['raions'] or not package['routes']:
        raise ValueError('invalid boundary package')
    by_region = {region: [] for region in package['oblasts']}
    for code, (region, _) in package['raions'].items():
        by_region[region].append(code)
    package['by_region'] = by_region
    return package


def assign(rows):
    geo = data()
    routes = geo['routes']
    by_region = geo['by_region']
    covered = {route[2] for route in routes.values() if route[1] == 'raion'}
    fills = {code: 'none' if code in covered else 'unknown' for code in geo['raions']}
    dots = {}
    unsure = set()
    unlocated = 0

    def mark(mapping, key, level):
        if LEVELS[level] > LEVELS[mapping.get(key, 'none')]:
            mapping[key] = level

    for row in rows:
        slug, kind, level = row['slug'], row['type'], row['level']
        if (
            not isinstance(slug, str)
            or not slug
            or kind not in ('state', 'district', 'community')
            or level not in ('red', 'yellow')
        ):
            raise ValueError('invalid alert row')
        parent_slug = row.get('oblast_slug')
        if parent_slug is not None and not isinstance(parent_slug, str):
            raise ValueError('invalid oblast reference')
        parent_route = routes.get(parent_slug)
        reported_parent = parent_route[3] if parent_route and parent_route[1] == 'oblast' else None
        route = routes.get(slug)
        # Tryvoha sets oblast_slug to the row's own slug for some state-level
        # records, including cities reported as state. It is not another parent.
        self_parent = kind == 'state' and parent_slug == slug
        if route and route[0] == kind and (not parent_slug or self_parent or reported_parent == route[3]):
            _, scope, target, region = route
            if scope == 'oblast':
                for code in by_region[target]:
                    mark(fills, code, level)
                continue
            if scope == 'raion':
                mark(fills, target, level)
                continue
            if scope == 'point':
                mark(dots, target, level)
                continue
            if scope == 'unlocated':
                uncertainty = target or by_region.get(region) or fills
                unsure.update(uncertainty)
                unlocated += 1
                continue
        # Do not infer an all-clear or incorrectly broaden a positive warning.
        unsure.update(by_region.get(reported_parent) or fills)
        if route and route[3] and reported_parent != route[3]:
            unsure.update(by_region[route[3]])
        unlocated += 1
    for code in unsure:
        mark(fills, code, 'unknown')
    return Statuses(tuple(sorted(fills.items())), tuple(sorted(dots.items())), unlocated)


def rings(g):
    coords = g['coordinates']
    return [coords] if g['type'] == 'Polygon' else coords


@lru_cache(maxsize=3)
def projection(box=MAP_BOX):
    geo = data()
    oblasts = {k: rings(g) for k, g in geo['oblasts'].items()}
    raions = {k: rings(g) for k, (_, g) in geo['raions'].items()}
    vertices = [
        p
        for collection in (oblasts, raions)
        for polygons in collection.values()
        for polygon in polygons
        for ring in polygon
        for p in ring
    ]
    xs, ys = zip(*vertices)
    min_x, min_y, max_x, max_y = min(xs), min(ys), max(xs), max(ys)
    aspect = cos(radians(49))
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    scale = min(w / (aspect * (max_x - min_x)), h / (max_y - min_y))
    left = x0 + (w - scale * aspect * (max_x - min_x)) / 2
    top = y0 + (h - scale * (max_y - min_y)) / 2

    def xy(p):
        x, y = p
        return round(left + (x - min_x) * aspect * scale), round(top + (max_y - y) * scale)

    def project(polygons):
        return [[list(map(xy, ring)) for ring in polygon] for polygon in polygons]

    return (
        {k: project(p) for k, p in oblasts.items()},
        {k: project(p) for k, p in raions.items()},
        {k: xy(p) for k, p in geo['points'].items()},
    )


@lru_cache(maxsize=16)
def font(size, bold=False):
    return ImageFont.truetype('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf', size)


def paint_map(draw, fills, dots, box=MAP_BOX):
    outlook, districts, positions = projection(box)
    fills = dict(fills)
    # Draw ring holes before the small independent cities nested within them.
    for code in sorted(districts, key=lambda key: key in ('UA8000', 'UA8500')):
        for exterior, *holes in districts[code]:
            draw.polygon(exterior, fill=COLORS[fills.get(code, 'unknown')], outline='#8191AA')
            for hole in holes:
                draw.polygon(hole, fill=BG, outline='#8191AA')
    for polygons in outlook.values():
        for polygon in polygons:
            for ring in polygon:
                draw.line(ring + ring[:1], fill='#C4D0E2', width=2)
    for code, level in sorted(dots, key=lambda item: LEVELS[item[1]]):
        x, y = positions[code]
        draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=COLORS[level], outline='#FCF5EC', width=2)


@lru_cache(maxsize=4)
def backdrop(fills, dots, language):
    img = Image.new('RGB', SIZE, BG)
    draw = ImageDraw.Draw(img)
    paint_map(draw, fills, dots)
    paint_legend(draw, language)
    return img


def paint_legend(draw, language='en'):
    labels = LABELS[language]
    for y, status, label in zip((448, 486, 524, 562), ('red', 'yellow', 'none', 'unknown'), labels['levels']):
        draw.rounded_rectangle((24, y + 4, 47, y + 25), radius=4, fill=COLORS[status])
        draw.text((60, y), label, font=font(24), fill='#E0E9F5')
    draw.ellipse((28, 603, 44, 619), fill=COLORS['red'], outline='#FCF5EC', width=2)
    draw.text((60, 598), labels['point'], font=font(24), fill='#E0E9F5')
    draw.text((24, 653), 'Tryvoha.online', font=font(20), fill='#AAC0D9')
    draw.text((24, 678), labels['borders'], font=font(18), fill='#AAC0D9')


def paint_side_notes(draw, stamp, statuses, now, zone, demo, language='en'):
    labels = LABELS[language]
    x = 1256
    draw.text((x, 22), labels['city'], anchor='ra', font=font(25, True), fill='#E0E9F5')
    draw.text(
        (x, 48), now.astimezone(zone).strftime('%H:%M:%S'), anchor='ra', font=font(40, True), fill='#F5F7FB'
    )
    draw.text((x, 109), labels['data'], anchor='ra', font=font(22), fill='#AAC0D9')
    label = '—' if stamp is None else stamp.astimezone(zone).strftime('%H:%M:%S')
    draw.text((x, 136), label, anchor='ra', font=font(31, True), fill='#E0E9F5')
    if statuses is not None and statuses.unlocated:
        label_size = 20 if language == 'ru' else 21
        draw.text((x, 543), labels['unlocated'], anchor='ra', font=font(label_size), fill='#FFD9AB')
        draw.text((x, 571), str(statuses.unlocated), anchor='ra', font=font(24, True), fill='#FFD9AB')
    for y, text in zip((623, 648, 673), labels['notice']):
        draw.text((x, y), text, anchor='ra', font=font(21), fill='#AAC0D9')
    if demo:
        draw.text((24, 26), labels['demo'][0], font=font(26, True), fill='#FFE3BA')
        draw.text((24, 61), labels['demo'][1], font=font(19, True), fill='#FFE3BA')
        draw.text((24, 83), labels['demo'][2], font=font(19, True), fill='#FFE3BA')


def render(stamp, statuses, now, zone, demo=False, language='en'):
    img = backdrop(statuses.fills if statuses else (), statuses.dots if statuses else (), language).copy()
    draw = ImageDraw.Draw(img)
    paint_side_notes(draw, stamp, statuses, now, zone, demo, language)
    if statuses is None:
        draw.rounded_rectangle((225, 266, 1055, 385), radius=15, fill='#2C2029', outline='#FDBA72', width=3)
        draw.text((640, 323), LABELS[language]['missing'], anchor='mm', font=font(40, True), fill='#FFE3BA')
    return img
