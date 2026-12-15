import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import alert_map
from district_render import (
    BG,
    CLOCK_BOX,
    CREDIT_BOX,
    DEMO_BOX,
    LEGEND_BOX,
    NOTICE_BOX,
    OVERLAY_BOXES,
    SIZE,
    Statuses,
    paint_legend,
    paint_side_notes,
    projection,
)


def bbox(box=None):
    a, b, _ = projection() if box is None else projection(box)
    coords = [
        point
        for collection in (a, b)
        for g in collection.values()
        for polygon in g
        for ring in polygon
        for point in ring
    ]
    x, y = zip(*coords)
    return min(x), min(y), max(x), max(y)


def text_mask(img):
    return ImageChops.difference(img, Image.new('RGB', SIZE, BG)).convert('L')


class WideMapLayoutTests(unittest.TestCase):
    def test_side_layout_really_enlarges_map(self):
        base = bbox((50, 88, 1230, 554))
        footer = bbox((50, 14, 1230, 550))
        wide = bbox()
        self.assertGreater(wide[3] - wide[1], (base[3] - base[1]) * 1.45)
        self.assertGreater(wide[2] - wide[0], (footer[2] - footer[0]) * 1.25)
        self.assertGreaterEqual(wide[1], 12)
        self.assertLessEqual(wide[3], 708)

    def test_side_panels_clear_of_polygons_strokes_and_markers(self):
        mask = Image.new('1', SIZE)
        draw = ImageDraw.Draw(mask)
        a, b, points = projection()
        for shapes in (a, b):
            for polygons in shapes.values():
                for outside, *holes in polygons:
                    draw.polygon(outside, fill=1)
                    draw.line(outside + outside[:1], fill=1, width=4)
        for x, y in points.values():
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=1)
        for box in OVERLAY_BOXES:
            with self.subTest(box=box):
                self.assertIsNone(mask.crop(box).getbbox())

    def test_labels_stay_inside_panels_at_wide_clock_and_count(self):
        for language in ('en', 'uk', 'ru'):
            with self.subTest(language=language):
                self.check_panels(language)

    def check_panels(self, language):
        img = Image.new('RGB', SIZE, BG)
        draw = ImageDraw.Draw(img)
        stamp = datetime(2026, 11, 28, 16, 58, 58, tzinfo=timezone.utc)
        paint_legend(draw, language)
        paint_side_notes(
            draw, stamp, Statuses((), (), 999), stamp, alert_map.ZONE, demo=True, language=language
        )
        actual = text_mask(img)
        for box in (LEGEND_BOX, CREDIT_BOX, CLOCK_BOX, NOTICE_BOX, DEMO_BOX):
            self.assertIsNotNone(actual.crop(box).getbbox(), box)
        inside = Image.new('L', SIZE)
        draw = ImageDraw.Draw(inside)
        for x0, y0, x1, y1 in OVERLAY_BOXES:
            draw.rectangle((x0, y0, x1 - 1, y1 - 1), fill=255)
        outside = ImageChops.multiply(actual, ImageChops.invert(inside))
        self.assertIsNone(outside.getbbox())


if __name__ == '__main__':
    unittest.main()
