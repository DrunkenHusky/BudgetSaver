"""Optional local fallback for photographs of a single bright, centred till receipt."""

import re
from itertools import pairwise
from statistics import median

from PIL import Image, ImageChops, ImageFilter


def _fit(points):
    """Estimate a straight edge with a robust slope from distant pairs of samples."""
    if len(points) < 10:
        return None
    third = len(points) // 3
    slope = median((b - a) / (j - i) for i, a in points[:third] for j, b in points[-third:])
    intercept = median(x - y * slope for y, x in points)
    if abs(slope) > 0.24 or median(abs(x - y * slope - intercept) for y, x in points) > 3:
        return None
    return slope, intercept


def _edges(mask, horizontal):
    """Find consistent dark margins on opposite sides of the centre of the photo."""
    width, height = mask.size if horizontal else mask.size[::-1]
    px = mask.load()
    pixel = (lambda x, y: px[x, y]) if horizontal else (lambda x, y: px[y, x])
    left, right = [], []
    for y in range(height // 3, 2 * height // 3, 2):
        threshold = max(152, pixel(width // 2, y) - (19 if horizontal else 32))
        a = next((x for x in range(width // 2, 0, -1) if pixel(x, y) < threshold), 0)
        b = next((x for x in range(width // 2, width) if pixel(x, y) < threshold), width)
        if 0 < a < b < width:
            # Restore the paper boundary after the nine-pixel maximum filter.
            left.append((y, a + 5))
            right.append((y, b - 4))
    return _fit(left), _fit(right)


def rectify(im: Image.Image) -> Image.Image | None:
    """Return a greyscale OCR candidate, or None if a paper frame is not clear."""
    if im.height < 900 or not 0.55 <= im.width / im.height <= 1.1 or max(im.size) > 2600:
        return None
    gray = im.convert("L")
    preview = gray.copy()
    preview.thumbnail((360, 360))
    w, h = preview.size
    # Small dark letters should not count as the paper boundary.
    mask = preview.filter(ImageFilter.MaxFilter(9))
    left, right = _edges(mask, True)
    top, bottom = _edges(mask, False)
    if not (left and right and top and bottom):
        return None
    if abs(left[0] - right[0]) > 0.12 or abs(top[0] - bottom[0]) > 0.12:
        return None
    # Glare can hide a nearly horizontal top edge. Align it with the bottom
    # around the centre, then blend in the angle perpendicular to the left edge.
    if abs(top[0] - bottom[0]) > 0.03 and abs(top[0]) < 0.08:
        slope = (bottom[0] - left[0]) / 2
        top = slope, top[1] + w * (top[0] - bottom[0]) / 2

    def corner(v, s):
        # Intersect x = v[0] * y + v[1] with y = s[0] * x + s[1].
        x = (v[1] + s[1] * v[0]) / (1 - v[0] * s[0])
        y = s[1] + x * s[0]
        return x * im.width / w, y * im.height / h

    tl, bl, br, tr = corner(left, top), corner(left, bottom), corner(right, bottom), corner(right, top)
    if not all(0 < x < im.width and 0 < y < im.height for x, y in (tl, bl, br, tr)):
        return None
    width = round((br[0] + tr[0] - tl[0] - bl[0]) / 2)
    height = round((bl[1] + br[1] - tl[1] - tr[1]) / 2)
    if not (0.25 * im.width < width < 0.88 * im.width and height > max(0.6 * im.height, 1.4 * width)):
        return None
    quad = (*tl, *bl, *br, *tr)
    # Skip plain shapes and noisy backgrounds, even if they have straight edges.
    sample = gray.transform((100, 180), Image.Transform.QUAD, quad, Image.Resampling.BILINEAR)
    hist = sample.crop((6, 6, 94, 174)).histogram()
    if sum(hist[185:]) < 0.70 * sum(hist) or sum(hist[:165]) < 0.005 * sum(hist):
        return None
    return gray.transform((width, height), Image.Transform.QUAD, quad, Image.Resampling.BICUBIC)


def _strip(preview: Image.Image):
    """Follow long bright strips even when they do not include the image centre."""
    w, h = preview.size
    # Join the small gaps left by print. The filter expands both edges by two pixels.
    mask = preview.filter(ImageFilter.MaxFilter(5)).tobytes()
    rows = []
    for y in range(0, h, 2):
        runs = sorted(
            (m.span() for m in re.finditer(rb"[\xa0-\xff]+", mask[y * w : (y + 1) * w])),
            key=lambda span: span[1] - span[0],
            reverse=True,
        )
        if not runs:
            continue
        a, b = runs[0]
        if not (0 < a < b < w and 12 < b - a < 0.31 * h):
            continue
        if len(runs) > 1 and runs[1][1] - runs[1][0] > (b - a) * 0.65:
            continue
        rows.append((y, a + 2, b - 2))
    if len(rows) < h * 0.20:
        return None
    left = _fit([(y, a) for y, a, _ in rows])
    right = _fit([(y, b) for y, _, b in rows])
    if not left or not right or abs(left[0] - right[0]) > 0.06:
        return None
    aligned = [
        y
        for y, a, b in rows
        if abs(left[0] * y + left[1] - a) <= 3 and abs(right[0] * y + right[1] - b) <= 3
    ]
    if len(aligned) < h * 0.20 or len(aligned) * 2 < 0.72 * (aligned[-1] - aligned[0]):
        return None
    tilt = (left[0] + right[0]) / 2

    def ends(y, top):
        # The first complete row crosses the lower of the two top corners.
        a, b = left[0] * y + left[1], right[0] * y + right[1]
        dy = (b - a) * tilt
        adjust = min if top else max
        return (a, y + adjust(0, dy)), (b, y + adjust(0, -dy))

    tl, tr = ends(aligned[0] + 2, True)
    bl, br = ends(aligned[-1], False)
    corners = tl, bl, br, tr
    if not all(0 <= x <= w and -2 <= y <= h + 2 for x, y in corners):
        return None
    return corners


def _level_rows(paper: Image.Image) -> Image.Image:
    """Straighten lines across folds by measuring local tilt in horizontal bands."""
    w, h = paper.size
    # Work on a small ink-density map. Dark strokes count more than faint grey shadows.
    width = min(360, w, round(w * 2400 / h))
    height = round(h * width / w)
    ink = paper.resize((width, height), Image.Resampling.BILINEAR).point(lambda p: max(0, 180 - p))
    step = round(0.22 * width)
    radius = round(0.11 * width)

    def projection(y, slope):
        # For level text, most of the ink falls into a smaller set of scanlines.
        transform = (1, 0, 0, slope, 1, y - radius - width / 2 * slope)
        band = ink.transform(
            (width, 2 * radius), Image.Transform.AFFINE, transform, Image.Resampling.BILINEAR
        )
        density = band.resize((1, 2 * radius), Image.Resampling.BOX).tobytes()
        return sum(v * v for v in density)

    rows = []
    for y in range(0, height + 1, step):
        # Allow local corrections of at most four degrees and prefer zero when tied.
        angles = (i * 0.006 for i in range(-12, 13))
        tilt = max(angles, key=lambda a: (projection(y, a), -abs(a)))
        rows.append((round(y * h / height), tilt * w / 2))
    if rows[-1][0] < h:
        rows.append((h, rows[-1][1]))

    # Adjacent bands share their boundary so no row is duplicated or cut off at a fold.
    mesh = [((0, y, w, z), (0, y - a, 0, z - b, w, z + b, w, y + a)) for (y, a), (z, b) in pairwise(rows)]
    return paper.transform(paper.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC, fillcolor=255)


def narrow(im: Image.Image) -> Image.Image | None:
    """Return a bounded greyscale OCR candidate for an unusually long, thin receipt."""
    if (
        im.width < 72
        or im.height < 400
        or not im.height / 32 <= im.width <= im.height * 1.1
        or im.width * im.height > 26_000_000
    ):
        return None
    gray = im.convert("L")
    # Only paper detection uses a thumbnail. Retain original detail for the perspective transform.
    factor = min(1, 512 / max(im.size))
    preview = gray.resize(
        (round(im.width * factor), round(im.height * factor)), Image.Resampling.BICUBIC, reducing_gap=2
    )
    w, h = preview.size
    corners = _strip(preview)
    cropped = corners is None
    if corners is None:
        # A tightly cropped receipt may already occupy the whole frame.
        if w > 0.29 * h or sum(preview.histogram()[160:]) < 0.68 * w * h:
            return None
        corners = ((0, 0), (0, h), (w, h), (w, 0))
    tl, bl, br, tr = corners
    width = (tr[0] - tl[0] + br[0] - bl[0]) / 2 * im.width / w
    height = (bl[1] - tl[1] + br[1] - tr[1]) / 2 * im.height / h
    if not (height >= 380 and max(72, height / 32) <= width <= 0.29 * height):
        return None
    scale = min(4.0, 704 / width, 3840 / height)
    size = round(width * scale), round(height * scale)
    quad = tuple(c for x, y in corners for c in (x * im.width / w, y * im.height / h))
    # Correct the angle and enlarge in a single interpolation to preserve tiny characters.
    paper = gray.transform(size, Image.Transform.QUAD, quad, Image.Resampling.BICUBIC, fillcolor=255)
    paper.info.clear()
    if width >= 360:
        # Remove broad lighting gradients and strengthen fine strokes on high-resolution photos.
        light = paper.filter(ImageFilter.GaussianBlur(round(size[0] / 58)))
        cleaned = ImageChops.subtract(paper, light, scale=0.5, offset=255)
        if not cropped:
            # Mask shadows near the paper edges. Footer lines such as item counts
            # can start closer to the edge than the product columns.
            footer = round(size[1] * 0.75)
            for top, bottom, fraction in ((0, footer, 0.06), (footer, size[1], 0.03)):
                margin = round(size[0] * fraction)
                cleaned.paste(255, (0, top, margin, bottom))
                cleaned.paste(255, (size[0] - margin, top, size[0], bottom))
    else:
        # Small receipts have too little stroke detail for aggressive contrast enhancement.
        light = paper.resize((size[0] // 20, size[1] // 20), Image.Resampling.BOX)
        light = light.filter(ImageFilter.MaxFilter(3)).resize(size, Image.Resampling.BILINEAR)
        cleaned = ImageChops.subtract(paper, light, offset=240)
    inset = size[0] // 14
    hist = cleaned.crop((inset, inset, size[0] - inset, size[1] - inset)).histogram()
    if not 0.003 < sum(hist[:180]) / sum(hist) < 0.3:
        return None
    return _level_rows(cleaned) if width >= 360 else cleaned
