#!/usr/bin/env python3
"""Tests for build.py: frame validation, what the public build may contain, and its pages."""
import json
import re
import struct
import shutil
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build.py"
EXAMPLE = ROOT / "example"
sys.path.insert(0, str(ROOT))


class FrameValidationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.site = Path(self.tmp.name) / "site"
        shutil.copytree(EXAMPLE, self.site)
        (self.site / "edits").mkdir(exist_ok=True)

    def tearDown(self):
        self.tmp.cleanup()

    def build_site(self):
        return subprocess.run(
            [sys.executable, str(BUILD), str(self.site)],
            capture_output=True, text=True,
        )

    def test_legacy_frame_still_builds(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 90, "zoom": 2, "x": 0.5, "y": 0.5}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_free_crop_frame_with_w_h_builds(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 270, "zoom": 1.25, "x": 0.5, "y": 0.45, "w": 0.8, "h": 0.6}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_invalid_w_h_rejected(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"frame": {"rotate": 0, "zoom": 1, "x": 0.5, "y": 0.5, "w": 1.5, "h": 0.5}}),
            encoding="utf-8",
        )
        r = self.build_site()
        self.assertNotEqual(r.returncode, 0)


def box(kind, payload):
    return struct.pack(">I", 8 + len(payload)) + kind + payload


def mp4(mvhd_time=0, mdhd_time=0, udta=None, top=b""):
    """A minimal MP4 (atoms only, no playable media): what build.py's video check reads."""
    mvhd = box(b"mvhd", b"\0\0\0\0" + struct.pack(">II", mvhd_time, mvhd_time) + bytes(92))
    mdhd = box(b"mdhd", b"\0\0\0\0" + struct.pack(">II", mdhd_time, mdhd_time) + bytes(12))
    trak = box(b"trak", box(b"tkhd", bytes(84)) + box(b"mdia", mdhd + box(b"hdlr", bytes(25))))
    if udta is None:  # what ffmpeg writes with -map_metadata -1: a handler and an empty item list
        udta = box(b"meta", box(b"hdlr", bytes(25)) + box(b"ilst", b""))
    return box(b"ftyp", b"isom\0\0\x02\0isomiso2") + box(b"moov", mvhd + trak + box(b"udta", udta)) + top + box(b"mdat", bytes(64))


def jpeg_with(data, marker, payload, where="start"):
    """A clean JPEG with one more segment: right after SOI, or just before EOI (after the scan)."""
    seg = bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload
    if where == "start":
        return data[:2] + seg + data[2:]
    return data[:-2] + seg + data[-2:]


class Site(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.site = Path(self.tmp.name) / "site"
        shutil.copytree(EXAMPLE, self.site)
        (self.site / "edits").mkdir(exist_ok=True)
        self.pub = self.site / "public"

    def tearDown(self):
        self.tmp.cleanup()

    def build_site(self):
        return subprocess.run([sys.executable, "-B", str(BUILD), str(self.site)], capture_output=True, text=True)

    def toml(self, extra):
        p = self.site / "trazos.toml"
        p.write_text(p.read_text(encoding="utf-8") + extra, encoding="utf-8")

    def assert_fails(self, r, name):
        self.assertNotEqual(r.returncode, 0, f"build should fail on {name}")
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn(name, r.stderr)


class AdminDataTests(Site):
    """public/admin/data.json is public: only what the site already shows."""

    def test_edited_text_and_month_and_committer_are_not_published(self):
        self.toml('admin = "test/content"\nadmin_committer = "Test Person <t@example.invalid>"\n')
        md = self.site / "pieces" / "2021-001.md"
        md.write_text(md.read_text(encoding="utf-8").replace("year: 2021\n", "year: 2021\nmonth: 7\n"), encoding="utf-8")
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"title": "Luna", "story": "Otra historia."}), encoding="utf-8")
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        for old in (b"Moon over the sea", b"The moon goes to sleep", b"t@example.invalid", b"Test Person"):
            hits = [str(f.relative_to(self.pub)) for f in self.pub.rglob("*") if f.is_file() and old in f.read_bytes()]
            self.assertEqual(hits, [], f"{old!r} published in {hits}")
        data = json.loads((self.pub / "admin" / "data.json").read_text(encoding="utf-8"))
        keys = set()
        walk = lambda x: [keys.update(x), [walk(v) for v in x.values()]] if isinstance(x, dict) else (
            [walk(v) for v in x] if isinstance(x, list) else None)
        walk(data)
        for k in ("month", "base", "committer", "story"):
            self.assertNotIn(k, keys)
        self.assertEqual([p["id"] for p in data["pieces"]], ["2024-001", "2021-001", "2019-001"], "timeline order")


