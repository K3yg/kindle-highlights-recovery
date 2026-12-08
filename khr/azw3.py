"""Read AZW3 (KF8) and MOBI books and turn annotation positions into text.

For these formats a Kindle annotation position is a byte offset into the
book's HTML. In a KF8 book the HTML isn't stored in reading order: each file
is split into a skeleton and fragments that are stored one after the other
and put back together with the SKEL and FRAG indexes. The Kindle counts
positions in the reassembled HTML, so we rebuild it the same way.

Only DRM-free books with no compression or PalmDOC compression are supported,
which covers what calibre and most converters produce.
"""
from __future__ import annotations

import html as html_lib
import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .book import Book, BookDRMError, BookError, TocEntry, clean_title, title_from_filename

NO_INDEX = 0xFFFFFFFF


def is_mobi(path: str | Path) -> bool:
    try:
        with open(path, "rb") as f:
            head = f.read(68)
    except OSError:
        return False
    return head[60:68] in (b"BOOKMOBI", b"TEXtREAd")


# --------------------------------------------------------------------------
# container


def _u32(b: bytes, o: int) -> int:
    return struct.unpack_from(">I", b, o)[0]


def _records(data: bytes) -> list[bytes]:
    n = struct.unpack_from(">H", data, 76)[0]
    offs = [_u32(data, 78 + 8 * i) for i in range(n)] + [len(data)]
    return [data[offs[i]:offs[i + 1]] for i in range(n)]


def _exth(r0: bytes) -> dict[int, list[bytes]]:
    out: dict[int, list[bytes]] = {}
    if len(r0) < 24 or r0[16:20] != b"MOBI":
        return out
    hl = _u32(r0, 20)
    if not _u32(r0, 0x80) & 0x40:                  # no EXTH block
        return out
    ex = r0[16 + hl:]
    if ex[:4] != b"EXTH":
        return out
    p = 12
    for _ in range(_u32(ex, 8)):
        if p + 8 > len(ex):
            break
        tag, ln = struct.unpack_from(">II", ex, p)
        if ln < 8:
            break
        out.setdefault(tag, []).append(ex[p + 8:p + ln])
        p += ln
    return out


def palmdoc_decompress(data: bytes) -> bytes:
    out = bytearray()
    i, n = 0, len(data)
    while i < n:
        c = data[i]
        i += 1
        if c == 0 or 9 <= c <= 0x7F:
            out.append(c)
        elif c <= 8:
            out += data[i:i + c]
            i += c
        elif c >= 0xC0:
            out += b" " + bytes([c ^ 0x80])
        else:
            if i >= n:
                break
            c = (c << 8) | data[i]
            i += 1
            dist, length = (c >> 3) & 0x7FF, (c & 7) + 3
            if dist == 0 or dist > len(out):
                continue
            for _ in range(length):
                out.append(out[-dist])
    return bytes(out)


def strip_trailing(rec: bytes, flags: int) -> bytes:
    """Drop the extra data some MOBI writers append to each text record."""
    for bit in range(15, 0, -1):
        if not flags & (1 << bit):
            continue
        size, shift = 0, 0
        for k in range(1, min(5, len(rec) + 1)):
            c = rec[-k]
            size |= (c & 0x7F) << shift
            shift += 7
            if c & 0x80:
                break
        if size:
            rec = rec[:-size]
    if flags & 1 and rec:
        rec = rec[:-((rec[-1] & 3) + 1)]
    return rec


# --------------------------------------------------------------------------
# INDX tables (only what the SKEL and FRAG indexes need)


def _fwd_varint(b: bytes, p: int) -> tuple[int, int]:
    v = 0
    while True:
        c = b[p]
        p += 1
        v = (v << 7) | (c & 0x7F)
        if c & 0x80:
            return v, p


