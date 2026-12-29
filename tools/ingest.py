#!/usr/bin/env python3
"""Ingest a folder of originals (photos, scans or videos) into a trazos content folder.

    ingest.py SOURCE_DIR CONTENT_DIR --state STATE.json [--birthdate YYYY-MM-DD] [--no-crop] [--reprocess]
    ingest.py SOURCE_DIR --preview OUT_DIR [--no-crop]      (process only, write nothing else)

The source folder is the archive and is never modified. Each run makes the site match it:
  * a new image becomes a piece; a deleted one is removed; a renamed one is updated in place
    (pieces are keyed by the content hash of the original, so URLs survive a rename);
  * only files directly in SOURCE_DIR count: anything in a subfolder is ignored, so a
    subfolder such as "no publicar/" holds what must stay private.

File name convention (everything optional):
    "<date> <anything> - <title>.<ext>"   e.g. "2025-06 Dibujo - el gato.heic"
  <date> is YYYY-MM-DD, YYYY-MM or YYYY. Without it, the photo's own date (EXIF) is used.
  A sibling "<same name>.txt" holds the story; its first lines may set fields:
    técnica: ceras / etiquetas: gato, casa / favorito: sí / año: 2025 / mes: junio

Month: a piece only gets one when the date says so honestly. "YYYY-MM" in the name and a
`mes:` line always count. A full date (a camera's) counts unless SESSION_MIN or more pieces
share that same day: that is a photo session of older work, so the day says when it was
photographed, not when it was made. Those pieces, and any dated only by `año:` or by the
file's mtime, stay "without month", and their age is computed from the year alone.

Images are decoded (HEIC too), turned upright, cropped to the sheet of paper when one is
found (OpenCV; --no-crop keeps the whole photo), resized to 1600/600 px and written as JPEG
WITHOUT any metadata. Images are made once; --reprocess makes them all again (after changing
--no-crop, say), and the pieces it rewrote count as updated; an image framed in the admin
(it has <id>-master.jpg) is never remade: the edit wins.
Videos (.mp4 .mov .m4v .webm .mkv .avi .3gp) are transcoded with ffmpeg to an MP4 that plays
in every browser (H.264, long side at most 1280 px, fast start), WITHOUT sound (a voice in the
background is not the artwork's to publish) and with ALL metadata dropped, GPS included; a frame from the first second becomes the poster and grid thumbnail.
Their date comes from the name, the .txt, or the camera's creation_time. Without ffmpeg on the
PATH, videos are skipped with a warning (and the ones already on the site are kept).
The birthdate (for ages) is read from --birthdate or $TRAZOS_BIRTHDATE and never written
anywhere: only the resulting age is.

Needs: Pillow, pillow-heif, opencv-python-headless, numpy (see tools/requirements.txt);
ffmpeg and ffprobe for videos.
Prints a JSON summary on the last line: {"added": [...], "updated": [...], "removed": [...]}.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps
try:  # HEIC/HEIF support; without it those photos are skipped with a warning
    from pillow_heif import register_heif_opener
    register_heif_opener()
    HEIF = True
except ImportError:
    HEIF = False

IMAGE_EXT = {".heic", ".heif", ".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi", ".3gp"}
VIDEO_SIDE = 1280      # long side of the web video, px
VIDEO_WARN_MB = 50     # GitHub refuses files over 100 MB; warn well before
# Match YYYY-MM-DD, YYYY-MM, compact camera YYYYMMDD, or bare YYYY only at a non-digit boundary
# so phone filenames like "20261206_17240576.jpeg" are never split into bare "2026" + "1206…".
NAME_RE = re.compile(
    r"^(?:(?P<y>\d{4})-(?P<m>\d{2})(?:-(?P<d>\d{2}))?"
    r"|(?P<cy>\d{4})(?P<cm>\d{2})(?P<cd>\d{2})"
    r"|(?P<oy>\d{4}))(?![0-9])\s*(?P<rest>.*)$"
)
FIELD_RE = re.compile(r"^\s*(técnica|tecnica|technique|etiquetas|tags|favorito|favourite|año|year|mes|month)\s*:\s*(.*)$", re.I)
FIELD_MAP = {"técnica": "technique", "tecnica": "technique", "technique": "technique",
             "etiquetas": "tags", "tags": "tags", "favorito": "favourite", "favourite": "favourite",
             "año": "year", "year": "year", "mes": "month", "month": "month"}
SESSION_MIN = 6  # this many pieces on one exact day = a photo session of older work
MONTHS = {name: i + 1 for names in (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "january february march april may june july august september october november december")
    for i, name in enumerate(names.split())}
MONTHS["setiembre"] = 9


def month_of(value):
    """'6', '06', 'junio', 'Jun', 'june' -> 6; anything else -> None."""
    v = value.strip().lower()
    if v.isdigit():
        return int(v) if 1 <= int(v) <= 12 else None
    hits = {m for name, m in MONTHS.items() if len(v) >= 3 and name.startswith(v)}
    return hits.pop() if len(hits) == 1 else None


# ---------- image pipeline ----------

def load(path):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im)  # upright, then the EXIF is dropped with the object
    return pixels(im)


def pixels(im):
    """Only the picture: convert() keeps im.info, and saving a JPEG writes its "comment" back (a
    JPEG's COM, a PNG's text) as a COM segment. No colour profile is kept either."""
    im = im.convert("RGB")
    im.info = {}
    return im


def find_paper(im):
    """Return the 4 corners of the sheet of paper, or None if there is no clear sheet.

    Two cues, tried in order: (1) bright, unsaturated paper; (2) for a sheet painted edge to
    edge (blue sea, black night), everything that is not wood-coloured floor. The first is
    tried first because an orange drawing can look like wood. A candidate counts only if it
    covers 20-95 % of the photo: a scan or a digital drawing is ~100 % and is left as is.
    """
    rgb = np.asarray(im)
    scale = 800 / max(rgb.shape[:2])
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_RGB2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    paper = (v > 150) & (s < 60)
    wood = (h >= 5) & (h <= 25) & (s > 50) & (v > 40) & (v < 225)
    for cue in (paper, ~wood):
        quad = _sheet(cue.astype(np.uint8) * 255, small.shape[0] * small.shape[1])
        if quad is not None:
            return quad / scale
    return None


def _sheet(mask, total):
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))     # floor grain
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((25, 25), np.uint8))  # the drawing itself
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    c = max(contours, key=cv2.contourArea)
    if not 0.20 <= cv2.contourArea(c) / total <= 0.95:
        return None
    hull = cv2.convexHull(c)
    for eps in (0.02, 0.03, 0.045, 0.06, 0.08):  # crumpled or torn sheet: loosen until 4 corners
        approx = cv2.approxPolyDP(hull, eps * cv2.arcLength(hull, True), True)
        if len(approx) == 4:
            return np.array(approx, dtype=np.float32).reshape(4, 2)
    return np.array(cv2.boxPoints(cv2.minAreaRect(hull)), dtype=np.float32)


def warp(im, quad):
    rgb = np.asarray(im)
    s, d = quad.sum(1), np.diff(quad, axis=1).ravel()
    tl, br, tr, bl = quad[np.argmin(s)], quad[np.argmax(s)], quad[np.argmin(d)], quad[np.argmax(d)]
    w = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    h = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    m = cv2.getPerspectiveTransform(np.float32([tl, tr, br, bl]), np.float32([[0, 0], [w, 0], [w, h], [0, h]]))
    out = cv2.warpPerspective(rgb, m, (w, h), flags=cv2.INTER_CUBIC)
    # Trim a thin margin: the warped edge often keeps a sliver of floor.
    mx, my = int(w * 0.012), int(h * 0.012)
    return Image.fromarray(out[my:h - my, mx:w - mx])


def process(path, crop=True):
    im = load(path)
    cropped = False
    if crop:
        quad = find_paper(im)
        if quad is not None:
            im, cropped = warp(im, quad), True
    return im, cropped


def is_video(path):
    return path.suffix.lower() in VIDEO_EXT


def transcode(path, dest):
    """Write a silent web MP4 of `path` to `dest` with no metadata (no GPS, no camera, no date)."""
    side = VIDEO_SIDE
    scale = (f"scale='if(gte(iw,ih),min({side},iw),-2)':'if(gte(iw,ih),-2,min({side},ih))'")
    tmp = dest.with_suffix(".part.mp4")
    subprocess.run(
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(path),
         "-map", "0:v:0", "-an", "-map_metadata", "-1", "-map_chapters", "-1",
         "-vf", scale, "-c:v", "libx264", "-preset", "slow", "-crf", "26",
         "-maxrate", "3M", "-bufsize", "6M", "-pix_fmt", "yuv420p",
         "-metadata", "creation_time=", "-fflags", "+bitexact", "-flags:v", "+bitexact",
         "-movflags", "+faststart", str(tmp)],
        check=True)
    tmp.replace(dest)
    mb = dest.stat().st_size / 1e6
    if mb > VIDEO_WARN_MB:
        print(f"ingest: {path.name}: web video is {mb:.0f} MB (GitHub refuses files over 100 MB)", file=sys.stderr)


def poster(path):
    """A frame from the first second (or the very first, for a shorter clip), upright."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "poster.png"
        for at in ("1", "0"):
            subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-ss", at, "-i", str(path),
                            "-frames:v", "1", str(out)], check=False)
            if out.exists() and out.stat().st_size:
                return pixels(Image.open(out))
    raise RuntimeError(f"{path.name}: could not read a frame")


