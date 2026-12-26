"""Offline paper simulations. No receipt data, fonts or external OCR tools required."""

import pytest
from PIL import Image, ImageDraw

from receipt_scan import narrow, rectify


def _slip(width=180, height=1000, *, ink=True, folds=True):
    image = Image.new("L", (width, height), 236)
    pen = ImageDraw.Draw(image)
    if folds:
        for y in range(30, height - 40, 180):
            for j in range(41):
                pen.line((0, y + j + 12, width, y + j), fill=146 + 4 * abs(j - 20))
    if ink:
        # Two columns of small glyph-like shapes on the same baseline.
        for y in range(30, height - 20, 20):
            for start, end in ((8, width // 2), (width - 32, width - 8)):
                for x in range(start, end, 5):
                    pen.rectangle((x, y, x + 2, y + 5), outline=40)
    return image


def _scene(slip, x=305, angle=0):
    image = Image.new("L", (960, 1280), 45)
    image.paste(slip, (x, 113))
    return image.rotate(angle, resample=Image.Resampling.BICUBIC, fillcolor=45)


@pytest.mark.parametrize("x,angle", [(306, 0), (162, -4), (583, 6)])
def test_narrow_photo_handles_dark_margins_tilt_and_folds(x, angle):
    image = _scene(_slip(), x, angle).convert("RGB")
    original = image.tobytes()
    assert rectify(image) is None
    out = narrow(image)
    assert original == image.tobytes()
    assert out and out.mode == "L"
    assert 590 < out.width <= 704 and 3400 < out.height <= 3840
    # Both price and name columns remain legible from first to last row.
    for y in (32, 512, 972):
        mid = int(out.height * y / 1000)
        for left, right in ((0.06, 0.43), (0.84, 0.94)):
            strip = out.crop((round(left * out.width), mid - 32, round(right * out.width), mid + 32))
            lo, hi = strip.getextrema()
            assert lo < 100 and hi > 188


def test_slightly_tapered_slip_on_shadowed_background():
    image = Image.new("RGB", (900, 1200), "#343438")
    pen = ImageDraw.Draw(image)
    pen.polygon([(291, 84), (462, 84), (483, 1124), (300, 1124)], fill="#f1efda")
    pen.polygon([(294, 494), (471, 470), (473, 539), (295, 560)], fill="#9a967f")
    for y in range(120, 1100, 32):
        pen.line((312, y, 385, y), fill="#333333", width=3)
        pen.line((425, y, 450, y), fill="#333333", width=3)
    out = narrow(image)
    assert out and 3 < out.height / out.width < 7
    assert out.width > 560 and out.height <= 3840


@pytest.mark.parametrize("width,height", [(88, 480), (175, 1020), (290, 2450), (480, 2200), (320, 2601)])
def test_already_cropped_paper_is_enlarged_with_limits(width, height):
    image = _slip(width, height)
    out = narrow(image)
    assert out and width < out.width <= min(4 * width, 704)
    assert height < out.height <= min(4 * height, 3840)
    assert abs(out.width / out.height - width / height) < 0.002


@pytest.mark.parametrize("width,height", [(65, 900), (90, 350), (620, 1000), (80, 3300), (960, 640)])
def test_declines_unsupported_sizes(width, height):
    assert narrow(_slip(width, height)) is None


def test_blank_paper_or_flat_background_do_not_trigger_ocr():
    for color in (35, 218, 255):
        assert narrow(Image.new("L", (180, 980), color)) is None
    assert narrow(_scene(_slip(ink=False))) is None
    assert narrow(_scene(_slip(ink=False, folds=False))) is None


def test_multiple_receipts_and_ordinary_receipt_are_not_narrow_candidates():
    image = _scene(_slip(), 170)
    image.paste(_slip(), (570, 113))
    assert narrow(image) is None
    assert narrow(_scene(_slip(width=440))) is None


def test_large_photo_uses_original_detail_and_returns_a_bounded_clean_copy():
    scene = Image.new("L", (2700, 3600), 65)
    scene.info["test_property"] = "synthetic"
    scene.paste(_slip().resize((540, 3000), Image.Resampling.BILINEAR), (750, 210))
    candidate = narrow(scene)
    assert candidate is not None
    assert 600 < candidate.width <= 704 and 3350 < candidate.height <= 3840
    assert candidate.mode == "L" and not candidate.info
    assert scene.info["test_property"] == "synthetic"
    for side in (0.2, 0.85):
        x = round(candidate.width * side)
        lo, hi = candidate.crop((x, 400, x + 32, 2900)).getextrema()
        assert lo < 80 and hi > 235
    # The first character in the footer sits nearer the paper edge than the body text.
    footer = candidate.crop(
        (0, round(0.8 * candidate.height), round(0.055 * candidate.width), candidate.height)
    )
    assert footer.getextrema()[0] < 80


def test_rejects_oversize_before_decoding():
    class Oversize:
        width, height = 4800, 5600

        def convert(self, _mode):
            pytest.fail("The size guard must run before image decoding")

    assert narrow(Oversize()) is None


def test_corrects_opposite_line_tilts_above_and_below_a_fold():
    paper = Image.new("L", (440, 2100), 225)
    pen = ImageDraw.Draw(paper)
    for row in range(50, 2060, 30):
        slope = 0.035 if row < 1050 else -0.035
        for x in range(25, 416, 10):
            y = round(row + slope * (x - paper.width / 2))
            pen.rectangle((x, y - 3, x + 5, y + 3), outline=30)
    out = narrow(paper)
    assert out
    scale = out.height / paper.height
    for row in (500, 1520):
        baseline = round(row * scale)
        peaks = []
        for x in (45, 365):
            area = out.crop((round(x * scale), baseline - 21, round((x + 30) * scale), baseline + 21))
            ink = area.point(lambda p: 255 if p < 150 else 0).getbbox()
            assert ink
            peaks.append((ink[1] + ink[3]) / 2)
        assert abs(peaks[0] - peaks[1]) < 5
