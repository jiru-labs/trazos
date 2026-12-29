#!/usr/bin/env python3
"""Tests for tools/ingest.py: ordering, sidecar stability, clean output and bad files."""
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image, PngImagePlugin

ROOT = Path(__file__).resolve().parent.parent
INGEST = ROOT / "tools" / "ingest.py"
BUILD = ROOT / "build.py"


def make_photo(path: Path, color: tuple[int, int, int], mtime: dt.datetime) -> None:
    im = Image.new("RGB", (120, 90), color)
    im.save(path, "JPEG", quality=85)
    ts = mtime.timestamp()
    os.utime(path, (ts, ts))


def run_ingest(src: Path, content: Path, state: Path) -> dict:
    r = subprocess.run(
        [sys.executable, str(INGEST), str(src), str(content), "--state", str(state), "--no-crop"],
        capture_output=True, text=True, check=True,
    )
    return json.loads(r.stdout.strip().splitlines()[-1])


def read_meta(md_path: Path) -> dict[str, str]:
    meta = {}
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if line == "---":
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip()
    return meta


class IngestOrderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.src = self.base / "src"
        self.content = self.base / "content"
        self.state = self.base / "state.json"
        self.src.mkdir()
        self.content.mkdir()
        (self.content / "trazos.toml").write_text(
            'artist = "Ada"\nlang = "es"\n', encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def test_year_only_new_file_orders_newest_without_shifting_existing(self):
        # Existing 2026 pieces: one dated August, a 6-photo session in November (no month), one dated November.
        make_photo(self.src / "2026-08-10 - luna.jpg", (200, 10, 10), dt.datetime(2026, 8, 10, 12, 0))
        for i in range(6):
            make_photo(
                self.src / f"2026-11-22 sesion_{i}.jpg",
                (10 + i * 20, 100, 200),
                dt.datetime(2026, 11, 22, 10, i),
            )
        make_photo(self.src / "2026-11-28 - vestido.jpg", (10, 200, 10), dt.datetime(2026, 11, 28, 15, 0))

        first = run_ingest(self.src, self.content, self.state)
        self.assertEqual(len(first["added"]), 8)
        orders_before = {
            p.stem: int(read_meta(p)["order"])
            for p in (self.content / "pieces").glob("*.md")
        }

        # Drop a new year-only file in December.
        make_photo(self.src / "2026 nueva.jpg", (240, 180, 220), dt.datetime(2026, 12, 7, 9, 15))
        second = run_ingest(self.src, self.content, self.state)

        self.assertEqual(len(second["added"]), 1)
        self.assertEqual(second["updated"], [], "existing sidecars must not shift order")
        new_id = second["added"][0]
        new_meta = read_meta(self.content / "pieces" / f"{new_id}.md")
        self.assertEqual(new_meta["year"], "2026")
        self.assertNotIn("month", new_meta)
        self.assertEqual(int(new_meta["order"]), 9)

        # Verify built timeline places the new undated piece first among undated 2026 pieces (not last).
        subprocess.run([sys.executable, str(BUILD), str(self.content)], check=True)
        html = (self.content / "public" / "index.html").read_text(encoding="utf-8")
        cards = re.findall(r'href="piece/([0-9a-f]{10})\.html"', html)
        self.assertEqual(len(cards), 9)
        # Position 0 = Nov dated, 1 = Aug dated, 2 = new undated (ahead of the 6 November session pieces).
        self.assertEqual(cards[2], new_id)

        # Confirm old orders did not change.
        for pid, old_order in orders_before.items():
            self.assertEqual(int(read_meta(self.content / "pieces" / f"{pid}.md")["order"]), old_order)

    def test_txt_year_and_month_orders_by_month(self):
        make_photo(self.src / "2026-08-10 - luna.jpg", (200, 10, 10), dt.datetime(2026, 8, 10, 12, 0))
        make_photo(self.src / "2026-11-28 - vestido.jpg", (10, 200, 10), dt.datetime(2026, 11, 28, 15, 0))
        run_ingest(self.src, self.content, self.state)

        p = self.src / "dibujo.jpg"
        make_photo(p, (50, 50, 220), dt.datetime(2026, 12, 7, 10, 0))
        p.with_suffix(".txt").write_text("año: 2026\nmes: diciembre\n", encoding="utf-8")
        res = run_ingest(self.src, self.content, self.state)

        self.assertEqual(len(res["added"]), 1)
        self.assertEqual(res["updated"], [])
        meta = read_meta(self.content / "pieces" / f"{res['added'][0]}.md")
        self.assertEqual(meta["month"], "12")
        self.assertEqual(int(meta["order"]), 3)

    def test_past_year_only_file_added_later_keeps_existing_orders(self):
        make_photo(self.src / "2025-05-01 - vieja.jpg", (100, 100, 100), dt.datetime(2025, 5, 1, 12, 0))
        run_ingest(self.src, self.content, self.state)

        make_photo(self.src / "2025 otra.jpg", (150, 120, 80), dt.datetime(2026, 12, 7, 10, 0))
        res = run_ingest(self.src, self.content, self.state)

        self.assertEqual(len(res["added"]), 1)
        self.assertEqual(res["updated"], [])
        meta = read_meta(self.content / "pieces" / f"{res['added'][0]}.md")
        self.assertEqual(meta["year"], "2025")
        self.assertEqual(int(meta["order"]), 2)

    def test_two_year_only_files_order_by_mtime(self):
        make_photo(self.src / "2026 z_primera.jpg", (10, 20, 30), dt.datetime(2026, 12, 1, 10, 0))
        make_photo(self.src / "2026 a_segunda.jpg", (30, 20, 10), dt.datetime(2026, 12, 7, 10, 0))
        res = run_ingest(self.src, self.content, self.state)

        state = json.loads(self.state.read_text(encoding="utf-8"))
        by_name = {v["name"]: v["id"] for v in state.values()}
        order_first = int(read_meta(self.content / "pieces" / f"{by_name['2026 z_primera.jpg']}.md")["order"])
        order_second = int(read_meta(self.content / "pieces" / f"{by_name['2026 a_segunda.jpg']}.md")["order"])
        self.assertLess(order_first, order_second)

    def test_compact_camera_date_filename_extracts_full_date_and_month(self):
        # Exact filename pattern from Android/phone cameras (e.g. 20261206_17240576.jpeg).
        # Previously NAME_RE matched only "2026", discarding month 12 and skipping EXIF.
        make_photo(self.src / "20261206_17240576.jpeg", (210, 120, 180), dt.datetime(2026, 12, 6, 17, 24))
        res = run_ingest(self.src, self.content, self.state)

        self.assertEqual(len(res["added"]), 1)
        meta = read_meta(self.content / "pieces" / f"{res['added'][0]}.md")
        self.assertEqual(meta["year"], "2026")
        self.assertEqual(meta.get("month"), "12")
        self.assertEqual(meta.get("title"), '""')

    def test_invalid_8digit_prefix_does_not_match_bare_year(self):
        # An 8-digit prefix that is not a valid calendar date must not match "2026" as bare year;
        # it should fall back to EXIF or mtime (here mtime is 2025-07-04).
        make_photo(self.src / "20269999_notadate.jpg", (90, 90, 90), dt.datetime(2025, 7, 4, 12, 0))
        res = run_ingest(self.src, self.content, self.state)

        meta = read_meta(self.content / "pieces" / f"{res['added'][0]}.md")
        self.assertEqual(meta["year"], "2025")
        self.assertNotIn("month", meta)


class IngestCleanTests(unittest.TestCase):
    """Nothing but pixels leaves ingest, and one bad file does not stop the others."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.src, self.content, self.state = self.base / "src", self.base / "content", self.base / "state.json"
        self.src.mkdir()
        self.content.mkdir()
        (self.content / "trazos.toml").write_text('artist = "Ada"\nlang = "es"\n', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def ingest(self):
        return subprocess.run([sys.executable, "-B", str(INGEST), str(self.src), str(self.content),
                               "--state", str(self.state), "--no-crop"], capture_output=True, text=True)

    def build(self):
        return subprocess.run([sys.executable, "-B", str(BUILD), str(self.content)], capture_output=True, text=True)

    def outputs(self):
        return sorted((self.content / "pieces").glob("*.jpg"))

    def assert_clean(self):
        files = self.outputs()
        self.assertEqual(len(files), 2)
        for f in files:
            data = f.read_bytes()
            self.assertNotIn(b"\xff\xfe", data[:data.find(b"\xff\xda")], f"{f.name} has a COM segment")
            self.assertNotIn(b"Colegio", data)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_jpeg_comment_is_dropped(self):
        Image.new("RGB", (120, 90), (200, 30, 30)).save(self.src / "2025-03 - casa.jpg", "JPEG", comment=b"Colegio San X")
        self.assertEqual(self.ingest().returncode, 0)
        self.assert_clean()

    def test_png_text_is_dropped(self):
        info = PngImagePlugin.PngInfo()
        info.add_text("comment", "Colegio San X")
        info.add_text("Author", "Colegio San X")
        Image.new("RGB", (120, 90), (30, 30, 200)).save(self.src / "2025-03 - mar.png", "PNG", pnginfo=info)
        self.assertEqual(self.ingest().returncode, 0)
        self.assert_clean()

    def resave(self, name, color):
        make_photo(self.src / name, color, dt.datetime(2025, 6, 1, 12, 0))

    def test_a_piece_taken_off_stays_off_when_its_original_is_saved_again(self):
        make_photo(self.src / "2025-05 - casa.jpg", (200, 10, 10), dt.datetime(2025, 5, 1, 12, 0))
        pid = json.loads(self.ingest().stdout.strip().splitlines()[-1])["added"][0]
        before = (self.content / "pieces" / f"{pid}.jpg").read_bytes()
        (self.content / "edits").mkdir()
        (self.content / "edits" / f"{pid}.json").write_text('{"hidden": "yes"}', encoding="utf-8")
        self.resave("2025-05 - casa.jpg", (10, 10, 200))
        res = json.loads(self.ingest().stdout.strip().splitlines()[-1])
        self.assertEqual(res, {"added": [], "updated": [pid], "removed": []})
        self.assertEqual([p.stem for p in (self.content / "pieces").glob("*.md")], [pid])
        self.assertNotEqual((self.content / "pieces" / f"{pid}.jpg").read_bytes(), before, "the new image was not taken")
        again = json.loads(self.ingest().stdout.strip().splitlines()[-1])
        self.assertEqual(again, {"added": [], "updated": [], "removed": []})

    def test_a_framed_piece_keeps_its_frame_when_its_original_is_saved_again(self):
        make_photo(self.src / "2025-05 - casa.jpg", (200, 10, 10), dt.datetime(2025, 5, 1, 12, 0))
        pid = json.loads(self.ingest().stdout.strip().splitlines()[-1])["added"][0]
        pieces = self.content / "pieces"
        (pieces / f"{pid}-master.jpg").write_bytes((pieces / f"{pid}.jpg").read_bytes())
        framed = (pieces / f"{pid}.jpg").read_bytes()
        self.resave("2025-05 - casa.jpg", (10, 10, 200))
        r = self.ingest()
        self.assertEqual([p.stem for p in pieces.glob("*.md")], [pid])
        self.assertEqual((pieces / f"{pid}.jpg").read_bytes(), framed, "what the frame cut out was published")
        self.assertIn("framed", r.stderr)

    def test_the_first_original_back_under_another_name_is_a_second_piece(self):
        make_photo(self.src / "2025-05 - casa.jpg", (200, 10, 10), dt.datetime(2025, 5, 1, 12, 0))
        self.ingest()
        first = (self.src / "2025-05 - casa.jpg").read_bytes()
        self.resave("2025-05 - casa.jpg", (10, 10, 200))
        self.ingest()
        (self.src / "2025-04 - casa vieja.jpg").write_bytes(first)
        res = json.loads(self.ingest().stdout.strip().splitlines()[-1])
        self.assertEqual(len(res["added"]), 1)
        self.assertEqual(len(list((self.content / "pieces").glob("*.md"))), 2)

    def test_a_new_original_under_another_name_is_a_new_piece(self):
        make_photo(self.src / "2025-05 - casa.jpg", (200, 10, 10), dt.datetime(2025, 5, 1, 12, 0))
        pid = json.loads(self.ingest().stdout.strip().splitlines()[-1])["added"][0]
        (self.src / "2025-05 - casa.jpg").unlink()
        self.resave("2025-06 - mar.jpg", (10, 10, 200))
        res = json.loads(self.ingest().stdout.strip().splitlines()[-1])
        self.assertEqual(res["removed"], [pid])
        self.assertEqual(len(res["added"]), 1)

    def test_a_date_and_time_after_the_dash_is_not_a_title(self):
        for i, name in enumerate(["2025 Foto - 2026-12-06 17.24.jpg", "2025 Foto - WhatsApp 2026-12-07.jpg"]):
            make_photo(self.src / name, (200, 10 + i * 90, 10), dt.datetime(2025, 5, 1, 12, i))
        make_photo(self.src / "2025 Foto - Casa 7.jpg", (1, 2, 200), dt.datetime(2025, 5, 1, 13, 0))
        self.assertEqual(self.ingest().returncode, 0)
        titles = sorted(read_meta(p)["title"] for p in (self.content / "pieces").glob("*.md"))
        self.assertEqual(titles, ['""', '""', '"Casa 7"'])

    def test_bad_files_are_skipped(self):
        make_photo(self.src / "2025-05 - bueno.jpg", (10, 200, 10), dt.datetime(2025, 5, 1, 12, 0))
        make_photo(self.src / "2025-05 - roto.jpg", (200, 10, 10), dt.datetime(2025, 5, 2, 12, 0))
        roto = self.src / "2025-05 - roto.jpg"
        roto.write_bytes(roto.read_bytes()[:400])
        make_photo(self.src / "mil.jpg", (10, 10, 200), dt.datetime(2025, 5, 3, 12, 0))
        (self.src / "mil.txt").write_text("año: dos mil\n", encoding="utf-8")
        r = self.ingest()
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(len(res["added"]), 1)
        self.assertIn("roto.jpg", r.stderr)
        self.assertIn("mil.jpg", r.stderr)
        state = json.loads(self.state.read_text(encoding="utf-8"))
        self.assertEqual([v["name"] for v in state.values()], ["2025-05 - bueno.jpg"])

    def test_a_file_that_breaks_keeps_its_piece(self):
        make_photo(self.src / "2025-05 - bueno.jpg", (10, 200, 10), dt.datetime(2025, 5, 1, 12, 0))
        make_photo(self.src / "2025-05 - luego.jpg", (200, 10, 10), dt.datetime(2025, 5, 2, 12, 0))
        first = json.loads(self.ingest().stdout.strip().splitlines()[-1])
        self.assertEqual(len(first["added"]), 2)
        luego = self.src / "2025-05 - luego.jpg"
        luego.write_bytes(luego.read_bytes()[:400])
        r = self.ingest()
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertEqual(res["removed"], [])
        for pid in first["added"]:
            self.assertTrue((self.content / "pieces" / f"{pid}.md").exists())
            self.assertTrue((self.content / "pieces" / f"{pid}.jpg").exists())

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_camera_video_comes_out_clean(self):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x120:rate=5",
                        "-t", "2", "-metadata", "creation_time=2023-05-01T10:00:00Z", "-metadata", "title=Colegio San X",
                        "-metadata", "comment=Colegio", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        str(self.src / "2025-05 - baile.mp4")], check=True)
        r = self.ingest()
        self.assertEqual(r.returncode, 0, r.stderr)
        r = self.build()
        self.assertEqual(r.returncode, 0, r.stderr)
        (mp4,) = (self.content / "pieces").glob("*.mp4")
        self.assertNotIn(b"Colegio", mp4.read_bytes())


if __name__ == "__main__":
    unittest.main()