def video_date(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format_tags=creation_time",
                            "-of", "default=nw=1:nk=1", str(path)], capture_output=True, text=True, timeout=60)
        raw = r.stdout.strip()
        if re.match(r"\d{4}-\d{2}-\d{2}", raw) and not raw.startswith("1970"):
            return raw[:10]
    except Exception:
        pass
    return None


def save_web(im, dest_dir, pid):
    big = im.copy()
    big.thumbnail((1600, 1600), Image.LANCZOS)
    big.save(dest_dir / f"{pid}.jpg", "JPEG", quality=82, optimize=True, progressive=True)
    thumb = im.copy()
    thumb.thumbnail((600, 600), Image.LANCZOS)
    thumb.save(dest_dir / f"{pid}-thumb.jpg", "JPEG", quality=78, optimize=True, progressive=True)


# ---------- metadata ----------

def photo_date(path):
    try:
        exif = Image.open(path).getexif()
        raw = exif.get_ifd(0x8769).get(36867) or exif.get(306)  # DateTimeOriginal, DateTime
        if raw:
            return raw[:10].replace(":", "-")
    except Exception:
        pass
    return None


def parse_name(path):
    stem = path.stem
    m = NAME_RE.match(stem)
    date, rest = None, stem
    if m:
        try:
            if m.group("y"):
                y, mo, d = int(m.group("y")), int(m.group("m")), m.group("d")
                if d:
                    date = dt.date(y, mo, int(d)).isoformat()
                elif 1 <= mo <= 12:
                    date = f"{y:04d}-{mo:02d}"
            elif m.group("cy"):
                date = dt.date(int(m.group("cy")), int(m.group("cm")), int(m.group("cd"))).isoformat()
            elif m.group("oy"):
                y = int(m.group("oy"))
                if 1900 <= y <= 2200:
                    date = f"{y:04d}"
        except ValueError:
            date = None
        if date:
            rest = m.group("rest")
    if " - " in rest:
        title = rest.split(" - ", 1)[1].strip()
    elif rest.startswith("- "):
        title = rest[2:].strip()
    else:
        title = ""
    # "1430", "142817", "2026-12-06 17.24": a camera's date or time, not a title. A full date inside
    # other words ("WhatsApp 2026-12-07") is no title either: exact dates are never published.
    if re.fullmatch(r"[\d\s_.:-]*", title) or re.search(r"(?<!\d)(?:19|20)\d\d[-_.]?[01]\d[-_.]?[0-3]\d(?!\d)", title):
        title = ""
    return date, (title[:1].upper() + title[1:]) if title else ""


