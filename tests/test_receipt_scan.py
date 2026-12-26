"""Synthetic paper geometry only. These tests need no external photos or OCR service."""

import pytest
from PIL import Image, ImageDraw

from receipt_scan import rectify


def till_slip(ink=True, background=55, paper=242):
    image = Image.new("L", (960, 1280), background)
    draw = ImageDraw.Draw(image)
    draw.rectangle((260, 100, 699, 1179), fill=paper)
    if ink:
        for y in range(160, 1130, 32):
            draw.rectangle((290, y, 496, y + 6), fill=34)
            draw.rectangle((610, y, 665, y + 6), fill=34)
    return image


@pytest.mark.parametrize("degrees", [-6, 0, 6])
@pytest.mark.parametrize("mode", ["L", "RGB"])
def test_rotated_centred_paper_is_straightened_without_mutating_original(degrees, mode):
    im = till_slip().rotate(degrees, resample=Image.Resampling.BICUBIC, fillcolor=55).convert(mode)
    original = im.tobytes()
    out = rectify(im)
    assert im.tobytes() == original
    assert out and out.mode == "L"
    assert 420 < out.width < 460 and 1050 < out.height < 1100
    # Left-hand description and right-hand amount remain on the same row.
    for y in (60, 540, 1020):
        for x in (60, 370):
            assert min(out.getpixel((x, yy)) for yy in range(y - 12, y + 13)) < 100


def test_light_trapezoid_on_dark_table():
    im = Image.new("L", (960, 1280), 53)
    draw = ImageDraw.Draw(im)
    draw.polygon([(280, 95), (708, 142), (652, 1175), (265, 1156)], fill=235)
    for y in range(164, 1100, 31):
        draw.line([(310, y), (615, y + 28)], fill=40, width=5)
    candidate = rectify(im)
    assert candidate and 385 < candidate.width < 435
    assert 1000 < candidate.height < 1080


@pytest.mark.parametrize("size", [(320, 560), (1550, 980), (530, 1500), (2000, 2650)])
def test_small_wide_narrow_and_oversize_inputs_do_not_trigger_crop(size):
    assert rectify(till_slip().resize(size)) is None


def test_no_confident_paper_outline():
    assert rectify(Image.new("L", (960, 1280), 255)) is None
    assert rectify(Image.new("L", (960, 1280), 32)) is None
    assert rectify(till_slip(ink=False)) is None
    assert rectify(till_slip(background=228)) is None
    assert rectify(till_slip(paper=149)) is None
    assert rectify(till_slip().rotate(24, fillcolor=55)) is None


@pytest.mark.parametrize("offset", [(0, -140), (0, 140), (-290, 0), (290, 0)])
def test_missing_edges_do_not_guess_a_crop(offset):
    table = Image.new("L", (960, 1280), 55)
    table.paste(till_slip(), offset)
    assert rectify(table) is None
