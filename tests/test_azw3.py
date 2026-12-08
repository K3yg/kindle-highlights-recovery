"""AZW3/MOBI reading, without a real book: python -m unittest -v"""
import unittest

from khr import azw3, device
from khr.annotations import asin_from_book_id
from khr.book import title_from_filename


class BookIds(unittest.TestCase):
    def test_store_and_personal_ids(self):
        self.assertEqual(asin_from_book_id("B01ABCDEFG-PDOC-CR!XYZ-0"), "B01ABCDEFG")
        self.assertEqual(asin_from_book_id("B01ABCDEFG-EBOK-0"), "B01ABCDEFG")

    def test_calibre_uuid_keeps_its_dashes(self):
        uuid = "b2ff3ed5-3455-4d3c-a161-d906c13fa00c"
        self.assertEqual(asin_from_book_id(f"{uuid}-EBOK-Ensaio_sobre_a_cegueira:D3FA6D79-0"), uuid)


class Decoding(unittest.TestCase):
    def test_palmdoc(self):
        # literal "ab", a back-reference of 3 bytes at distance 2, then " c"
        data = b"ab" + bytes([0x80, (2 << 3) | 0]) + bytes([0xE3])
        self.assertEqual(azw3.palmdoc_decompress(data), b"ababa c")

    def test_trailing_entries(self):
        rec = b"text" + b"\x01\x02" + bytes([0x83])        # 3-byte trailing entry
        self.assertEqual(azw3.strip_trailing(rec, 0b10), b"text")
        self.assertEqual(azw3.strip_trailing(b"text\xc3\x01", 0b1), b"text")

    def test_reassemble_puts_fragments_in_the_skeleton(self):
        raw = b"<body></body>" + b"<p>Hi</p>"
        skel = [(b"SKEL0", {1: [1], 6: [0, 13]})]
        frag = [(b"6", {6: [13, 9]})]
        self.assertEqual(azw3.reassemble(raw, skel, frag), b"<body><p>Hi</p></body>")


class Positions(unittest.TestCase):
    HTML = '<p class="x">Não vejo nada,</p>\n<p>disse o <i>cego</i>.</p>'.encode("utf-8")

    def pos(self, s):
        return self.HTML.find(s.encode("utf-8"))

    def test_byte_offsets_with_multibyte_text(self):
        s = self.pos("vejo")
        self.assertEqual(azw3.html_text(self.HTML, s, s + 3), "vejo")
        s = self.pos("Não")
        self.assertEqual(azw3.html_text(self.HTML, s, s + 3), "Não")

    def test_spans_paragraphs_and_inline_tags(self):
        s, e = self.pos("nada"), self.pos("</i>.") + 4
        self.assertEqual(azw3.html_text(self.HTML, s, e), "nada,\ndisse o cego.")

    def test_starting_inside_a_tag(self):
        s, e = self.pos("class"), self.pos("Não") + 3
        self.assertEqual(azw3.html_text(self.HTML, s, e), "Não")

    def test_headings_become_toc(self):
        toc = azw3.headings(b"<p>x</p><h2 id='a'>Cap&iacute;tulo <b>1</b></h2>")
        self.assertEqual([(t.pos, t.label, t.depth) for t in toc], [(8, "Capítulo 1", 1)])


class Listing(unittest.TestCase):
    def test_azw3_and_mobi_books_are_listed(self):
        items = [
            {"path": "Ensaio - Saramago, Jose.azw3", "type": "AZW3 File", "size": 3},
            {"path": "Hidden ext", "type": "MOBI File", "size": 2},
            {"path": "notes.txt", "type": "Text Document", "size": 1},
        ]
        books = device.parse_listing(items)
        self.assertEqual(sorted((b.path, b.ext) for b in books),
                         [("Ensaio - Saramago, Jose.azw3", ".azw3"), ("Hidden ext", ".mobi")])

    def test_cache_keeps_the_extension(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            cache = device.Cache(Path(tmp))
            self.assertEqual(cache._target_name(device.DeviceBook("Hidden ext", 2, ext=".mobi")),
                             "Hidden ext.mobi")

    def test_title_from_azw3_name(self):
        self.assertEqual(title_from_filename("Ensaio sobre a cegueira - Saramago, Jose.azw3"),
                         ("Ensaio sobre a cegueira", ["Saramago, Jose"]))


if __name__ == "__main__":
    unittest.main()