def read_txt(path):
    fields, story = {}, []
    txt = path.with_suffix(".txt")
    if not txt.exists():
        return fields, ""
    lines = txt.read_text(encoding="utf-8", errors="replace").splitlines()
    i = 0
    while i < len(lines) and (m := FIELD_RE.match(lines[i])):
        fields[FIELD_MAP[m.group(1).lower()]] = m.group(2).strip()
        i += 1
    story = "\n".join(lines[i:]).strip()
    return fields, story


def age_label(date, birth):
    """date is YYYY, YYYY-MM or YYYY-MM-DD; returns '4' or a range '3–4' when imprecise."""
    if not birth or not date:
        return ""
    parts = [int(x) for x in date.split("-")]
    y = parts[0]
    lo = dt.date(y, parts[1] if len(parts) > 1 else 1, parts[2] if len(parts) > 2 else 1)
    if len(parts) == 3:
        hi = lo
    elif len(parts) == 2:
        nxt = dt.date(y + (parts[1] == 12), parts[1] % 12 + 1, 1)
        hi = nxt - dt.timedelta(days=1)
    else:
        hi = dt.date(y, 12, 31)
    age = lambda d: d.year - birth.year - ((d.month, d.day) < (birth.month, birth.day))
    a, b = max(age(lo), 0), max(age(hi), 0)
    return str(a) if a == b else f"{a}–{b}"