class JpegMetadataTests(Site):
    """Only an APP0 JFIF header and an APP2 ICC profile may travel with a published JPEG."""
    BAD = {
        "APP1 Exif": (0xE1, b"Exif\0\0MM\0*"),
        "APP1 XMP": (0xE1, b"http://ns.adobe.com/xap/1.0/\0<x:xmpmeta/>"),
        "APP1 XMP extension": (0xE1, b"http://ns.adobe.com/xmp/extension/\0Colegio"),
        "APP13 IPTC": (0xED, b"Photoshop 3.0\x008BIM\x04\x04\0\0\0\0\0\x0b\x1c\x02\x5a\0\x06Madrid"),
        "COM": (0xFE, b"Colegio San X"),
        "APP12": (0xEC, b"Ducky\0\x01"),
        "APP14": (0xEE, b"Adobe\0d\0\0\0\0\x01"),
        "APP15": (0xEF, b"anything"),
        "APP3": (0xE3, b"Meta\0"),
        "APP2 not ICC": (0xE2, b"MPF\0II*\0"),
        "APP0 not JFIF": (0xE0, b"JFXX\0\x10"),
        "APP0 JFIF with a thumbnail": (0xE0, b"JFIF\0\x01\x01\0\0\x01\0\x01\x02\x02" + bytes(12)),
    }

    def put(self, rel, data):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def test_each_segment_type_fails_the_build(self):
        clean = (EXAMPLE / "pieces" / "2021-001.jpg").read_bytes()
        for name, (marker, payload) in self.BAD.items():
            with self.subTest(name):
                self.put("pieces/2021-001.jpg", jpeg_with(clean, marker, payload))
                self.assert_fails(self.build_site(), "2021-001.jpg")

    def test_segment_after_the_scan_and_trailing_data_fail(self):
        clean = (EXAMPLE / "pieces" / "2021-001-thumb.jpg").read_bytes()
        self.put("pieces/2021-001-thumb.jpg", jpeg_with(clean, 0xFE, b"Colegio San X", where="end"))
        self.assert_fails(self.build_site(), "2021-001-thumb.jpg")
        self.put("pieces/2021-001-thumb.jpg", clean + b"Colegio San X")
        self.assert_fails(self.build_site(), "2021-001-thumb.jpg")

    def test_site_jpegs_are_checked(self):
        clean = (EXAMPLE / "pieces" / "2021-001.jpg").read_bytes()
        for rel in ("site/share.jpg", "site/img/x.JPEG"):
            with self.subTest(rel):
                self.put(rel, jpeg_with(clean, 0xFE, b"Colegio San X"))
                self.assert_fails(self.build_site(), Path(rel).name)
                (self.site / rel).unlink()

    def test_jfif_and_icc_pass(self):
        clean = (EXAMPLE / "pieces" / "2021-001.jpg").read_bytes()
        data = jpeg_with(jpeg_with(clean, 0xE2, b"ICC_PROFILE\0\x01\x01" + bytes(128)), 0xE0, b"JFIF\0\x01\x01\0\0\x01\0\x01\0\0")
        self.put("pieces/2021-001.jpg", data)
        self.put("site/share.jpg", data)
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)


def png_chunk(kind, payload):
    return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))


def png_with(data, kind, payload, where="start"):
    """A clean PNG with one more chunk: right after IHDR, or after IEND (where="end")."""
    if where == "end":
        return data + png_chunk(kind, payload)
    ihdr_end = 8 + 12 + struct.unpack(">I", data[8:12])[0]
    return data[:ihdr_end] + png_chunk(kind, payload) + data[ihdr_end:]


