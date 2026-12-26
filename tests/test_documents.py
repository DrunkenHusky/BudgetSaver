import io
import json
import os
import shutil
import unittest
from unittest.mock import patch

import httpx
from PIL import Image, ImageDraw, ImageFont

import documents


def photo(fmt):
    image = Image.new("RGB", (900, 440), "white")
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 44)
    except OSError:
        font = ImageFont.load_default(size=44)
    ImageDraw.Draw(image).multiline_text(
        (45, 34),
        "MIGROS\n15.03.2026\nButter 250 g      3.50\nTOTAL                3.50",
        font=font,
        fill="black",
        spacing=24,
    )
    output = io.BytesIO()
    image.save(output, fmt)
    return output.getvalue()


class DocumentTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"OLLAMA_MODEL": "", "OLLAMA_PORT": "11434", "OLLAMA_VISION": "1"})
        env.start()
        self.addCleanup(env.stop)

    def test_receipt(self):
        text = """ALDI SUISSE
        31.12.25 15:30
        3 x Vollmilch 1 l 1.75 5.25
        Bananen 0.565 kg 2.30/kg 1.30
        Joghurt 8 x 150g CHF 4,95 A
        2 Butter 250g 3.50 7.00
        Eier 6 Stk 2 3.70 7.40
        Tomme Bio 200 g
        2 x 3.50 7.00
        Käse CHF -2.50
        Total 32.90
        MwSt 2.6% 0.53
        TWINT 32.90
        EUR 31.09
        """
        with patch("documents.httpx.Client") as client:
            result = documents.extract(text.encode(), "bon.txt", "receipt")
            client.assert_not_called()
        self.assertEqual(result["shop"], "aldi")
        self.assertEqual(result["observed"], "2025-12-31")
        self.assertIsNone(result["valid_to"])
        self.assertEqual(
            [(p["name"], p["quantity"], p["unit"], p["price"]) for p in result["items"]],
            [
                ("Vollmilch", 3, "l", 5.25),
                ("Bananen", 0.565, "kg", 1.30),
                ("Joghurt", 1200, "g", 4.95),
                ("Butter", 500, "g", 7),
                ("Eier", 12, "Stk", 7.40),
                ("Tomme Bio", 400, "g", 7),
            ],
        )

    def test_flyer_date_range_and_conditions(self):
        text = """OTTO’S
        Gültig vom 29.12. bis 03.01.2027
        Äpfel 1.5 kg CHF 2.95 statt 3.30
        Kaffee 1 kg 13.– mit Supercard
        Magerquark 250 g ab 2 Stück 1.45
        Mineralwasser
        1 l
        1.95
        statt 2.95"""
        r = documents.extract(text.encode(), "import.TXT", "flyer")
        self.assertEqual(r["shop"], "ottos")
        self.assertEqual((r["valid_from"], r["valid_to"]), ("2026-12-29", "2027-01-03"))
        self.assertIsNone(r["observed"])
        self.assertTrue(all(p["promo"] for p in r["items"]))
        self.assertEqual([p["price"] for p in r["items"]], [2.95, 13, 1.45, 1.95])
        self.assertEqual(r["items"][1]["condition"], "mit Supercard")
        self.assertEqual(r["items"][2]["condition"], "ab 2 Stück")
        self.assertEqual(r["items"][3]["name"], "Mineralwasser")

    def test_no_assumed_dates(self):
        r = documents.extract(b"Lidl\nAktion bis 2027-03-01\nSpinat 1 kg 2.35", "a.txt", "flyer")
        self.assertIsNone(r["valid_from"])
        self.assertIsNone(r["valid_to"])
        self.assertTrue(r["warnings"])
        self.assertEqual(len(r["items"]), 1)
        for dates in ("01.02.2027 - 04.02.2027", "01.–04.02.2027", "2027-02-01 bis 2027-02-04"):
            r = documents.extract(dates.encode(), "a.txt", "flyer")
            self.assertEqual((r["valid_from"], r["valid_to"]), ("2027-02-01", "2027-02-04"))

    def test_input_limits(self):
        for data, name in [
            (b"", "x.txt"),
            (b"not a file", "test.jpg"),
            (b"\xff\x00", "x.txt"),
            (b"x" * (documents.MAX_BYTES + 1), "x.txt"),
        ]:
            with self.assertRaises(ValueError):
                documents.extract(data, name, "receipt")
        r = documents.extract(b"Butter 250 g 3.50\n" * 101, "bon.txt", "receipt")
        self.assertEqual(len(r["items"]), 100)
        self.assertTrue(r["warnings"])

    def test_retry_only_repairs_ambiguous_digits(self):
        scan = Image.new("L", (1700, 200), "white")
        first = "Milch 1./0\nBrot 2.5O\nBirnen 1.90"
        repeat = "Milch 1.70\nBrot 3.50\nBirnen 1.80"
        with patch("documents._ocr_pass", side_effect=[first, repeat]):
            self.assertEqual(documents._ocr(scan), "Milch 1.70\nBrot 2.5O\nBirnen 1.90")

    def test_sideways_receipt_fallback(self):
        with patch("documents._ocr_pass", side_effect=["?", "Milch 1.70"]) as ocr:
            self.assertEqual(documents._ocr(Image.new("L", (180, 70))), "Milch 1.70")
            self.assertEqual(ocr.call_args.kwargs, {"layout": "1"})

    @unittest.skipUnless(shutil.which("tesseract"), "Tesseract fehlt")
    def test_real_ocr(self):
        formats = ["JPEG"]
        if shutil.which("pdftoppm") and shutil.which("pdftotext"):
            formats.append("PDF")
        for fmt in formats:
            with self.subTest(fmt=fmt):
                r = documents.extract(photo(fmt), "upload", "receipt")
                self.assertIn("OCR", r["method"])
                self.assertEqual(r["shop"], "migros")
                self.assertEqual(len(r["items"]), 1)
                self.assertEqual(r["items"][0]["price"], 3.50)

    @unittest.skipUnless(shutil.which("pdftotext"), "Poppler fehlt")
    def test_pdf_text(self):
        # Small fixture with selectable text, independent of PDF generator packages.
        pdf = b"%PDF-1.3\n"
        stream = b"BT /F1 14 Tf 12 60 Td (Coop) Tj 0 -18 Td (Butter 250 g 3.50) Tj ET"
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 90] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        ]
        xref = b"xref\n0 6\n0000000000 65535 f \n"
        for i, obj in enumerate(objects, 1):
            xref += b"%010d 00000 n \n" % len(pdf)
            pdf += b"%d 0 obj\n%s\nendobj\n" % (i, obj)
        pdf += xref + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(pdf)
        with patch("documents._ocr") as ocr:
            r = documents.extract(pdf, "tekst.pdf", "receipt")
            ocr.assert_not_called()
        self.assertEqual(r["shop"], "coop")
        self.assertEqual(r["items"][0]["name"], "Butter")
        self.assertEqual(r["items"][0]["price"], 3.50)

    def mock_ollama(self, responder):
        os.environ["OLLAMA_MODEL"] = "local"
        client_class = httpx.Client

        def client(**kwargs):
            self.assertEqual(kwargs["base_url"], "http://127.0.0.1:11434")
            self.assertFalse(kwargs["trust_env"])
            return client_class(**kwargs, transport=httpx.MockTransport(responder))

        mock = patch("documents.httpx.Client", side_effect=client)
        mock.start()
        self.addCleanup(mock.stop)

    def test_local_vision(self):
        expected = documents.extract(b"Denner\nBrot 1.95", "a.txt", "receipt")

        def respond(request):
            if request.url.path == "/api/show":
                return httpx.Response(200, json={"capabilities": ["completion", "vision"]})
            self.assertEqual(request.url.path, "/api/chat")
            body = json.loads(request.content)
            self.assertEqual(body["format"]["type"], "object")
            self.assertTrue(body["messages"][-1]["images"])
            self.assertNotIn("tools", body)
            return httpx.Response(200, json={"message": {"content": json.dumps(expected)}})

        self.mock_ollama(respond)
        with patch("documents._ocr", return_value="Brot"):
            r = documents.extract(photo("PNG"), "x.png", "receipt")
        self.assertIn("Ollama", r["method"])
        self.assertEqual(r["items"], expected["items"])

    def test_cloud_rejected_before_upload(self):
        def refuse(request):
            self.assertEqual(request.url.path, "/api/show")
            self.assertEqual(json.loads(request.content), {"model": "local"})
            return httpx.Response(200, json={"remote_model": "cloud"})

        self.mock_ollama(refuse)
        r = documents.extract(b"Coop\nButter 250 g 3.50", "x.txt", "receipt")
        self.assertNotIn("Ollama", r["method"])
        self.assertTrue(r["warnings"])
        self.assertEqual(r["items"][0]["name"], "Butter")

    def test_invalid_model_result_falls_back(self):
        def fail(request):
            if request.url.path == "/api/show":
                return httpx.Response(200, json={})
            self.assertNotIn("images", json.loads(request.content)["messages"][-1])
            return httpx.Response(200, json={"message": {"content": '{"items": [{"price": -5}]}'}})

        self.mock_ollama(fail)
        os.environ["OLLAMA_VISION"] = "0"
        r = documents.extract(b"Coop\nButter 250 g 3.50", "x.txt", "receipt")
        self.assertTrue(r["warnings"])
        self.assertEqual(r["items"][0]["price"], 3.50)
