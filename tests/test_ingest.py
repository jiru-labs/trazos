#!/usr/bin/env python3
"""Tests for tools/ingest.py ordering and sidecar stability."""
import datetime as dt
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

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


if __name__ == "__main__":
    unittest.main()