class PngMetadataTests(Site):
    """A PNG in site/ (an icon, a share card) may carry the picture and colour information only."""
    BAD = {
        "tEXt": b"Author\0Colegio San X",
        "zTXt": b"Comment\0\0" + zlib.compress(b"Colegio San X"),
        "iTXt": b"Description\0\0\0es\0\0Colegio San X",
        "eXIf": b"MM\0*\0\0\0\x08\0\0",
        "tIME": struct.pack(">HBBBBB", 2023, 5, 1, 10, 0, 0),
        "prVt": b"Colegio San X",  # any chunk not on the list: a private one can say anything
    }

    def clean(self):
        return __import__("build").icon_png(8)

    def put(self, rel, data):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def test_each_text_chunk_fails_the_build(self):
        for kind, payload in self.BAD.items():
            with self.subTest(kind):
                self.put("site/apple-touch-icon.png", png_with(self.clean(), kind.encode("latin-1"), payload))
                self.assert_fails(self.build_site(), "apple-touch-icon.png")

    def test_nested_upper_case_and_trailing_data_fail(self):
        self.put("site/img/card.PNG", png_with(self.clean(), b"tEXt", b"Title\0Colegio"))
        self.assert_fails(self.build_site(), "card.PNG")
        self.put("site/img/card.PNG", self.clean() + b"Colegio San X")
        self.assert_fails(self.build_site(), "card.PNG")
        self.put("site/img/card.PNG", png_with(self.clean(), b"tEXt", b"Title\0Colegio", where="end"))
        self.assert_fails(self.build_site(), "card.PNG")

    def test_not_a_png_is_named(self):
        self.put("site/apple-touch-icon.png", (EXAMPLE / "pieces" / "2021-001.jpg").read_bytes())
        self.assert_fails(self.build_site(), "apple-touch-icon.png")

    def test_colour_chunks_pass(self):
        data = self.clean()
        for kind, payload in ((b"gAMA", struct.pack(">I", 45455)), (b"sRGB", b"\0"),
                              (b"pHYs", struct.pack(">IIB", 2835, 2835, 1)),
                              (b"iCCP", b"icc\0\0" + zlib.compress(bytes(128)))):
            data = png_with(data, kind, payload)
        self.put("site/apple-touch-icon.png", data)
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual((self.pub / "apple-touch-icon.png").read_bytes(), data)


def ico(*images, tail=b""):
    """An .ico holding each image (PNG or BMP bytes) one after the other, as build.icons() writes it."""
    head = struct.pack("<HHH", 0, 1, len(images))
    off, entries = 6 + 16 * len(images), b""
    for img in images:
        entries += struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(img), off)
        off += len(img)
    return head + entries + b"".join(images) + tail


def dib(w=2, h=2):
    """A 32-bit BMP as an .ico holds it: a 40-byte header, the pixels, then the 1-bit mask."""
    return (struct.pack("<IiiHHIIiiII", 40, w, 2 * h, 1, 32, 0, 0, 0, 0, 0, 0)
            + bytes(4 * w * h) + bytes((w + 31) // 32 * 4 * h))


def gif(*extensions, tail=b""):
    """A 1x1 GIF89a: the extensions given, then a graphic control block and the image."""
    return (b"GIF89a" + struct.pack("<HHBBB", 1, 1, 0x80, 0, 0) + b"\0\0\0\xff\xff\xff"
            + b"".join(extensions) + b"\x21\xf9\x04\0\0\0\0\0"
            + b"\x2c" + struct.pack("<HHHHB", 0, 0, 1, 1, 0) + b"\x02\x02\x44\x01\0" + b"\x3b" + tail)


GIF_LOOP = b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\0"


def riff(kind, payload):
    return kind + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) & 1)


def webp(*chunks, tail=b""):
    body = b"WEBP" + b"".join(chunks)
    return b"RIFF" + struct.pack("<I", len(body)) + body + tail


SVG = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
       'viewBox="0 0 8 8">{}<rect id="a" width="8" height="8"/></svg>')


