#!/usr/bin/env python3
"""trazos: build a static, private-by-design art archive from a content folder.

    python3 build.py [CONTENT_DIR]          (default: the current directory)

CONTENT_DIR holds:
  trazos.toml            site settings (see example/trazos.toml)
  pieces/<id>.md         front matter + the story in the artist's words
  pieces/<id>.jpg        web version (long side 1600 px, metadata stripped)
  pieces/<id>-thumb.jpg  grid version (long side 600 px)
  pieces/<id>.mp4        a video piece (`video: yes`): web MP4, metadata stripped; the .jpg is its poster
  site/                  optional extra static files (CNAME, favicon...), copied last
  edits/<id>.json        optional hand edits (the /admin/ page writes them); they win over pieces/<id>.md
  pieces/<id>-master*.jpg  the original of an image framed in the admin; never published
  admin-key.json         written by /admin/ on setup: the GitHub token, encrypted with the admin password

Output goes to CONTENT_DIR/public. Standard library only (Python 3.11+).
"""
import base64
import hashlib
import html
import json
import re
import shutil
import sys
import tomllib
import urllib.parse
import zlib
import math
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

ENGINE = Path(__file__).resolve().parent
ASSETS = ENGINE / "assets"

FIELDS = ("id", "year", "month", "order", "age", "technique", "title", "tags", "favourite", "hidden", "artists", "video")
# Hand-made ids look like 2026-001; tools/ingest.py uses a short content hash.
ID_RE = re.compile(r"^(\d{4}-\d{3}|[0-9a-f]{10})$")
AGE_RE = re.compile(r"^(\d+)(?:\s*[-–]\s*(\d+))?$")
# Fields an edit may also give as a number or as true/false instead of text.
EDIT_NUMBERS, EDIT_FLAGS = ("year", "month", "age"), ("favourite", "hidden", "video")

STRINGS = {
    "es": {
        "by_year": "Por año", "tags": "Etiquetas", "favourites": "Favoritos",
        "by": "De {names}", "and": " y ", "untitled": "Sin título", "empty": "Todavía no hay obras aquí. Pronto.",
        "no_tags": "Sin etiquetas todavía.", "no_favs": "Sin favoritos todavía.",
        "age_one": "{n} año", "age_many": "{n} años", "and": " y ",
        "ages_many": "{list} años", "default_title": "Las obras de {artist}", "enter": "Entrar",
        "lang_name": "Español", "locale": "es_ES", "count": "{n} obras",
        "about": "Los dibujos de {artist}, guardados año a año: cada uno con la edad que tenía al "
                 "hacerlo y, a veces, su historia.",
        "made_with": "Hecho con", "by_jiru": "de", "language": "Idioma", "skip": "Saltar al contenido", "source": "Código de trazos en GitHub",
        "techniques": ["lápiz", "lápices de colores", "ceras", "rotuladores", "témpera", "acuarela",
                       "pintura de dedos", "tiza", "pastel", "collage", "pegatinas", "purpurina",
                       "plastilina", "digital", "técnica mixta"],
        "summary": "{n} dibujos y obras de {artist}, de {first} a {last}.", "summary_one": "{n} dibujos y obras de {artist}, de {first}.",
        "rights": "© {artist}. Todos los derechos reservados. No se autoriza copiar estas obras ni usarlas "
                  "para minería de textos y datos o para entrenar inteligencia artificial "
                  "(art. 4.3 de la Directiva (UE) 2019/790).",
    },
    "en": {
        "by_year": "By year", "tags": "Tags", "favourites": "Favourites",
        "by": "By {names}", "and": " and ", "untitled": "Untitled", "empty": "No pieces here yet. Soon.",
        "no_tags": "No tags yet.", "no_favs": "No favourites yet.",
        "age_one": "age {n}", "age_many": "age {n}", "and": " and ",
        "ages_many": "ages {list}", "default_title": "The art of {artist}", "enter": "Log in",
        "lang_name": "English", "locale": "en_GB", "count": "{n} pieces",
        "about": "{artist}'s drawings, kept year by year: each one with the age it was made at "
                 "and, sometimes, its story.",
        "made_with": "Made with", "by_jiru": "by", "language": "Language", "skip": "Skip to content", "source": "trazos source code on GitHub",
        "techniques": ["pencil", "coloured pencils", "crayons", "markers", "poster paint", "watercolour",
                       "finger paint", "chalk", "pastels", "collage", "stickers", "glitter",
                       "modelling clay", "digital", "mixed media"],
        "summary": "{n} drawings and pieces by {artist}, {first} to {last}.", "summary_one": "{n} drawings and pieces by {artist}, from {first}.",
        "rights": "© {artist}. All rights reserved. Copying these works, or using them for text and data "
                  "mining or to train artificial intelligence, is not permitted "
                  "(Art. 4(3) of Directive (EU) 2019/790).",
    },
}
# GitHub's mark (Octicons, MIT), inline so the page still makes no request outside the site.
GITHUB_MARK = ('<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">'
               '<path fill="currentColor" d="M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z"/></svg>')
# Crawlers that only obey a robots.txt group naming them. `User-agent: *` already covers the
# rest; naming them costs nothing and closes that gap. AI training and AI search first: those
# are refused even when `protect` is off; search engines only when it is on.
AI_BOTS = (
    "GPTBot", "ChatGPT-User", "OAI-SearchBot", "ClaudeBot", "Claude-User", "Claude-SearchBot",
    "anthropic-ai", "Google-Extended", "GoogleOther", "Applebot-Extended", "CCBot", "PerplexityBot",
    "Perplexity-User", "Bytespider", "meta-externalagent", "meta-externalfetcher", "FacebookBot",
    "Amazonbot", "cohere-ai", "cohere-training-data-crawler", "Diffbot", "DuckAssistBot",
    "MistralAI-User", "YouBot", "Timpibot", "ImagesiftBot", "Omgilibot", "img2dataset",
    "AI2Bot",
)
BLOCKED_BOTS = AI_BOTS + ("PetalBot", "Googlebot-Image", "bingbot", "Googlebot")
# Link-preview fetchers (WhatsApp, Telegram, Signal goes client-side...): they read one page when
# someone shares a link, to draw its card, and do not index. `protect` lets them in so a shared
# link shows the title and picture; search engines and AI crawlers stay out.
PREVIEW_BOTS = ("facebookexternalhit", "WhatsApp", "TelegramBot", "Slackbot-LinkExpanding",
                "Discordbot", "Twitterbot", "LinkedInBot")
# WhatsApp drops a preview image heavier than about 300 KB; above that the thumbnail is used.
PREVIEW_MAX_BYTES = 300_000
# Page slugs stay ASCII and language-neutral so URLs never change with `lang`.
TAGS_PAGE, FAVS_PAGE = "tags.html", "favourites.html"


def fail(msg):
    raise SystemExit(f"trazos: {msg}")