def sidecar(pid, year, month, age, title, fields, story, order, video=False):
    fav = fields.get("favourite", "").lower() in ("sí", "si", "yes", "true")
    lines = ["---", f"id: {pid}", f"year: {year}"]
    if month:
        lines.append(f"month: {month}")
    lines.append(f"order: {order}")
    if age:
        lines.append(f"age: {age}")
    if fields.get("technique"):
        lines.append(f"technique: {fields['technique']}")
    lines.append(f'title: "{title.replace(chr(34), "")}"')
    if fields.get("tags"):
        lines.append(f"tags: {fields['tags']}")
    lines.append(f"favourite: {'yes' if fav else 'no'}")
    if video:
        lines.append("video: yes")
    lines.append("---")
    return "\n".join(lines) + "\n" + (story + "\n" if story else "")


# ---------- sync ----------

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sources(src):
    return sorted(p for p in src.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT | VIDEO_EXT)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("source", type=Path)
    ap.add_argument("content", type=Path, nargs="?")
    ap.add_argument("--state", type=Path)
    ap.add_argument("--birthdate", default=os.environ.get("TRAZOS_BIRTHDATE"))
    ap.add_argument("--no-crop", action="store_true")
    ap.add_argument("--reprocess", action="store_true")
    ap.add_argument("--preview", type=Path)
    a = ap.parse_args()
    files = sources(a.source)
    # Names skipped for a missing tool or because the file cannot be read (cut short, an `año:` that
    # is not a year): what they were is kept on the site, never removed, and the rest goes on.
    skipped_videos = set()
    if not HEIF:
        for p in [p for p in files if p.suffix.lower() in (".heic", ".heif")]:
            print(f"ingest: {p.name}: skipped, pillow-heif is not installed", file=sys.stderr)
            skipped_videos.add(p.name)
        files = [p for p in files if p.suffix.lower() not in (".heic", ".heif")]
    have_ffmpeg = bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))
    if not have_ffmpeg:
        videos = sorted(p.name for p in files if is_video(p))
        skipped_videos.update(videos)
        for name in videos:
            print(f"ingest: {name}: skipped, ffmpeg/ffprobe are not installed", file=sys.stderr)
        files = [p for p in files if not is_video(p)]
    if not files:
        # A sync that sees ZERO originals must not wipe the site: a missing mount looks the same.
        sys.exit(f"ingest: no images in {a.source}; refusing to treat that as 'delete everything'")

    if a.preview:
        a.preview.mkdir(parents=True, exist_ok=True)
        for p in files:
            try:
                im, cropped = (poster(p), False) if is_video(p) else process(p, not a.no_crop)
                im.thumbnail((900, 900))
                im.save(a.preview / f"{p.stem}.jpg", "JPEG", quality=80)
            except Exception as err:
                print(f"ingest: {p.name}: skipped, {err}", file=sys.stderr)
                continue
            print(f"{'crop' if cropped else 'full'}  {p.name}")
        return

    if not (a.content and a.state):
        ap.error("CONTENT_DIR and --state are required unless --preview")
    birth = dt.date.fromisoformat(a.birthdate) if a.birthdate else None
    pieces = a.content / "pieces"
    pieces.mkdir(parents=True, exist_ok=True)
    state = json.loads(a.state.read_text()) if a.state.exists() else {}
    # state: {hash: {"id": ..., "sig": "<name>|<size>|<mtime>|<txt mtime>", "sort": "<date>"}}
    seen, added, updated = set(), [], []
    entries = []
    def skip(p, err):
        print(f"ingest: {p.name}: skipped, {err}", file=sys.stderr)
        skipped_videos.add(p.name)

    for p in files:
        try:
            st = p.stat()
            txt = p.with_suffix(".txt")
            sig = f"{p.name}|{st.st_size}|{int(st.st_mtime)}|{int(txt.stat().st_mtime) if txt.exists() else 0}"
            known = next((h for h, v in state.items() if v.get("sig", "").split("|")[1:3] == sig.split("|")[1:3]
                          and v.get("name") == p.name), None)
            h = known or sha(p)
            name_date, title = parse_name(p)
            fields, story = read_txt(p)
            if fields.get("year") and not re.fullmatch(r"[0-9]{4}", fields["year"]):
                raise ValueError(f"año {fields['year']!r} is not a year like 2025")
            exif = None if fields.get("year") or name_date else (video_date(p) if is_video(p) else photo_date(p))
            date = fields.get("year") or name_date or exif or dt.date.fromtimestamp(st.st_mtime).isoformat()
        except Exception as err:
            skip(p, err)
            continue
        seen.add(h)
        # Only a date the name or the photo gave can carry a month; the file's mtime cannot.
        trusted = not fields.get("year") and bool(name_date or exif)
        entries.append((h, p, sig, date, title, fields, story, trusted, st.st_mtime))

    sessions = {d for d in {e[3] for e in entries}
                if len(d) == 10 and sum(e[3] == d and e[7] for e in entries) >= SESSION_MIN}

    def sort_key(e):
        _, p, _, date, _, fields, _, _, mtime = e
        year = int(date[:4])
        # A bare year ("2026") sorts before "2026-01-01", putting a newly dropped year-only
        # file at order: 1 (bottom of the year) and shifting every existing sidecar in that
        # year. Use an explicit month from .txt when given, else the file's mtime.
        m = month_of(fields["month"]) if fields.get("month") else None
        if m:
            key = date if len(date) >= 7 and date[5:7] == f"{m:02d}" else f"{year}-{m:02d}"
        elif len(date) >= 7:
            key = date
        else:
            key = dt.datetime.fromtimestamp(mtime).isoformat(timespec="seconds")
        return (year, key, p.name)

    # Stable ordering inside a year: by date (or mtime for year-only files), then name. Only the ordinal is published.
    entries.sort(key=sort_key)
    per_year = {}
    # An original saved again (turned, cropped, exported anew) has another hash under the same name.
    # It is the same piece: with a new id it would lose what the admin decided, and a piece taken off
    # the site, or what a frame cut out, would be published.
    resaved = {v["name"]: h for h, v in state.items() if h not in seen and v.get("name")}
    for h, p, sig, date, title, fields, story, trusted, _ in entries:
        year = int(date[:4])
        per_year[year] = per_year.get(year, 0) + 1
        old = None if h in state else resaved.get(p.name)
        prev = state.get(old or h)
        if prev:
            pid = prev["id"]
        else:  # the first ten may be in use: by a piece saved again since, whose first original this is
            taken = {v["id"] for v in state.values()}
            pid = next(h[i:i + 10] for i in range(0, 60, 10) if h[i:i + 10] not in taken)
        if fields.get("month"):
            month = month_of(fields["month"])
            if not month:
                print(f"ingest: {p.name}: mes {fields['month']!r} not understood; left without month", file=sys.stderr)
            when = date if month and date[5:7] == f"{month:02d}" else (f"{year}-{month:02d}" if month else str(year))
        elif trusted and len(date) >= 7 and date not in sessions:
            month, when = int(date[5:7]), date
        else:
            month, when = None, str(year)
        md = sidecar(pid, year, month, age_label(when, birth), title, fields, story, per_year[year],
                     video=is_video(p))
        md_path = pieces / f"{pid}.md"
        image_missing = not (pieces / f"{pid}.jpg").exists() or (is_video(p) and not (pieces / f"{pid}.mp4").exists())
        # Framed in the admin (it keeps the original as <id>-master.jpg): the edit wins, as edits/ do.
        framed = (pieces / f"{pid}-master.jpg").exists()
        if old and framed:
            print(f"ingest: {p.name}: saved again, but {pid} is framed in the admin; its framed image stays "
                  "(remove the frame there, then --reprocess, to use the new one)", file=sys.stderr)
        remake = bool(image_missing or ((a.reprocess or old) and not framed))
        if remake:
            try:
                if is_video(p):
                    transcode(p, pieces / f"{pid}.mp4")
                    save_web(poster(pieces / f"{pid}.mp4"), pieces, pid)
                else:
                    im, _ = process(p, not a.no_crop)
                    save_web(im, pieces, pid)
            except Exception as err:  # its piece, if it had one, stays as it was
                (pieces / f"{pid}.part.mp4").unlink(missing_ok=True)
                skip(p, err)
                continue
        if image_missing or not md_path.exists() or md_path.read_text(encoding="utf-8") != md:
            md_path.write_text(md, encoding="utf-8")
            (added if not prev else updated).append(pid)
        elif a.reprocess or (old and remake):
            updated.append(pid)
        if old:
            del state[old]
        state[h] = {"id": pid, "sig": sig, "name": p.name}

    removed = []
    # A skipped file is still in the archive: keep it on the site.
    for h in [h for h in state if h not in seen and state[h].get("name") not in skipped_videos]:
        pid = state.pop(h)["id"]
        for f in (f"{pid}.md", f"{pid}.jpg", f"{pid}-thumb.jpg", f"{pid}.mp4", f"{pid}-master.jpg",
                  f"{pid}-master-thumb.jpg"):
            (pieces / f).unlink(missing_ok=True)
        removed.append(pid)

    tmp = a.state.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False))
    tmp.replace(a.state)
    print(json.dumps({"added": added, "updated": updated, "removed": removed}))


if __name__ == "__main__":
    main()