class SiteFilesTests(Site):
    """Files in site/ other than JPEG and PNG: what can carry text or identify someone is refused."""

    def put(self, rel, data):
        p = self.site / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def png(self, *extra):
        data = __import__("build").icon_png(8)
        for kind, payload in extra:
            data = png_with(data, kind, payload)
        return data

    def refused(self, rel, cases):
        for name, data in cases.items():
            with self.subTest(name):
                self.put(rel, data)
                self.assert_fails(self.build_site(), Path(rel).name)
                (self.site / rel).unlink()

    def test_ico(self):
        text = self.png((b"tEXt", b"Author\0Colegio San X"))
        self.refused("site/favicon.ico", {
            "PNG image with text": ico(self.png(), text),
            "BMP image with bytes after it": ico(dib() + b"Colegio San X"),
            "bytes after the last image": ico(self.png(), tail=b"Colegio San X"),
            "not an icon": self.png(),
        })

    def test_gif(self):
        self.refused("site/img/a.gif", {
            "comment": gif(b"\x21\xfe\x0dColegio San X\0"),
            "plain text": gif(b"\x21\x01\x0c" + bytes(12) + b"\x05Hola!\0"),
            "XMP": gif(b"\x21\xff\x0bXMP DataXMP\x0c<x:xmpmeta/>\0"),
            "ICC application extension": gif(b"\x21\xff\x0bICCRGBG1012\x04abcd\0"),
            "loop block carrying more": gif(b"\x21\xff\x0bNETSCAPE2.0\x03\x01\0\0\x0dColegio San X\0"),
            "data after the trailer": gif(tail=b"Colegio San X"),
        })
        # The extension is matched in any case.
        self.put("site/img/B.GIF", gif(b"\x21\xfe\x05Hola!\0"))
        self.assert_fails(self.build_site(), "B.GIF")

    def test_webp(self):
        image = riff(b"VP8L", b"\x2f\0\0\0\0")
        self.refused("site/img/a.webp", {
            "EXIF": webp(riff(b"VP8X", bytes(10)), image, riff(b"EXIF", b"MM\0*\0\0\0\x08")),
            "XMP": webp(riff(b"VP8X", bytes(10)), image, riff(b"XMP ", b"<x:xmpmeta>Colegio</x:xmpmeta>")),
            "unknown chunk": webp(image, riff(b"abcd", b"Colegio San X")),
            "unknown chunk in a frame": webp(riff(b"VP8X", bytes(10)), riff(b"ANIM", bytes(6)),
                                             riff(b"ANMF", bytes(16) + image + riff(b"XMP ", b"Colegio"))),
            "data after the image": webp(image, tail=b"Colegio San X"),
        })

    def test_svg(self):
        b64 = lambda data: __import__("base64").b64encode(data).decode()
        sodi = 'xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"'
        ink = 'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"'
        self.refused("site/favicon.svg", {
            "metadata": SVG.format('<metadata><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"/></metadata>'),
            "comment": SVG.format("<!-- Colegio San X -->"),
            "comment before the root": "<!-- Colegio San X -->\n" + SVG.format(""),
            "processing instruction": '<?xml-stylesheet href="https://example.org/a.css"?>\n' + SVG.format(""),
            "script": SVG.format("<script>alert(1)</script>"),
            "event handler": SVG.format('<rect width="1" height="1" onload="alert(1)"/>'),
            "external href": SVG.format('<image width="8" height="8" href="https://example.org/x.png"/>'),
            "external xlink:href": SVG.format('<use xlink:href="other.svg#a"/>'),
            "javascript href": SVG.format('<a href="javascript:alert(1)"><use href="#a"/></a>'),
            "foreignObject": SVG.format('<foreignObject><p xmlns="http://www.w3.org/1999/xhtml">Hola</p></foreignObject>'),
            "sodipodi element": SVG.format(f'<sodipodi:namedview {sodi} id="v"/>'),
            "inkscape attribute": SVG.format(f'<g {ink} inkscape:label="Colegio San X"/>'),
            "sodipodi attribute": SVG.replace("<svg ", f'<svg {sodi} sodipodi:docname="colegio.svg" ').format(""),
            "title with text": SVG.format("<title>Colegio San X</title>"),
            "desc with text": SVG.format("<desc>Colegio San X</desc>"),
            "DOCTYPE and ENTITY": '<!DOCTYPE svg [<!ENTITY a "Colegio">]>\n' + SVG.format("<desc>&a;</desc>"),
            "external CSS url": SVG.format('<rect width="1" height="1" style="fill:url(https://example.org/p.svg#g)"/>'),
            "CSS import": SVG.format("<style>@import url(https://example.org/a.css);</style>"),
            "embedded PNG with text": SVG.format(
                f'<image width="8" height="8" href="data:image/png;base64,{b64(self.png((b"tEXt", b"Author\0Colegio")))}"/>'),
            "embedded SVG with a comment": SVG.format(
                f'<image width="8" height="8" href="data:image/svg+xml;base64,{b64(SVG.format("<!-- Colegio -->").encode())}"/>'),
            "not XML": "<svg",
        })

    def test_unknown_and_binary_files_are_refused(self):
        jpeg = (EXAMPLE / "pieces" / "2021-001.jpg").read_bytes()
        for rel, data in (("site/font.woff2", b"wOF2\0\x01\0\0"), ("site/doc.pdf", b"%PDF-1.7\n"),
                          ("site/img/x.HEIC", b"\0\0\0\x18ftypheic"), ("site/blob", b"\0\x01Colegio\xff"),
                          ("site/notes.txt", jpeg)):
            with self.subTest(rel):
                self.put(rel, data)
                self.assert_fails(self.build_site(), Path(rel).name)
                (self.site / rel).unlink()

    def test_clean_files_pass(self):
        build = __import__("build")
        b64 = lambda data: __import__("base64").b64encode(data).decode()
        image = riff(b"VP8L", b"\x2f\0\0\0\0")
        files = {
            "site/favicon.svg": build.ICON_SVG,
            "site/img/plain.svg": SVG.format(
                '<title></title><desc/><use href="#a"/><rect width="1" height="1" fill="url(#a)"/>'
                f'<image width="8" height="8" xlink:href="data:image/png;base64,{b64(self.png((b"gAMA", struct.pack(">I", 45455))))}"/>'),
            "site/favicon.ico": ico(self.png(), dib()),
            "site/img/a.gif": gif(GIF_LOOP),
            "site/img/still.gif": gif(),
            "site/img/b.webp": webp(riff(b"VP8X", bytes(10)), riff(b"ICCP", bytes(128)), riff(b"ALPH", b"\0\x01"), image),
            "site/img/c.webp": webp(riff(b"VP8X", bytes(10)), riff(b"ANIM", bytes(6)), riff(b"ANMF", bytes(16) + image)),
            "site/CNAME": "art.example.org\n",
            "site/.well-known/security.txt": "Contact: mailto:x@example.org\n",
            "site/manifest.webmanifest": '{"name": "Ada"}',
            "site/hello.html": "<!doctype html><p>Hola</p>",
        }
        for rel, data in files.items():
            self.put(rel, data)
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        for rel, data in files.items():
            want = data if isinstance(data, bytes) else data.encode("utf-8")
            self.assertEqual((self.pub / Path(rel).relative_to("site")).read_bytes(), want, rel)