def read_index(recs: list[bytes], first: int) -> list[tuple[bytes, dict[int, list[int]]]]:
    head = recs[first]
    if head[:4] != b"INDX":
        raise BookError("Broken book index")
    tagx = head[_u32(head, 4):]
    if tagx[:4] != b"TAGX":
        raise BookError("Broken book index")
    tl, cbc = _u32(tagx, 4), _u32(tagx, 8)
    tags = [tuple(tagx[i:i + 4]) for i in range(12, tl, 4)]
    entries = []
    for r in range(first + 1, first + 1 + _u32(head, 24)):
        b = recs[r]
        idxt, count = _u32(b, 20), _u32(b, 24)
        starts = [struct.unpack_from(">H", b, idxt + 4 + 2 * j)[0] for j in range(count)]
        for s in starts:
            ln = b[s]
            ident = b[s + 1:s + 1 + ln]
            p = s + 1 + ln
            ctrl = b[p:p + cbc]
            p += cbc
            ci, spec = 0, []
            for tag, nvals, mask, eof in tags:
                if eof:
                    ci += 1
                    continue
                v = ctrl[ci] & mask
                if not v:
                    continue
                if v == mask and bin(mask).count("1") > 1:
                    nbytes, p = _fwd_varint(b, p)
                    spec.append((tag, nvals, None, nbytes))
                else:
                    while not mask & 1:
                        mask >>= 1
                        v >>= 1
                    spec.append((tag, nvals, v, None))
            values: dict[int, list[int]] = {}
            for tag, nvals, count_, nbytes in spec:
                vals = []
                if count_ is not None:
                    for _ in range(count_ * nvals):
                        x, p = _fwd_varint(b, p)
                        vals.append(x)
                else:
                    end = p + nbytes
                    while p < end:
                        x, p = _fwd_varint(b, p)
                        vals.append(x)
                values[tag] = vals
            entries.append((ident, values))
    return entries


def reassemble(raw: bytes, skel: list, frag: list) -> bytes:
    """Put each skeleton's fragments back where they belong."""
    parts, fp = [], 0
    for _, tags in skel:
        count = tags[1][0]
        start, length = tags[6][0], tags[6][1]
        skeleton = raw[start:start + length]
        base = start + length
        for _ in range(count):
            ident, ft = frag[fp]
            insert = int(ident) - start
            flen = ft[6][1]
            skeleton = skeleton[:insert] + raw[base:base + flen] + skeleton[insert:]
            base += flen
            fp += 1
        parts.append(skeleton)
    return b"".join(parts)


@dataclass
class MobiContent:
    html: bytes
    encoding: str
    title: str
    authors: list[str]


def _author_name(raw: str) -> str:
    """'Saramago, José' -> 'José Saramago'."""
    raw = raw.strip()
    if raw.count(",") == 1:
        last, first = (s.strip() for s in raw.split(","))
        if first and last:
            return f"{first} {last}"
    return raw


def read_mobi(data: bytes) -> MobiContent:
    if data[60:68] not in (b"BOOKMOBI", b"TEXtREAd"):
        raise BookError("Not a MOBI/AZW3 file")
    recs = _records(data)
    base = 0
    exth = _exth(recs[0])
    # A "joint" file holds an old MOBI copy and a KF8 copy; the Kindle reads KF8.
    boundary = exth.get(121)
    if boundary:
        b = _u32(boundary[0], 0)
        for cand in (b, b + 1):
            if cand != NO_INDEX and cand < len(recs) and recs[cand][16:20] == b"MOBI":
                base = cand
                exth = _exth(recs[base])
                break
    r0 = recs[base]
    compression, = struct.unpack_from(">H", r0, 0)
    rcount, = struct.unpack_from(">H", r0, 8)
    if struct.unpack_from(">H", r0, 12)[0]:
        raise BookDRMError("This book is DRM-protected (a purchased Kindle book); "
                           "its text can't be decoded.")
    if compression not in (1, 2):
        raise BookError(f"Unsupported MOBI compression ({compression}).")

    is_mobi_hdr = r0[16:20] == b"MOBI"
    hl = _u32(r0, 20) if is_mobi_hdr else 0
    version = _u32(r0, 36) if is_mobi_hdr else 0
    flags = struct.unpack_from(">H", r0, 0xF2)[0] if is_mobi_hdr and hl >= 0xE4 else 0
    codepage = _u32(r0, 28) if is_mobi_hdr else 1252
    encoding = "utf-8" if codepage == 65001 else "cp1252"

    raw = b"".join(
        (palmdoc_decompress if compression == 2 else bytes)(strip_trailing(recs[base + i], flags))
        for i in range(1, rcount + 1))

    html = raw
    if version >= 8:
        frag_i, skel_i = _u32(r0, 0xF8), _u32(r0, 0xFC)
        if frag_i != NO_INDEX and skel_i != NO_INDEX:
            html = reassemble(raw, read_index(recs, base + skel_i), read_index(recs, base + frag_i))

    def ex_text(tag):
        return [v.decode(encoding, "replace").strip() for v in exth.get(tag, []) if v.strip()]

    title = next(iter(ex_text(503)), "")
    if not title and is_mobi_hdr:
        off, ln = _u32(r0, 0x54), _u32(r0, 0x58)
        title = r0[off:off + ln].decode(encoding, "replace").strip()
    authors = [_author_name(a) for a in ex_text(100)]
    return MobiContent(html, encoding, title, authors)


