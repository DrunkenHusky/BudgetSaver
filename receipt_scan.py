"""Optional local fallback for photographs of a single bright, centred till receipt."""

from statistics import median

from PIL import Image, ImageFilter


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