class VideoMetadataTests(Site):
    def video(self, data):
        md = self.site / "pieces" / "2021-001.md"
        md.write_text(md.read_text(encoding="utf-8").replace("favourite: no\n", "favourite: no\nvideo: yes\n"), encoding="utf-8")
        (self.site / "pieces" / "2021-001.mp4").write_bytes(data)
        return self.build_site()

    def test_clean_video_builds(self):
        r = self.video(mp4())
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_dates_and_tags_fail(self):
        item = lambda kind, text: box(kind, box(b"data", b"\0\0\0\x01\0\0\0\0" + text))
        cases = {
            "mvhd creation_time": mp4(mvhd_time=3765780000),
            "mdhd creation_time": mp4(mdhd_time=3765780000),
            "\xa9day": mp4(udta=box(b"meta", box(b"hdlr", bytes(25)) + box(b"ilst", item(b"\xa9day", b"2023-05-01")))),
            "\xa9nam": mp4(udta=box(b"meta", box(b"hdlr", bytes(25)) + box(b"ilst", item(b"\xa9nam", b"Colegio")))),
            "\xa9cmt": mp4(udta=box(b"meta", box(b"hdlr", bytes(25)) + box(b"ilst", item(b"\xa9cmt", b"hola")))),
            "quicktime creationdate": mp4(udta=box(b"meta", box(b"hdlr", bytes(25)) + box(
                b"keys", b"\0\0\0\0\0\0\0\x01" + box(b"mdta", b"com.apple.quicktime.creationdate")))),
            "udta text atom": mp4(udta=box(b"\xa9nam", b"\0\x07\0\0Colegio")),
            "XMP uuid": mp4(top=box(b"uuid", bytes.fromhex("be7acfcb97a942e89c71999491e3afac") + b"<x:xmpmeta/>")),
        }
        for name, data in cases.items():
            with self.subTest(name):
                self.assert_fails(self.video(data), "2021-001.mp4")

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_camera_video_fails(self):
        out = Path(self.tmp.name) / "raw.mp4"
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=5",
                        "-t", "1", "-metadata", "creation_time=2023-05-01T10:00:00Z", "-metadata", "title=Colegio San X",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
        self.assert_fails(self.video(out.read_bytes()), "2021-001.mp4")