# --------------------------------------------------------------------------
# HTML positions -> text

_BLOCK_TAG = re.compile(rb"</?(?:p|div|h[1-6]|li|blockquote|br|tr|section|table)\b[^>]*>", re.I)
_ANY_TAG = re.compile(rb"<[^>]*>")


def html_text(html: bytes, start: int, end: int, encoding: str = "utf-8") -> str:
    """Visible text covered by byte positions start..end (inclusive)."""
    if end < start or start >= len(html):
        return ""
    s, e = max(0, start), min(len(html), end + 1)
    # Starting inside a tag: skip to its end.
    lt, gt = html.rfind(b"<", 0, s), html.rfind(b">", 0, s)
    if lt > gt:
        close = html.find(b">", s)
        s = close + 1 if close != -1 else e
    if encoding == "utf-8":
        while 0 < s < len(html) and html[s] & 0xC0 == 0x80:
            s -= 1
        while e < len(html) and html[e] & 0xC0 == 0x80:
            e += 1
    chunk = html[s:e]
    cut = chunk.rfind(b"<")
    if cut > chunk.rfind(b">"):
        chunk = chunk[:cut]                       # ends inside a tag
    chunk = _ANY_TAG.sub(b"", _BLOCK_TAG.sub(b"\n", chunk))
    text = html_lib.unescape(chunk.decode(encoding, "replace"))
    pieces = (re.sub(r"\s+", " ", line).strip() for line in text.split("\n"))
    return "\n".join(p for p in pieces if p)


_HEADING = re.compile(rb"<h([1-3])\b[^>]*>(.*?)</h\1\s*>", re.I | re.S)


def headings(html: bytes, encoding: str = "utf-8") -> list[TocEntry]:
    toc = []
    for m in _HEADING.finditer(html):
        label = html_lib.unescape(_ANY_TAG.sub(b" ", m.group(2)).decode(encoding, "replace"))
        label = re.sub(r"\s+", " ", label).strip()
        if label:
            toc.append(TocEntry(m.start(), label, int(m.group(1)) - 1))
    return toc


@dataclass
class HtmlBook(Book):
    html: bytes = b""
    encoding: str = "utf-8"
    blocks: list = field(default_factory=list)

    def text(self, start: int, end: int) -> str:
        return html_text(self.html, start, end, self.encoding)


def open_book(path: str | Path) -> HtmlBook:
    path = Path(path)
    try:
        content = read_mobi(path.read_bytes())
    except BookError:
        raise
    except Exception as exc:
        raise BookError(f"{type(exc).__name__}: {exc}") from exc
    authors = content.authors
    title = clean_title(content.title, authors) if content.title else ""
    if not title:
        title, authors = title_from_filename(path.name)
    return HtmlBook(path, title, authors, toc=headings(content.html, content.encoding),
                    html=content.html, encoding=content.encoding)