def load_config(root):
    path = root / "trazos.toml"
    if not path.exists():
        fail(f"{path} not found (copy example/trazos.toml)")
    cfg = tomllib.loads(path.read_text(encoding="utf-8"))
    if not cfg.get("artist"):
        fail("trazos.toml: `artist` is required")
    cfg.setdefault("lang", "es")
    if cfg["lang"] not in STRINGS:
        fail(f"trazos.toml: lang must be one of {', '.join(STRINGS)}")
    # `protect` (default on) keeps the site out of search engines and AI crawlers and reserves
    # text-and-data-mining rights. `noindex` is its old name and still works.
    cfg.setdefault("protect", cfg.get("noindex", True))
    t = STRINGS[cfg["lang"]]
    cfg.setdefault("title", t["default_title"].format(artist=cfg["artist"]))
    # `languages = ["es", "en"]`: the site is also built in the other languages, under /<code>/.
    # `lang` stays at the root; `title_<code>` / `rights_<code>` name the others (else the defaults). Only the site's own words change; titles,
    # stories and tags are shown as written.
    langs = cfg.get("languages") or [cfg["lang"]]
    if not isinstance(langs, list) or any(l not in STRINGS for l in langs):
        fail(f"trazos.toml: languages must be a list of {', '.join(STRINGS)}")
    cfg["languages"] = [cfg["lang"]] + [l for l in dict.fromkeys(langs) if l != cfg["lang"]]
    # `url = "https://example.org"`: the public address. Link previews (WhatsApp...) need it to
    # point at the picture, so without it a shared link shows only the title.
    if cfg.get("url"):
        if not re.match(r"^https?://[^\s/]+(/[^\s]*)?$", cfg["url"]):
            fail("trazos.toml: url must look like https://example.org")
        cfg["url"] = cfg["url"].rstrip("/")
    # `admin = "owner/repo"` adds a login page at /admin/ that edits this repo through the GitHub API.
    if cfg.get("admin") and not re.match(r"^[\w.-]+/[\w.-]+$", cfg["admin"]):
        fail("trazos.toml: admin must look like owner/repo")
    if cfg.get("admin_committer") and not re.match(r"^[^<>]+ <[^<>@\s]+@[^<>\s]+>$", cfg["admin_committer"]):
        fail("trazos.toml: admin_committer must look like Name <email>")
    # `admin_deploy = "owner/repo"`: the site is published from another repo (content kept private,
    # see the `site` workflow); after each save the admin asks that repo's pages.yml to run.
    if cfg.get("admin_deploy") and not re.match(r"^[\w.-]+/[\w.-]+$", cfg["admin_deploy"]):
        fail("trazos.toml: admin_deploy must look like owner/repo")
    # `techniques = ["ceras", ...]`: the admin's pick-list for a piece's technique (else a stock list
    # in the site's language). A technique already on a piece stays in the list either way.
    tech = cfg.get("techniques")
    if tech is not None and (not isinstance(tech, list) or any(not isinstance(x, str) or not x.strip() for x in tech)):
        fail("trazos.toml: techniques must be a list of names")
    return cfg


# Atoms a camera or phone leaves in a video: where (GPS), with what, and by whom.
VIDEO_META = (b"\xa9xyz", b"com.apple.quicktime.location", b"com.apple.quicktime.make",
              b"com.apple.quicktime.model", b"\xa9mak", b"\xa9mod", b"loci")
# Boxes that hold other boxes on the way to the headers and tags; the media itself is not read.
MP4_CONTAINERS = {b"moov", b"trak", b"mdia"}


def mp4_boxes(data, start, end):
    """(type, payload start, end) of each box in data[start:end]."""
    i = start
    while i + 8 <= end:
        size, kind = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8]
        head = 8
        if size == 1:
            size, head = int.from_bytes(data[i + 8:i + 16], "big"), 16
        elif size == 0:
            size = end - i
        if size < head or i + size > end:
            return
        yield kind, i + head, i + size
        i += size


def mp4_tags(data, start, end, where):
    """What a udta or meta box says beyond a handler and an empty item list, or ""."""
    if where == b"meta" and data[start:start + 4] == b"\0\0\0\0":
        start += 4  # ISO meta is a full box (version and flags); QuickTime's is not
    pos = start
    for kind, a, b in mp4_boxes(data, start, end):
        pos = b
        if where == b"udta" and kind == b"meta":
            found = mp4_tags(data, a, b, b"meta")
        elif where == b"meta" and kind == b"hdlr" or where == b"meta" and kind == b"ilst" and a == b:
            found = ""
        else:
            found = f"a {kind.decode('latin-1')!r} tag"
        if found:
            return found
    return "" if pos == end else f"an unreadable {where.decode()} box"


def video_has_metadata(path):
    """What an MP4 still says about where, when, with what or by whom ("" for nothing): camera and
    location atoms, a creation or modification time, any tag (title, date, comment...) or XMP.
    ingest.py writes none of them."""
    data = path.read_bytes()
    if data[4:8] != b"ftyp":
        fail(f"{path.name}: not an MP4")
    if any(atom in data for atom in VIDEO_META):
        return "location or camera atoms"

    def walk(start, end):
        for kind, a, b in mp4_boxes(data, start, end):
            if kind in (b"mvhd", b"tkhd", b"mdhd"):
                n = 8 if data[a] == 1 else 4  # version 1 stores 64-bit times
                if any(data[a + 4:a + 4 + 2 * n]):
                    return f"a date ({kind.decode()} creation or modification time)"
            elif kind in (b"udta", b"meta"):
                found = mp4_tags(data, a, b, kind)
                if found:
                    return found
            elif kind == b"uuid":
                return "a uuid box (XMP)"
            elif kind in MP4_CONTAINERS:
                found = walk(a, b)
                if found:
                    return found
        return ""
    return walk(0, len(data))


def has_metadata(img):
    """What a JPEG carries besides its picture ("" for nothing). A built site must never leak it."""
    return jpeg_metadata(img.read_bytes(), img.name)


def jpeg_metadata(data, name):
    """has_metadata on a JPEG's bytes.
    Only an APP0 JFIF header (with no thumbnail) and an APP2 ICC colour profile may stay; EXIF and XMP (APP1), IPTC
    (APP13), comments (COM), any other APPn, and bytes after the end of the image may not, in
    front of the picture or between its scans."""
    if data[:2] != b"\xff\xd8":
        fail(f"{name}: not a JPEG")
    names = {0xE1: "EXIF or XMP (APP1)", 0xED: "IPTC (APP13)", 0xFE: "a comment (COM)"}
    i, n = 2, len(data)
    while i + 2 <= n:
        if data[i] != 0xFF:
            return f"bytes outside any segment at {i}"
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker == 0xD9:  # end of image
            return "data after the end of the image" if data[i + 2:].strip(b"\0") else ""
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:  # no length
            i += 2
            continue
        length = int.from_bytes(data[i + 2:i + 4], "big")
        seg = data[i + 4:i + 2 + length]
        if marker == 0xE0 and seg.startswith(b"JFIF\0") and not any(seg[12:14]):
            pass  # JFIF without its own thumbnail, which could still show what a framing left out
        elif marker == 0xE2 and seg.startswith(b"ICC_PROFILE\0"):
            pass
        elif 0xE0 <= marker <= 0xEF or marker == 0xFE:
            return names.get(marker, f"an APP{marker - 0xE0} segment")
        i += 2 + length
        if marker == 0xDA:  # the compressed picture runs to the next marker that is not a stuffed 0xFF00 or a restart
            while True:
                j = data.find(b"\xff", i)
                if j < 0 or j + 1 >= n:
                    return ""  # cut short: nothing after it to read
                if data[j + 1] == 0 or 0xD0 <= data[j + 1] <= 0xD7:
                    i = j + 2
                elif data[j + 1] == 0xFF:
                    i = j + 1
                else:
                    i = j
                    break
    return ""