class BadInputTests(Site):
    """A broken file is named, not answered with a traceback."""

    def test_edits_not_json(self):
        (self.site / "edits" / "2021-001.json").write_text('{"title": "Luna",}', encoding="utf-8")
        self.assert_fails(self.build_site(), "2021-001.json")

    def test_edits_not_an_object(self):
        (self.site / "edits" / "2021-001.json").write_text('["Luna"]', encoding="utf-8")
        self.assert_fails(self.build_site(), "2021-001.json")

    def test_year_not_a_number(self):
        md = self.site / "pieces" / "2021-001.md"
        md.write_text(md.read_text(encoding="utf-8").replace("year: 2021", "year: dos mil"), encoding="utf-8")
        self.assert_fails(self.build_site(), "2021-001.md")

    def test_year_from_edits_names_the_edit(self):
        (self.site / "edits" / "2021-001.json").write_text('{"year": "20x1"}', encoding="utf-8")
        self.assert_fails(self.build_site(), "2021-001.json")

    def test_edit_fields_of_the_wrong_type(self):
        for edit in ({"story": ["Una", "historia"]}, {"story": 7}, {"title": ["Luna"]}, {"title": None},
                     {"tags": {"gato": 1}}, {"tags": ["gato"]}, {"technique": True}, {"artists": 3},
                     {"year": 20.21}, {"year": True}, {"favourite": ["yes"]}):
            with self.subTest(edit):
                (self.site / "edits" / "2021-001.json").write_text(json.dumps(edit), encoding="utf-8")
                r = self.build_site()
                self.assert_fails(r, "2021-001.json")
                self.assertIn(next(iter(edit)), r.stderr, "the message names the field")

    def test_edit_numbers_and_booleans_that_always_worked(self):
        (self.site / "edits" / "2021-001.json").write_text(
            json.dumps({"year": 2020, "month": 7, "age": 5, "favourite": True, "hidden": False, "title": "Luna"}),
            encoding="utf-8")
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        page = (self.pub / "piece" / "2021-001.html").read_text(encoding="utf-8")
        self.assertIn("Luna ★", page)
        self.assertIn("2020", page)


class TagSlugTests(Site):
    def tag(self, pid, tags):
        md = self.site / "pieces" / f"{pid}.md"
        md.write_text(re.sub(r"(?m)^tags:.*$", f"tags: {tags}", md.read_text(encoding="utf-8")), encoding="utf-8")

    def test_colliding_and_empty_slugs(self):
        self.tag("2019-001", "gato azul, sun")
        self.tag("2021-001", "gato-azul, moon, night")
        self.tag("2024-001", "!!, shapes")
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        tag = self.pub / "tag"
        self.assertFalse((tag / ".html").exists(), "an empty slug wrote tag/.html")
        pages = {f.name: f.read_text(encoding="utf-8") for f in tag.glob("*.html")}
        # Unchanged addresses for tags that collide with nothing.
        for name in ("sun.html", "moon.html", "night.html", "shapes.html"):
            self.assertIn(name, pages)
        # The tag written exactly as its slug keeps the address; the other gets a suffix.
        self.assertIn("2021-001", pages["gato-azul.html"])
        self.assertNotIn("2019-001", pages["gato-azul.html"])
        self.assertIn("2019-001", pages["gato-azul-2.html"])
        self.assertIn("<h1>!!</h1>", pages["tag.html"])
        piece = (self.pub / "piece" / "2019-001.html").read_text(encoding="utf-8")
        self.assertIn('href="../tag/gato-azul-2.html"', piece)
        self.assertEqual(len(pages), 7)


class RobotsTests(Site):
    def test_unprotected_site_still_refuses_ai_training(self):
        self.toml("")
        p = self.site / "trazos.toml"
        p.write_text(p.read_text(encoding="utf-8").replace("protect = true", "protect = false"), encoding="utf-8")
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        robots = (self.pub / "robots.txt").read_text()
        for bot in ("GPTBot", "ClaudeBot", "CCBot", "Google-Extended", "Applebot-Extended"):
            self.assertIn(f"User-agent: {bot}\nDisallow: /\n", robots)
        for bot in ("Googlebot", "bingbot"):
            self.assertNotIn(f"User-agent: {bot}\n", robots, "search engines may index an unprotected site")
        self.assertTrue(robots.endswith("User-agent: *\nAllow: /\n"))
        self.assertFalse((self.pub / "ai.txt").exists())

    def test_protected_robots_unchanged(self):
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        robots = (self.pub / "robots.txt").read_text()
        self.assertIn("User-agent: Googlebot\nDisallow: /\n", robots)
        self.assertTrue(robots.endswith("User-agent: *\nDisallow: /\n"))
        self.assertEqual(robots.count("Disallow: /\n"), 34)


class AccessibilityTests(Site):
    def test_pages(self):
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        home = (self.pub / "index.html").read_text(encoding="utf-8")
        self.assertRegex(home, r"<h1[ >]")
        self.assertNotRegex(home, r'<img [^>]*alt="[^"]', "a grid image repeats its caption")
        piece = (self.pub / "piece" / "2021-001.html").read_text(encoding="utf-8")
        size = __import__("build").jpeg_size(EXAMPLE / "pieces" / "2021-001.jpg")
        self.assertIn(f'width="{size[0]}" height="{size[1]}"', piece)
        self.assertNotIn('lang="en"', piece.split("<body>")[1], "same language as the page: no lang needed")
        # The Spanish pages show titles and stories as written, in English.
        es = (self.pub / "es" / "piece" / "2021-001.html").read_text(encoding="utf-8")
        self.assertRegex(es, r'<h1 lang="en">Moon over the sea')
        self.assertIn('<p lang="en">The moon goes to sleep in the water.</p>', es)
        self.assertRegex((self.pub / "es" / "index.html").read_text(encoding="utf-8"), r'<span lang="en">Moon over the sea</span>')
        untitled = (self.pub / "es" / "piece" / "2024-001.html").read_text(encoding="utf-8")
        self.assertIn("<h1>Sin título</h1>", untitled)

    def test_video_respects_reduced_motion(self):
        md = self.site / "pieces" / "2021-001.md"
        md.write_text(md.read_text(encoding="utf-8").replace("favourite: no\n", "favourite: no\nvideo: yes\n"), encoding="utf-8")
        (self.site / "pieces" / "2021-001.mp4").write_bytes(mp4())
        r = self.build_site()
        self.assertEqual(r.returncode, 0, r.stderr)
        piece = (self.pub / "piece" / "2021-001.html").read_text(encoding="utf-8")
        videos = re.findall(r"<video [^>]*>", piece)
        self.assertEqual(len(videos), 2)
        still = [v for v in videos if "autoplay" not in v]
        self.assertEqual(len(still), 1, "a copy that does not move on its own")
        self.assertNotIn("loop", still[0])
        css = (self.pub / "style.css").read_text(encoding="utf-8")
        self.assertRegex(css, r"prefers-reduced-motion: reduce\)\s*\{[^}]*video")


class ExamplePinTests(unittest.TestCase):
    def test_example_workflow_pins_the_readme_release(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        pins = set(re.findall(r"site\.yml@(v\d+\.\d+\.\d+)", readme)) | set(re.findall(r"trazos_ref: (v\d+\.\d+\.\d+)", readme))
        self.assertEqual(len(pins), 1, pins)
        example = (EXAMPLE / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"ref: (v\S+)", example), list(pins))


if __name__ == "__main__":
    unittest.main()