# What a PNG may carry besides its picture: the image itself, colour and pixel-size information,
# animation (APNG). Text (tEXt, zTXt, iTXt), EXIF (eXIf), a date (tIME) and any other chunk,
# private ones included, may not.
PNG_CHUNKS = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sBIT", b"sRGB",
              b"cICP", b"mDCV", b"cLLI", b"bKGD", b"hIST", b"pHYs", b"acTL", b"fcTL", b"fdAT"}


def png_metadata(data, name):
    """What a PNG carries besides its picture ("" for nothing), like has_metadata for a JPEG."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        fail(f"{name}: not a PNG")
    i = 8
    while i + 8 <= len(data):
        length, kind = int.from_bytes(data[i:i + 4], "big"), data[i + 4:i + 8]
        if kind not in PNG_CHUNKS:
            return f"a {kind.decode('latin-1')!r} chunk"
        i += 12 + length
        if kind == b"IEND":
            return "data after the end of the image" if data[i:].strip(b"\0") else ""
    return "an image cut short (no IEND)"


def ico_metadata(data, name):
    """An .ico holds PNG or BMP images: each PNG passes png_metadata; a BMP may be a plain 40-byte-header
    bitmap only (the V5 header can name a colour profile file), with nothing after its pixels and
    mask; and no byte of the file may sit outside an image."""
    if len(data) < 6 or data[:4] not in (b"\0\0\1\0", b"\0\0\2\0") or not data[4] | data[5]:
        fail(f"{name}: not an ICO")
    n = int.from_bytes(data[4:6], "little")
    if 6 + 16 * n > len(data):
        return "a list of images cut short"
    spans = []
    for k in range(n):
        size, off = struct.unpack("<II", data[6 + 16 * k + 8:6 + 16 * k + 16])
        img = data[off:off + size]
        if off < 6 + 16 * n or off + size > len(data):
            return f"image {k + 1} outside the file"
        if img[:8] == b"\x89PNG\r\n\x1a\n":
            found = png_metadata(img, f"{name} (image {k + 1})")
        elif img[:4] == b"\x28\0\0\0" and len(img) >= 40:
            w, h, _, bpp, comp, _, _, _, colours = struct.unpack("<iiHHIIiiI", img[4:36])
            w, h = abs(w), abs(h) // 2  # the height counts the pixels and the mask
            colours = colours or (1 << bpp if bpp <= 8 else 0)
            need = 40 + (12 if comp == 3 else 0) + 4 * colours + ((w * bpp + 31) // 32 + (w + 31) // 32) * 4 * h
            found = f"a BMP compressed with method {comp}" if comp not in (0, 3) else (
                "bytes after the picture" if img[need:].strip(b"\0") else "")
        else:
            found = "neither a PNG nor a plain BMP"
        if found:
            return f"image {k + 1}: {found}"
        spans.append((off, off + size))
    pos = 6 + 16 * n
    for a, b in sorted(spans):
        if data[pos:a].strip(b"\0"):
            return f"bytes outside any image at {pos}"
        pos = max(pos, b)
    return "data after the last image" if data[pos:].strip(b"\0") else ""


def gif_metadata(data, name):
    """What a GIF carries besides its picture ("" for nothing). Only images, graphic-control blocks
    (frame timing) and the NETSCAPE2.0 loop count may stay; comments, plain text and every other
    application extension (XMP, ICC...) may not."""
    if data[:6] not in (b"GIF87a", b"GIF89a") or len(data) < 13:
        fail(f"{name}: not a GIF")
    table = lambda flags: 3 << ((flags & 7) + 1) if flags & 0x80 else 0

    def blocks(i):
        """The sub-blocks from i, up to their empty terminator: (their bytes, where they end)."""
        out = []
        while i < len(data) and data[i]:
            out.append(data[i + 1:i + 1 + data[i]])
            i += 1 + data[i]
        return out, i + 1

    i = 13 + table(data[10])
    while i < len(data):
        if data[i] == 0x3B:  # trailer
            return "data after the end of the image" if data[i + 1:].strip(b"\0") else ""
        if data[i] == 0x2C:  # an image: descriptor, local colour table, LZW code size, the data
            if i + 10 > len(data):
                break
            _, i = blocks(i + 11 + table(data[i + 9]))
        elif data[i] == 0x21 and i + 1 < len(data):
            label = data[i + 1]
            subs, end = blocks(i + 2)
            if label == 0xF9 and [len(s) for s in subs] == [4]:
                pass
            elif label == 0xFF and subs[:1] == [b"NETSCAPE2.0"]:
                if any(len(s) != 3 or s[0] != 1 for s in subs[1:]):
                    return "a NETSCAPE2.0 block carrying more than a loop count"
            elif label == 0xFF:
                return f"an application extension ({(subs or [b''])[0].decode('latin-1')!r})"
            else:
                return {0xFE: "a comment", 0x01: "a plain text extension", 0xF9: "a malformed graphic control block"}.get(
                    label, f"an extension 0x{label:02x}")
            i = end
        else:
            return f"bytes outside any block at {i}"
    return "an image cut short (no trailer)"


# The WebP chunks that are the picture: lossy and lossless data, alpha, animation and the colour
# profile. EXIF, XMP and anything unknown may not stay; inside an animation frame, only its picture.
WEBP_CHUNKS = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}
WEBP_FRAME = {b"VP8 ", b"VP8L", b"ALPH"}


def webp_metadata(data, name):
    """What a WebP carries besides its picture ("" for nothing)."""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        fail(f"{name}: not a WebP")
    end = min(len(data), 8 + int.from_bytes(data[4:8], "little"))

    def chunks(i, end, allowed):
        while i + 8 <= end:
            kind, size = data[i:i + 4], int.from_bytes(data[i + 4:i + 8], "little")
            if kind not in allowed:
                return f"a {kind.decode('latin-1')!r} chunk" + ("" if allowed is WEBP_CHUNKS else " in a frame")
            if kind == b"ANMF":
                found = chunks(i + 24, min(end, i + 8 + size), WEBP_FRAME)
                if found:
                    return found
            i += 8 + size + (size & 1)
        return "an unreadable chunk" if data[i:end].strip(b"\0") else ""
    found = chunks(12, end, WEBP_CHUNKS)
    return found or ("data after the end of the image" if data[end:].strip(b"\0") else "")


SVG_NS, XLINK_NS, XML_NS = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink", "http://www.w3.org/XML/1998/namespace"
# A picture embedded in an SVG as a data: URI is checked like the same file in site/.
DATA_IMAGES = {"png": png_metadata, "jpeg": jpeg_metadata, "jpg": jpeg_metadata, "gif": gif_metadata,
               "webp": webp_metadata, "x-icon": ico_metadata, "vnd.microsoft.icon": ico_metadata}


def svg_ref(value, name, depth):
    """Why a reference inside an SVG (an href, a CSS url()) may not be published, or "". Only a
    fragment of the same file (#id) or an embedded picture (data:image/...) that passes its own check."""
    value = value.strip()
    if value.startswith("#"):
        return ""
    m = re.match(r"(?is)data:image/([\w.+-]+)((?:;[^,;]*)*?)(;base64)?,(.*)$", value)
    if not m:
        return f"a reference to {value[:40]!r}"
    kind, payload = m.group(1).lower(), m.group(4)
    try:
        data = (base64.b64decode(re.sub(r"\s+", "", payload), validate=True) if m.group(3)
                else urllib.parse.unquote_to_bytes(payload))
    except ValueError:
        return f"an embedded image/{kind} that cannot be read"
    inner = f"{name} (embedded image/{kind})"
    if kind == "svg+xml":
        found = svg_metadata(data, inner, depth + 1) if depth < 2 else "SVGs nested too deep"
    elif kind in DATA_IMAGES:
        found = DATA_IMAGES[kind](data, inner)
    else:
        return f"an embedded image/{kind}, which trazos cannot check"
    return f"an embedded image/{kind} with {found}" if found else ""


def svg_metadata(data, name, depth=0):
    """What an SVG carries besides its drawing ("" for nothing): metadata, comments, a non-empty
    <title> or <desc> (they can name someone), scripts and event handlers, references outside the
    file, <foreignObject>, and anything from another namespace (Inkscape, Sodipodi, Illustrator,
    RDF...: an editor's file names and settings). A DOCTYPE or ENTITY is refused before parsing,
    so no entity is ever expanded."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        fail(f"{name}: not a UTF-8 SVG")
    if re.search(r"<!\s*(DOCTYPE|ENTITY)", text, re.I):
        return "a DOCTYPE or ENTITY declaration"
    if "<!--" in text:
        return "a comment"
    if re.search(r"<\?(?!xml[\s?])", text):
        return "a processing instruction"
    try:
        root = ET.fromstring(text)
    except ET.ParseError as err:
        fail(f"{name}: not a readable SVG ({err})")
    if root.tag != f"{{{SVG_NS}}}svg":
        fail(f"{name}: not an SVG")
    split = lambda tag: tag[1:].split("}", 1) if tag.startswith("{") else ("", tag)
    for el in root.iter():
        ns, tag = split(el.tag)
        if ns != SVG_NS:
            return f"a <{tag}> element from {ns or 'no namespace'}"
        if tag in ("metadata", "script", "foreignObject"):
            return f"a <{tag}> element"
        if tag in ("title", "desc") and ((el.text or "").strip() or len(el)):
            return f"a <{tag}> with text"
        if tag == "style":
            css = el.text or ""
            if "@import" in css:
                return "a CSS @import"
            for ref in re.findall(r"url\(\s*['\"]?([^'\")]*)", css):
                found = svg_ref(ref, name, depth)
                if found:
                    return found
        for key, value in el.attrib.items():
            ans, attr = split(key)
            if ans not in ("", XLINK_NS, XML_NS):
                return f"a {attr!r} attribute from {ans}"
            if attr.lower().startswith("on"):
                return f"an event handler ({attr})"
            refs = [value] if attr == "href" else re.findall(r"url\(\s*['\"]?([^'\")]*)", value)
            if re.match(r"\s*javascript:", value, re.I):
                refs.append(value)
            for ref in refs:
                found = svg_ref(ref, name, depth)
                if found:
                    return found
    return ""


# Every file in site/ is either checked (pictures) or text you can read before publishing it. Any
# other kind (a font, a PDF, a HEIC...) is refused: trazos cannot tell what it carries.
SITE_CHECKS = {".jpg": jpeg_metadata, ".jpeg": jpeg_metadata, ".png": png_metadata, ".ico": ico_metadata,
               ".gif": gif_metadata, ".webp": webp_metadata, ".svg": svg_metadata}
SITE_TEXT = (".html", ".htm", ".css", ".js", ".mjs", ".json", ".txt", ".xml", ".webmanifest", "")


def site_file_problem(f):
    """Why a file in site/ may not be published ("" when it may)."""
    ext, data = f.suffix.lower(), f.read_bytes()
    if ext in SITE_CHECKS:
        found = SITE_CHECKS[ext](data, f.name)
        return f"still carries metadata ({found}); save it again without it" if found else ""
    if ext not in SITE_TEXT:
        return (f"trazos does not publish {ext} files: it cannot check what they carry (pictures may be "
                f"{', '.join(SITE_CHECKS)}; text files {', '.join(x for x in SITE_TEXT if x)} or no extension)")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return "not UTF-8 text, as its name says (pictures go in a picture format trazos checks)"
    return "not text, as its name says (it holds NUL bytes)" if b"\0" in data else ""


def jpeg_size(img):
    """(width, height) from a JPEG's frame header, or None."""
    data = img.read_bytes()
    i = 2
    while i + 9 <= len(data) and data[i] == 0xFF:
        marker = data[i + 1]
        if marker in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
        if marker == 0xDA:
            return None
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def sidecar(path):
    """The sidecar as written: (front matter as strings, story text). No edits applied."""
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        fail(f"{path.name}: missing front matter")
    meta = {}
    for line in m.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip().strip('"')
        if key not in FIELDS:
            fail(f"{path.name}: unknown field {key!r}")
        meta[key] = value
    return meta, m.group(2)


def check_frame(name, f):
    """`frame` in an edit: how the admin framed the image (quarter turns, zoom, centre, optional w/h crop).
    Only the admin reads it back; the published JPEGs are already the framed result."""
    ok = (isinstance(f, dict) and set(f) <= {"rotate", "zoom", "x", "y", "w", "h"}
          and f.get("rotate", 0) in (0, 90, 180, 270)
          and all(isinstance(f.get(k, 0.5), (int, float)) for k in ("zoom", "x", "y"))
          and 1 <= f.get("zoom", 1) <= 8 and all(0 <= f.get(k, 0.5) <= 1 for k in ("x", "y"))
          and all(isinstance(f[k], (int, float)) and 0.1 <= f[k] <= 1 for k in ("w", "h") if k in f))
    if not ok:
        fail(f"{name}: frame must be {{rotate: 0|90|180|270, zoom: 1-8, x: 0-1, y: 0-1, w?: 0.1-1, h?: 0.1-1}}")


def parse(path, pieces_dir):
    meta, body = sidecar(path)
    # Hand edits (the /admin/ page) win over the ingested sidecar, which a re-ingest rewrites.
    edits = pieces_dir.parent / "edits" / f"{path.stem}.json"
    edited = {}
    if edits.exists():
        try:
            edited = json.loads(edits.read_text(encoding="utf-8"))
        except ValueError as err:
            fail(f"{edits.name}: not valid JSON ({err})")
        if not isinstance(edited, dict):
            fail(f"{edits.name}: must be a JSON object of fields")
        for key, value in edited.items():
            if key == "frame":
                check_frame(edits.name, value)  # the admin's image edit: already baked into the JPEGs
                continue
            if key not in FIELDS + ("story",) or key in ("id", "order"):
                fail(f"{edits.name}: unknown field {key!r}")
            # The admin writes text. A number (year, month, age) or true/false (favourite...) written
            # by hand has always worked; anything else (a list, null) would be published as its Python repr.
            ok = (isinstance(value, str) or key in EDIT_NUMBERS and type(value) is int
                  or key in EDIT_FLAGS and type(value) is bool)
            if not ok:
                fail(f"{edits.name}: {key} must be text, not {json.dumps(value)[:40]}")
            if key == "story":
                body = value
            else:
                meta[key] = str(value)
    for key in ("id", "year"):
        if not meta.get(key):
            fail(f"{path.name}: {key} is required")
    if meta["id"] != path.stem or not ID_RE.match(meta["id"]):
        fail(f"{path.name}: id {meta['id']!r} must match the file name and look like 2026-001")
    for suffix in (".jpg", "-thumb.jpg"):
        img = pieces_dir / f"{path.stem}{suffix}"
        if not img.exists():
            fail(f"{path.name}: {img.name} is missing")
        found = has_metadata(img)
        if found:
            fail(f"{img.name}: still carries metadata ({found}); make it again with tools/ingest.py or tools/prepare.sh")
    # The image's address carries a fingerprint of its bytes (`img/<id>.jpg?v=…`): Pages serves images
    # with max-age=600 under the same name, so a reframed or reprocessed image would stay stale in a
    # browser for up to 10 minutes; a new fingerprint is a new address and shows at once.
    files = [pieces_dir / f"{path.stem}{x}" for x in (".jpg", "-thumb.jpg", ".mp4")]
    meta["v"] = hashlib.sha1(b"".join(f.read_bytes() for f in files if f.exists())).hexdigest()[:10]
    meta["video"] = meta.get("video", "").lower() in ("yes", "sí", "si", "true")
    if meta["video"]:
        mp4 = pieces_dir / f"{path.stem}.mp4"
        if not mp4.exists():
            fail(f"{path.name}: video: yes but {mp4.name} is missing")
        found = video_has_metadata(mp4)
        if found:
            fail(f"{mp4.name}: still carries metadata ({found}); make it again with tools/ingest.py")
    if not re.fullmatch(r"[0-9]{4}", str(meta["year"])):
        fail(f"{edits.name if 'year' in edited else path.name}: year {meta['year']!r} must be four digits, like 2026")
    meta["year"] = int(meta["year"])
    if meta.get("age"):
        m_age = AGE_RE.match(meta["age"])
        if not m_age:
            fail(f"{path.name}: age must be a whole number or a range like 3-4")
        lo, hi = int(m_age.group(1)), int(m_age.group(2) or m_age.group(1))
        meta["age"] = str(lo) if lo == hi else f"{lo}–{hi}"
        meta["age_span"] = list(range(lo, hi + 1))
    # The month is never shown: it only orders a year from December back to January.
    if meta.get("month"):
        if not meta["month"].isdigit() or not 1 <= int(meta["month"]) <= 12:
            fail(f"{path.name}: month must be a number from 1 to 12")
        meta["month"] = int(meta["month"])
    else:
        meta["month"] = None
    if meta.get("order") and not meta["order"].isdigit():
        fail(f"{path.name}: order must be a whole number")
    meta["order"] = int(meta.get("order") or 0)
    meta["tags"] = [t.strip().lower() for t in meta.get("tags", "").split(",") if t.strip()]
    # `artists`: who made this piece when it is not (only) the site's artist, comma separated.
    meta["artists"] = [a.strip() for a in meta.get("artists", "").split(",") if a.strip()]
    meta["favourite"] = meta.get("favourite", "").lower() in ("yes", "sí", "si", "true")
    # `hidden: yes` takes a piece off the site (pages, images and the admin's public data.json)
    # without deleting it: it stays in the repo, and the admin lists it from there to bring it back.
    meta["hidden"] = meta.get("hidden", "").lower() in ("yes", "sí", "si", "true")
    meta["story"] = [p.strip() for p in body.strip().split("\n\n") if p.strip()]
    return meta


def media(site, p, label, lang=""):
    """The piece itself: its image, or its video with the image as poster.

    Videos are silent, so they start on their own and loop, like a GIF: the page has no
    JavaScript (CSP script-src 'none'), and with preload="none" a click or tap on the picture
    did nothing, only the small play button worked. Muted autoplay is allowed everywhere.
    Someone who asked their system for reduced motion gets a second copy instead, which only
    plays when they press play: without a script, style.css picks one by that setting.
    Grids still load only the poster; the video loads on its own page."""
    src, v = f'../{site.base}img/{e(p["id"])}', f'?v={p["v"]}'
    if p.get("video"):
        same = f'muted playsinline poster="{src}.jpg{v}" aria-label="{e(label)}"{lang}><source src="{src}.mp4{v}" type="video/mp4"></video>'
        return (f'<video class="moving" controls autoplay loop preload="auto" {same}'
                f'<video class="still" controls preload="metadata" {same}')
    size = jpeg_size(site.pieces_dir / f"{p['id']}.jpg")
    wh = f' width="{size[0]}" height="{size[1]}"' if size else ""
    return f'<img src="{src}.jpg{v}"{wh} alt="{e(label)}"{lang}>'


def slug(t):
    return re.sub(r"[^\w-]+", "-", t, flags=re.U).strip("-")


def tag_slugs(tags):
    """Each tag's page name. Two tags can make the same slug ("gato azul", "gato-azul") or none
    ("!!"): those get a numbered one ("gato-azul-2", "tag"), the tag written exactly as its
    slug keeping the plain name. A slug only one tag makes keeps its address."""
    groups = {}
    for x in tags:
        groups.setdefault(slug(x), []).append(x)
    out = {xs[0]: s for s, xs in groups.items() if s and len(xs) == 1}
    used = set(out.values())
    for s, xs in sorted(groups.items()):
        if s and len(xs) == 1:
            continue
        for x in sorted(xs, key=lambda x: (x != s, x)):
            name, n = s or "tag", 1
            while name in used:
                n += 1
                name = f"{s or 'tag'}-{n}"
            out[x] = name
            used.add(name)
    return out


def e(s):
    return html.escape(str(s), quote=True)


class Site:
    def __init__(self, cfg, lang, pieces_dir):
        self.cfg, self.lang, self.pieces_dir = cfg, lang, pieces_dir
        self.t = STRINGS[lang]
        self.primary = lang == cfg["lang"]
        # Pages of another language live under /<lang>/ and share the root's images and style.
        self.sub = "" if self.primary else f"{lang}/"
        self.base = "" if self.primary else "../"
        if self.primary:
            self.title = cfg["title"]
        else:
            self.title = cfg.get(f"title_{lang}") or self.t["default_title"].format(artist=cfg["artist"])
        # Titles, stories and tags are shown as written, in the site's language: marked so on the
        # other languages' pages, so a screen reader reads them with the right voice.
        self.written = "" if lang == cfg["lang"] else f' lang="{e(cfg["lang"])}"'

    def href(self, lang, path, up):
        """Relative link from the current page to `path` in `lang`."""
        root = up + self.base
        return root + ("" if lang == self.cfg["lang"] else f"{lang}/") + path

    def preview(self, title, path, piece, desc):
        """Open Graph tags: what WhatsApp, Telegram and the like draw when the link is shared."""
        cfg, t = self.cfg, self.t
        tags = [("og:type", "article" if path.startswith("piece/") else "website"), ("og:title", title),
                ("og:site_name", self.title), ("og:locale", t["locale"])]
        tags += [("og:locale:alternate", STRINGS[l]["locale"]) for l in cfg["languages"] if l != self.lang]
        if desc:
            tags.append(("og:description", desc))
        card = "summary"
        if cfg.get("url"):
            page = "" if path == "index.html" else path
            tags.append(("og:url", f"{cfg['url']}/{self.sub}{page}"))
            # The archive's own pages show a made-for-sharing card when the site has one
            # (tools/share-card.py): a bare drawing there reads as a link to an image.
            share = next((f for f in (f"share-{self.lang}.jpg", "share.jpg")
                          if (self.pieces_dir.parent / "site" / f).is_file()), None)
            if share and not path.startswith("piece/"):
                img = self.pieces_dir.parent / "site" / share
                tags.append(("og:image", f"{cfg['url']}/{share}"))
                size = jpeg_size(img)
                if size:
                    tags += [("og:image:width", str(size[0])), ("og:image:height", str(size[1]))]
                tags.append(("og:image:alt", self.title))
                card = "summary_large_image"
            elif piece:
                img = self.pieces_dir / f"{piece['id']}.jpg"
                if img.stat().st_size > PREVIEW_MAX_BYTES:
                    img = self.pieces_dir / f"{piece['id']}-thumb.jpg"
                tags.append(("og:image", f"{cfg['url']}/img/{img.name}?v={piece['v']}"))
                size = jpeg_size(img)
                if size:
                    tags += [("og:image:width", str(size[0])), ("og:image:height", str(size[1]))]
                tags.append(("og:image:alt", piece.get("title") or t["untitled"]))
                card = "summary_large_image"
        out = "".join(f'<meta property="{k}" content="{e(v)}">\n' for k, v in tags)
        out += f'<meta name="twitter:card" content="{card}">\n'
        if desc:
            out += f'<meta name="description" content="{e(desc)}">\n'
        if cfg.get("url") and len(cfg["languages"]) > 1:
            for l in cfg["languages"]:
                sub = "" if l == cfg["lang"] else f"{l}/"
                page = "" if path == "index.html" else path
                out += f'<link rel="alternate" hreflang="{l}" href="{e(cfg["url"])}/{sub}{e(page)}">\n'
        return out

    def technique(self, value):
        """A piece's techniques ("ceras, pegatinas"), each stock one in this page's language: the stock
        lists are aligned by position, so "ceras" on an English page reads "crayons". A technique of
        the site's own stays as written."""
        stock, mine = STRINGS[self.cfg["lang"]]["techniques"], self.t["techniques"]
        index = {x.casefold(): i for i, x in enumerate(stock)}
        return ", ".join(mine[index[x.casefold()]] if x.casefold() in index else x
                         for x in split_techniques(value))

    def age(self, n):
        """'5' -> '5 años' / 'age 5'; '3–4' -> '3–4 años' / 'ages 3–4'."""
        if not str(n).isdigit():
            return self.t["ages_many"].format(list=n)
        n = int(n)
        return self.t["age_one" if n == 1 else "age_many"].format(n=n)

    def ages(self, ages):
        """[5] -> '5 años' / 'age 5'; [5, 6] -> '5 y 6 años' / 'ages 5 and 6'."""
        if len(ages) == 1:
            return self.age(ages[0])
        joined = ", ".join(map(str, ages[:-1])) + self.t["and"] + str(ages[-1])
        return self.t["ages_many"].format(list=joined)

    def page(self, title, body, path, piece=None, desc=""):
        depth = path.count("/")
        up = "../" * depth
        res = up + self.base
        t = self.t
        robots = ('<meta name="robots" content="noindex, nofollow, noarchive, nosnippet, noimageindex, noai, noimageai">\n'
                  '<meta name="tdm-reservation" content="1">\n'
                  if self.cfg["protect"] else "")
        custom = self.cfg.get("rights") if self.primary else self.cfg.get(f"rights_{self.lang}")
        rights = custom or (t["rights"].format(artist=self.cfg["artist"]) if self.cfg["protect"] else "")
        enter = f' <a class="enter" href="{res}admin/">{t["enter"]}</a>' if self.cfg.get("admin") else ""
        # Every visitor picks the language here: the current one marked, the others as links.
        switch = "".join(f'<b class="lang" aria-current="true">{STRINGS[l]["lang_name"]}</b>' if l == self.lang else
                         f'<a class="lang" lang="{l}" hreflang="{l}" href="{e(self.href(l, path, up))}">'
                         f'{STRINGS[l]["lang_name"]}</a>' for l in self.cfg["languages"])
        switch = f'<span class="langs" role="group" aria-label="{t["language"]}">{switch}</span>' if len(self.cfg["languages"]) > 1 else ""
        made = (f' {t["made_with"]} <a class="made" href="https://jirulabs.com/trazos/">trazos</a>, '
                f'{t["by_jiru"]} <a class="made" href="https://jirulabs.com/">Jiru Labs</a>.'
                f' <a class="gh" href="https://github.com/jiru-labs/trazos" title="{t["source"]}" aria-label="{t["source"]}">{GITHUB_MARK}</a>')
        footer = f'<footer><p>{e(rights)}{made}{enter}</p></footer>\n'
        return f"""<!doctype html>
<html lang="{e(self.lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{robots}{self.preview(title, path, piece, desc)}<meta http-equiv="Content-Security-Policy" content="default-src 'self'; img-src 'self'; style-src 'self'; script-src 'none'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<meta name="generator" content="trazos">
<title>{e(title)}</title>
<link rel="icon" href="{res}favicon.svg" type="image/svg+xml">
<link rel="icon" href="{res}favicon.ico" sizes="32x32">
<link rel="apple-touch-icon" href="{res}apple-touch-icon.png">
<link rel="stylesheet" href="{res}style.css">
</head>
<body>
<a class="skip" href="#main">{t['skip']}</a>
<header>
<a class="home" href="{up}index.html">{e(self.title)}</a>
<nav><a href="{up}index.html">{t['by_year']}</a><a href="{up}{TAGS_PAGE}">{t['tags']}</a><a href="{up}{FAVS_PAGE}">{t['favourites']}</a>{switch}</nav>
</header>
<main id="main">
{body}
</main>
{footer}</body>
</html>
"""

    def grid(self, items, depth=0):
        up = "../" * depth
        res = up + self.base
        cards = []
        for p in items:
            label = p.get("title") or self.t["untitled"]
            # alt="": the caption under the picture already names the link.
            cards.append(
                f'<a class="card{" video" if p.get("video") else ""}" href="{up}piece/{e(p["id"])}.html">'
                f'<img src="{res}img/{e(p["id"])}-thumb.jpg?v={p["v"]}" alt="" loading="lazy">'
                f'<span{self.written if p.get("title") else ""}>{e(label)}</span></a>'
            )
        return '<div class="grid">' + "".join(cards) + "</div>"


# The page icon: a sheet of drawing paper with one crayon stroke, in the palette of style.css.
# A content folder can bring its own (site/favicon.svg, site/favicon.ico,
# site/apple-touch-icon.png): site/ is copied last and replaces these.
PAPER, CRAYON, EDGE = (0xFA, 0xF6, 0xEE), (0xC2, 0x46, 0x2A), (0xE8, 0xE0, 0xD2)
ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
<style>.p{fill:#faf6ee;stroke:#e8e0d2}.s{stroke:#c2462a}
@media (prefers-color-scheme: dark){.p{fill:#26231f;stroke:#3a352f}.s{stroke:#f07a5a}}</style>
<rect class="p" x="2" y="2" width="60" height="60" rx="14" stroke-width="2"/>
<path class="s" d="M14 38 C22 18, 30 18, 32 32 S42 46, 50 26" fill="none" stroke-width="8" stroke-linecap="round"/>
</svg>
"""


def icon_png(size):
    """The same icon as a PNG, drawn with the standard library (supersampled)."""
    pts = []  # the stroke as a polyline, in 0..64 units, sampled from the SVG's two curves
    def bez(p0, p1, p2, p3, n=24):
        for i in range(n + 1):
            t = i / n
            pts.append(tuple((1-t)**3*a + 3*(1-t)**2*t*b + 3*(1-t)*t**2*c + t**3*d for a, b, c, d in zip(p0, p1, p2, p3)))
    bez((14, 38), (22, 18), (30, 18), (32, 32))
    bez((32, 32), (34, 46), (42, 46), (50, 26))
    segs = list(zip(pts, pts[1:]))
    def dist(x, y):
        best = 1e9
        for (ax, ay), (bx, by) in segs:
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy or 1)))
            best = min(best, (x - ax - t * dx) ** 2 + (y - ay - t * dy) ** 2)
        return best
    def inside(x, y, inset=2.0, r=14.0):
        cx, cy = min(max(x, inset + r), 64 - inset - r), min(max(y, inset + r), 64 - inset - r)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r and inset <= x <= 64 - inset and inset <= y <= 64 - inset
    k, rows = (4 if size <= 64 else 2), []
    for py in range(size):
        row = bytearray(b"\0")
        for px in range(size):
            acc = [0, 0, 0, 0]
            for sy in range(k):
                for sx in range(k):
                    x, y = (px + (sx + .5) / k) * 64 / size, (py + (sy + .5) / k) * 64 / size
                    if not inside(x, y, 1.0, 15.0):
                        continue
                    c = EDGE if not inside(x, y) else (CRAYON if dist(x, y) <= 16 else PAPER)
                    acc[0] += c[0]; acc[1] += c[1]; acc[2] += c[2]; acc[3] += 255
            n = k * k
            a = acc[3] // n
            row += bytes((acc[0] * 255 // acc[3] if acc[3] else 0, acc[1] * 255 // acc[3] if acc[3] else 0,
                          acc[2] * 255 // acc[3] if acc[3] else 0, a))
        rows.append(bytes(row))
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows), 9)) + chunk(b"IEND", b""))


def icons(out):
    (out / "favicon.svg").write_text(ICON_SVG)
    png = icon_png(32)
    # An .ico that simply wraps the 32 px PNG (supported everywhere since Windows Vista).
    (out / "favicon.ico").write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 32, 32, 0, 0, 1, 32, len(png), 22) + png)
    (out / "apple-touch-icon.png").write_bytes(icon_png(180))


def refuse_ai(out):
    """`protect = false`: search engines may index the site, AI crawlers still may not."""
    named = "".join(f"User-agent: {b}\nDisallow: /\n\n" for b in AI_BOTS)
    (out / "robots.txt").write_text(named + "User-agent: *\nAllow: /\n")


def protect(out):
    """Every machine-readable 'no' there is. Polite bots obey; the rest meet the legal reservation."""
    named = "".join(f"User-agent: {b}\nDisallow: /\n\n" for b in BLOCKED_BOTS)
    preview = "".join(f"User-agent: {b}\n" for b in PREVIEW_BOTS) + "Allow: /\n\n"
    (out / "robots.txt").write_text(named + preview + "User-agent: *\nDisallow: /\n")
    # Spawning's ai.txt, read by image dataset tools (img2dataset honours it).
    (out / "ai.txt").write_text("User-Agent: *\nDisallow: /\nDisallow: *\n")
    # W3C TDMRep: the machine-readable form of the EU text-and-data-mining opt-out.
    (out / ".well-known").mkdir(exist_ok=True)
    (out / ".well-known" / "tdmrep.json").write_text('[{"location": "/*", "tdm-reservation": 1}]\n')


def split_techniques(value):
    """A piece can have several techniques, comma separated in its one `technique` field."""
    return [x.strip() for x in str(value or "").split(",") if x.strip()]


def techniques(cfg, pieces):
    """The admin's technique pick-list: `techniques` (or the stock list), then any other technique a
    piece already has, so choosing from the list never loses what is written."""
    names, seen = [], set()
    for x in (cfg.get("techniques") or STRINGS[cfg["lang"]]["techniques"]) + sorted(
            x for p in pieces for x in split_techniques(p.get("technique"))):
        x = x.strip()
        if x and x.casefold() not in seen:
            seen.add(x.casefold())
            names.append(x)
    return names


def admin_page(root, out, cfg, pieces):
    """/admin/: a static login page. The browser does the rest against the GitHub API: the token is
    stored encrypted with the admin password (admin-key.json), so there is no server at all."""
    d = out / "admin"
    d.mkdir()
    shutil.copy(ASSETS / "admin.js", d / "admin.js")
    shutil.copy(ASSETS / "admin.css", d / "admin.css")
    key = root / "admin-key.json"
    if key.exists():
        shutil.copy(key, d / "key.json")
    raw = tomllib.loads((root / "trazos.toml").read_text(encoding="utf-8"))
    # data.json is public, like every file of the site: it holds only what the pages already show,
    # in the timeline's order. The sidecar as written (before the admin's edits), the month and
    # `admin_committer` are read by the admin through the GitHub API, after logging in.
    items = [{"id": p["id"], "v": p["v"], "year": p["year"], "title": p.get("title", ""),
              "technique": p.get("technique", "")} for p in newest_first(pieces)]
    data = {"repo": cfg["admin"], "deploy": cfg.get("admin_deploy", ""), "sync": cfg.get("admin_sync") is True,
            "lang": cfg["lang"],
            "settings": {k: raw.get(k) for k in ("title", "artist", "lang", "rights", "protect") if k in raw},
            "techniques": techniques(cfg, pieces), "default_techniques": STRINGS[cfg["lang"]]["techniques"],
            "pieces": items}
    (d / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (d / "index.html").write_text(f"""<!doctype html>
<html lang="{e(cfg['lang'])}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self' https://api.github.com; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>admin · {e(cfg['title'])}</title>
<link rel="icon" href="../favicon.svg" type="image/svg+xml">
<link rel="icon" href="../favicon.ico" sizes="32x32">
<link rel="stylesheet" href="../style.css">
<link rel="stylesheet" href="admin.css">
</head>
<body class="admin">
<header><a class="home" href="../index.html">{e(cfg['title'])}</a><nav id="nav"></nav></header>
<main id="app"><noscript>JavaScript</noscript></main>
<script src="admin.js"></script>
</body>
</html>
""", encoding="utf-8")


def summary(site, pieces):
    """The archive's one-line description: `description_<lang>` / `description` in trazos.toml, or
    what and how much, with the years it spans."""
    cfg = site.cfg
    own = cfg.get(f"description_{site.lang}") or (cfg.get("description") if site.primary else None)
    if own or not pieces:
        return own or ""
    years = sorted({p["year"] for p in pieces})
    key = "summary" if years[0] != years[-1] else "summary_one"
    return site.t[key].format(artist=cfg["artist"], n=len(pieces), first=years[0], last=years[-1])


def newest_first(pieces):
    """The timeline's order: newest year first, and inside a year December back to January,
    undated months last."""
    return sorted(pieces, key=lambda p: (-p["year"], p["month"] is None, -(p["month"] or 0), -p["order"], p["id"]))


def write_language(site, pieces, out):
    """Every public page in one language; returns the tags."""
    t = site.t
    d = out / site.sub
    for sub in ("piece", "tag"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    write = lambda rel, html_: (d / rel).write_text(html_, encoding="utf-8")
    # The picture a shared link to the archive shows: `cover = "<id>"` in trazos.toml, else the
    # newest favourite, else the newest piece.
    favs_all = [p for p in pieces if p["favourite"]]
    cover = next((p for p in pieces if p["id"] == site.cfg.get("cover")), None)
    if site.cfg.get("cover") and not cover and site.primary:
        print(f"trazos: cover {site.cfg['cover']!r} is not a visible piece; using the default", file=sys.stderr)
    cover = cover or ((favs_all or pieces)[-1] if pieces else None)

    # Timeline, newest year first
    if pieces:
        parts = []
        for year in sorted({p["year"] for p in pieces}, reverse=True):
            items = newest_first(p for p in pieces if p["year"] == year)
            ages = sorted({a for p in items for a in p.get("age_span", [])})
            sub = f" <small>({e(site.ages(ages))})</small>" if ages else ""
            parts.append(f'<section><h2 id="y{year}">{year}{sub}</h2>{site.grid(items)}</section>')
        # One plain line on what the site is: `about` / `about_<lang>` in trazos.toml, "" for none.
        about = site.cfg.get("about") if site.primary else site.cfg.get(f"about_{site.lang}")
        if about is None:
            about = t["about"].format(artist=site.cfg["artist"])
        body = (f'<p class="about">{e(about)}</p>\n' if about else "") + "\n".join(parts)
    else:
        body = f'<p class="empty">{t["empty"]}</p>'
    # The header already shows the title; the page's one heading is for screen readers and outlines.
    body = f'<h1 class="visually-hidden">{e(site.title)}</h1>\n{body}'
    write("index.html", site.page(site.title, body, "index.html", cover, summary(site, pieces)))

    tags = sorted({x for p in pieces for x in p["tags"]})
    slugs = tag_slugs(tags)
    w = site.written
    for p in pieces:
        label = p.get("title") or t["untitled"]
        names = p["artists"]
        by = t["by"].format(names=", ".join(names[:-1]) + t["and"] + names[-1] if len(names) > 1 else names[0]) if names else ""
        facts = " · ".join(x for x in (by, str(p["year"]), site.age(p["age"]) if p.get("age") else "",
                                       site.technique(p.get("technique"))) if x)
        tag_links = "".join(f'<a href="../tag/{e(slugs[x])}.html"{w}>{e(x)}</a>' for x in p["tags"])
        story = "".join(f"<p{w}>{e(s)}</p>" for s in p["story"])
        titled = w if p.get("title") else ""
        body = (
            f'<article class="piece">{media(site, p, label, titled)}'
            f"<h1{titled}>{e(label)}{' ★' if p['favourite'] else ''}</h1><p class=\"facts\">{e(facts)}</p>"
            f"{story}<p class=\"tags\">{tag_links}</p></article>"
        )
        write(f"piece/{p['id']}.html", site.page(label, body, f"piece/{p['id']}.html", p, facts))

    for x in tags:
        items = [p for p in pieces if x in p["tags"]]
        write(f"tag/{slugs[x]}.html", site.page(x, f"<h1{w}>{e(x)}</h1>{site.grid(items, 1)}", f"tag/{slugs[x]}.html", items[-1]))
    links = "".join(
        f'<a href="tag/{e(slugs[x])}.html"{w}>{e(x)} <small>{sum(x in p["tags"] for p in pieces)}</small></a>'
        for x in tags) or f'<span class="empty">{t["no_tags"]}</span>'
    write(TAGS_PAGE, site.page(t["tags"], f'<h1>{t["tags"]}</h1><p class="tags">{links}</p>', TAGS_PAGE, cover))

    favs = [p for p in pieces if p["favourite"]]
    body = site.grid(favs) if favs else f'<p class="empty">{t["no_favs"]}</p>'
    write(FAVS_PAGE, site.page(t["favourites"], f'<h1>{t["favourites"]}</h1>{body}', FAVS_PAGE, favs[-1] if favs else cover))

    return tags


def build(root):
    root = root.resolve()
    cfg = load_config(root)
    pieces_dir, out = root / "pieces", root / "public"
    pieces = sorted((parse(p, pieces_dir) for p in pieces_dir.glob("*.md")), key=lambda p: (p["year"], p["order"], p["id"]))
    pieces = [p for p in pieces if not p["hidden"]]
    extra = root / "site"
    for f in sorted(extra.rglob("*")) if extra.is_dir() else ():
        found = f.is_file() and site_file_problem(f)
        if found:
            fail(f"site/{f.relative_to(extra).as_posix()}: {found}")

    if out.exists():
        shutil.rmtree(out)
    for d in ("piece", "tag", "img"):
        (out / d).mkdir(parents=True)
    shutil.copy(ASSETS / "style.css", out / "style.css")
    (out / ".nojekyll").write_text("")
    icons(out)
    if cfg["protect"]:
        protect(out)
    else:
        refuse_ai(out)
    for p in pieces:
        for suffix in (".jpg", "-thumb.jpg") + ((".mp4",) if p["video"] else ()):
            shutil.copy(pieces_dir / f"{p['id']}{suffix}", out / "img" / f"{p['id']}{suffix}")
    if extra.is_dir():
        shutil.copytree(extra, out, dirs_exist_ok=True)

    for lang in cfg["languages"]:
        tags = write_language(Site(cfg, lang, pieces_dir), pieces, out)

    if cfg.get("admin"):
        admin_page(root, out, cfg, pieces)

    # The untouched original of an image framed in the admin (pieces/<id>-master*.jpg) stays in the
    # private content: what was zoomed out of the picture must not be published by any route.
    leaked = [f.relative_to(out) for f in out.rglob("*-master*")]
    if leaked:
        fail(f"an image original would be published: {', '.join(map(str, leaked))}")
    print(f"trazos: built {len(pieces)} pieces, {len(tags)} tags -> {out}")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd())
