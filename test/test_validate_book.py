"""Formal tests for the book validator.

Fixtures are constructed from the SFEN/USI notation rules and the format
definition in README.md, never copied from validator output.
"""

import importlib.util
import json
import tempfile
import unittest.mock
import unittest
from pathlib import Path

# Load validator module from tools/
ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "validate_book", ROOT / "tools" / "validate_book.py"
)
validate_book = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate_book)

INITIAL = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1"
AFTER_7G7F = "lnsgkgsnl/1r5b1/ppppppppp/9/9/7P1/PPPPPPP1P/1B5R1/LNSGKGSNL w - 2"
HEADER = validate_book.HEADER


def book(*body_lines):
    # Assemble a book file from body lines
    return "\n".join([HEADER, *body_lines]) + "\n"


class ParseBookTest(unittest.TestCase):
    # Valid books
    def test_valid_book_counts_positions_and_moves(self):
        # One best move per position, so moves equal positions
        text = book(
            f"sfen {INITIAL}",
            "7g7f 0 32 1000",
            f"sfen {AFTER_7G7F}",
            "8c8d 0 30 500",
        )
        self.assertEqual(validate_book.parse_book(text), (2, 2))

    def test_blank_lines_and_comments_are_ignored(self):
        text = book("", "# a comment", f"sfen {INITIAL}", "7g7f 0 0 0")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    def test_drop_and_promotion_moves_are_valid_usi(self):
        # Position with a pawn in hand; drop syntax as its one best move
        sfen = "lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPP1/1B5R1/LNSGKGSNL b P 1"
        text = book(f"sfen {sfen}", "P*5e 0 1 1")
        self.assertEqual(validate_book.parse_book(text), (1, 1))
        # Promotion suffix as a position's one best move
        text = book(f"sfen {INITIAL}", "8h2b+ 0 1 1")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    # Header and structure
    def test_missing_header_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(f"sfen {INITIAL}\n7g7f 0 0 0\n")

    def test_move_before_position_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book("7g7f 0 0 0"))

    def test_position_without_moves_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}", f"sfen {AFTER_7G7F}", "8c8d 0 0 0"))

    def test_duplicate_position_ignoring_ply_is_rejected(self):
        later = INITIAL.rsplit(" ", 1)[0] + " 9"
        text = book(f"sfen {INITIAL}", "7g7f 0 0 0", f"sfen {later}", "2g2f 0 0 0")
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(text)

    def test_second_move_is_rejected(self):
        # Exactly one best move per position: neither a repeated move nor a
        # distinct candidate may follow the chosen best move
        for second in ("7g7f 1 2 3", "2g2f 5 28 800"):
            with self.subTest(second=second):
                text = book(f"sfen {INITIAL}", "7g7f 0 0 0", second)
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(text)

    # Move line fields
    def test_invalid_moves_are_rejected(self):
        for move in ("7g7g", "K*5e", "7j7f", "0g7f", "7g7f++", "P*5"):
            with self.subTest(move=move):
                text = book(f"sfen {INITIAL}", f"{move} 0 0 0")
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(text)

    def test_move_fields_must_be_canonical_integers(self):
        for line in ("7g7f x 0 0", "7g7f 0 -1 0", "7g7f 0 0 -1", "7g7f 01 0 0", "7g7f 0 0"):
            with self.subTest(line=line):
                text = book(f"sfen {INITIAL}", line)
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(text)

    def test_negative_value_is_allowed(self):
        text = book(f"sfen {INITIAL}", "7g7f -120 10 3")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    def test_minus_zero_is_not_a_canonical_integer(self):
        for line in ("7g7f -0 0 0", "7g7f 0 -0 0", "7g7f 0 0 -0"):
            with self.subTest(line=line):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(book(f"sfen {INITIAL}", line))

    # Line text rules from README
    def test_surrounding_whitespace_is_rejected(self):
        for body in (
            (f" sfen {INITIAL}", "7g7f 0 0 0"),
            (f"sfen {INITIAL} ", "7g7f 0 0 0"),
            (f"sfen {INITIAL}", "7g7f 0 0 0 "),
            ("   ", f"sfen {INITIAL}", "7g7f 0 0 0"),
            (" # comment", f"sfen {INITIAL}", "7g7f 0 0 0"),
        ):
            with self.subTest(body=body):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(book(*body))

    def test_tab_outside_comment_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}", "7g7f\t0 0 0"))
        # A tab inside a comment carries no data and stays valid
        text = book("#\ta comment", f"sfen {INITIAL}", "7g7f 0 0 0")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    def test_control_character_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(
                book("# comment\x0c", f"sfen {INITIAL}", "7g7f 0 0 0")
            )

    def test_line_endings_are_lf_or_crlf_with_final_newline(self):
        lf = book(f"sfen {INITIAL}", "7g7f 0 0 0")
        self.assertEqual(validate_book.parse_book(lf.replace("\n", "\r\n")), (1, 1))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(lf.rstrip("\n"))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(lf.replace("\n", "\r"))


class SfenTest(unittest.TestCase):
    # Board field
    def test_rank_must_have_nine_squares(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("8/9/9/9/9/9/9/9/9 b - 1")

    def test_board_must_have_nine_ranks(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9 b - 1")

    def test_consecutive_empty_digits_are_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("11p6/9/9/9/9/9/9/9/9 b - 1")

    def test_gold_and_king_cannot_be_promoted(self):
        for board in ("+G8/9/9/9/9/9/9/9/9", "+K8/9/9/9/9/9/9/9/9"):
            with self.subTest(board=board):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(f"{board} b - 1")

    def test_promoted_piece_is_allowed(self):
        key = validate_book.parse_sfen("+P8/9/9/9/9/9/9/9/9 b - 1")
        self.assertEqual(key[1], "b")

    # Side, hands, ply
    def test_side_must_be_b_or_w(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 x - 1")

    def test_hands_canonical_order_and_counts(self):
        validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b RB2P2p 1")
        for hands in ("PR", "1P", "PP", "K", "2"):
            with self.subTest(hands=hands):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b {hands} 1")

    def test_hands_sente_block_precedes_gote_block(self):
        # Canonical SFEN: uppercase block first, each block in R B G S N L P
        validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b RB2Prb2p 1")
        for hands in ("rR", "Rbr", "rbR", "pP"):
            with self.subTest(hands=hands):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b {hands} 1")

    def test_piece_inventory_is_an_upper_bound(self):
        # Nineteen pawns exceed the physical set of eighteen
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b 19P 1")

    def test_ply_must_be_positive(self):
        for ply in ("0", "-1", "01", "x"):
            with self.subTest(ply=ply):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b - {ply}")

    def test_position_key_ignores_ply(self):
        self.assertEqual(
            validate_book.parse_sfen(INITIAL),
            validate_book.parse_sfen(INITIAL.rsplit(" ", 1)[0] + " 7"),
        )


class ManifestTest(unittest.TestCase):
    # Build a temporary repository root per test
    def make_root(self, sources, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        manifest = {"format": validate_book.MANIFEST_FORMAT, "sources": sources}
        (root / "data" / "sources.json").write_text(
            json.dumps(manifest) + "\n", encoding="utf-8"
        )
        for name, text in files.items():
            (root / "data" / name).write_text(text, encoding="utf-8")
        return root

    def entry(self, **overrides):
        # A complete provenance entry, overridable per test
        base = {
            "file": "book.db",
            "title": "Example book",
            "author": "Example author",
            "source": "original",
            "license": "CC0-1.0",
        }
        base.update(overrides)
        return base

    def test_valid_root(self):
        root = self.make_root(
            [self.entry()], {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        )
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_empty_data_is_valid(self):
        root = self.make_root([], {})
        self.assertEqual(validate_book.validate_root(root), (0, 0, 0))

    def test_unlisted_data_file_is_rejected(self):
        root = self.make_root([], {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")})
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_listed_missing_file_is_rejected(self):
        root = self.make_root([self.entry()], {})
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_non_cc0_license_is_rejected(self):
        root = self.make_root(
            [self.entry(license="MIT")],
            {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_external_source_needs_https_and_retrieval_date(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for overrides in (
            {"source": "http://example.invalid/book"},
            {"source": "https://example.invalid/book"},
            {"source": "https://example.invalid/book", "retrieved": "2026/12/31"},
        ):
            with self.subTest(overrides=overrides):
                root = self.make_root([self.entry(**overrides)], files)
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_external_source_with_provenance_is_valid(self):
        root = self.make_root(
            [
                self.entry(
                    source="https://example.invalid/book", retrieved="2026-12-31"
                )
            ],
            {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_duplicate_position_across_files_is_rejected(self):
        # Same position in two files, differing only in ply, is one position
        later = INITIAL.rsplit(" ", 1)[0] + " 9"
        root = self.make_root(
            [self.entry(file="a.db", title="Book A"), self.entry(file="b.db", title="Book B")],
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 0 0 0"),
                "b.db": book(f"sfen {later}", "2g2f 0 0 0"),
            },
        )
        with self.assertRaises(validate_book.BookError) as caught:
            validate_book.validate_root(root)
        # Error names both occurrences so the duplicate can be found
        self.assertIn("a.db", str(caught.exception))
        self.assertIn("b.db", str(caught.exception))

    def test_distinct_positions_across_files_are_valid(self):
        root = self.make_root(
            [self.entry(file="a.db", title="Book A"), self.entry(file="b.db", title="Book B")],
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 0 0 0"),
                "b.db": book(f"sfen {AFTER_7G7F}", "8c8d 0 0 0"),
            },
        )
        self.assertEqual(validate_book.validate_root(root), (2, 2, 2))

    def test_retrieved_must_be_a_real_calendar_date(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for retrieved in ("2026-02-30", "2026-13-01", 20261231):
            with self.subTest(retrieved=retrieved):
                root = self.make_root(
                    [
                        self.entry(
                            source="https://example.invalid/book",
                            retrieved=retrieved,
                        )
                    ],
                    files,
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_notes_must_be_a_string(self):
        root = self.make_root(
            [self.entry(notes=42)],
            {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    # Manifest integrity rules from README
    def test_header_only_book_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book("# only a comment"))

    def test_duplicate_work_triple_is_rejected(self):
        root = self.make_root(
            [self.entry(file="a.db"), self.entry(file="b.db")],
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 0 0 0"),
                "b.db": book(f"sfen {AFTER_7G7F}", "8c8d 0 0 0"),
            },
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_same_title_different_author_is_valid(self):
        root = self.make_root(
            [
                self.entry(file="a.db", author="Author A"),
                self.entry(file="b.db", author="Author B"),
            ],
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 0 0 0"),
                "b.db": book(f"sfen {AFTER_7G7F}", "8c8d 0 0 0"),
            },
        )
        self.assertEqual(validate_book.validate_root(root), (2, 2, 2))

    def test_source_url_must_be_well_formed_https(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://",
            "https:///book",
            "https://exa mple.invalid/book",
            "https://user:secret@example.invalid/book",
            "https://example.invalid:99999/book",
            "https://example.invalid:notaport/book",
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_original_source_must_not_carry_retrieved(self):
        root = self.make_root(
            [self.entry(retrieved="2026-12-31")],
            {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_string_fields_have_no_surrounding_whitespace(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for overrides in ({"title": " Example book"}, {"notes": " "}, {"notes": ""}):
            with self.subTest(overrides=overrides):
                root = self.make_root([self.entry(**overrides)], files)
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_file_name_needs_a_stem_and_no_whitespace(self):
        for name in (".db", ".book.db", "my book.db", "dir/book.db"):
            with self.subTest(name=name):
                root = self.make_root(
                    [self.entry(file=name)],
                    {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_unexpected_data_entries_are_rejected(self):
        root = self.make_root([], {})
        (root / "data" / "stray.txt").write_text("x", encoding="utf-8")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)
        root = self.make_root([], {})
        (root / "data" / "subdir").mkdir()
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_duplicate_manifest_keys_are_rejected(self):
        root = self.make_root([], {})
        (root / "data" / "sources.json").write_text(
            '{"format": "book-test-sources/1", "format": "book-test-sources/1",'
            ' "sources": []}\n',
            encoding="utf-8",
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_book_file_line_endings_on_disk(self):
        # Streamed file reading enforces the same LF/CRLF rule as parse_book
        root = self.make_root([self.entry()], {})
        crlf = book(f"sfen {INITIAL}", "7g7f 0 0 0").replace("\n", "\r\n")
        (root / "data" / "book.db").write_bytes(crlf.encode("utf-8"))
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))
        (root / "data" / "book.db").write_bytes(
            book(f"sfen {INITIAL}", "7g7f 0 0 0").rstrip("\n").encode("utf-8")
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    # Text strictness: C1 controls, ASCII digits, unbounded integers
    def test_c1_control_character_is_rejected(self):
        for char in ("\x7f", "\x80", "\x9f"):
            with self.subTest(char=repr(char)):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(
                        book(f"# comment{char}", f"sfen {INITIAL}", "7g7f 0 0 0")
                    )

    def test_non_ascii_digits_are_not_sfen(self):
        # Arabic-Indic and fullwidth digits are not SFEN/USI notation
        for sfen in (
            "٩/9/9/9/9/9/9/9/9 b - 1",
            "9/9/9/9/9/9/9/9/9 b ２P 1",
            "9/9/9/9/9/9/9/9/9 b - １",
        ):
            with self.subTest(sfen=sfen):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(sfen)

    def test_huge_canonical_integers_do_not_crash(self):
        # No validator length limit: 5000-digit ply/depth/num stay valid,
        # and a huge hand count is a BookError, not a conversion crash
        huge = "9" * 5000
        validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b - {huge}")
        text = book(f"sfen {INITIAL}", f"7g7f -{huge} {huge} {huge}")
        self.assertEqual(validate_book.parse_book(text), (1, 1))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b {huge}P 1")
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}", "7g7f 0 -1 0"))

    def test_manifest_strings_reject_control_characters(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for overrides in (
            {"title": "Example\x85book"},
            {"author": "Example\nauthor"},
            {"notes": "note\x00"},
            {"file": "dir\\book.db"},
        ):
            with self.subTest(overrides=overrides):
                root = self.make_root([self.entry(**overrides)], files)
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_data_symlinks_are_rejected(self):
        # A symlinked .db would validate bytes stored outside the repository
        root = self.make_root([self.entry()], {})
        (root / "real.db").write_text(
            book(f"sfen {INITIAL}", "7g7f 0 0 0"), encoding="utf-8"
        )
        (root / "data" / "book.db").symlink_to(root / "real.db")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)
        # A symlinked manifest is rejected the same way
        root = self.make_root([], {})
        manifest = root / "data" / "sources.json"
        target = root / "manifest.json"
        target.write_bytes(manifest.read_bytes())
        manifest.unlink()
        manifest.symlink_to(target)
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_non_utf8_book_is_a_validation_error(self):
        root = self.make_root([self.entry()], {})
        (root / "data" / "book.db").write_bytes(b"#YANEURAOU-DB2016 1.00\n\xff\n")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    # Manifest canonical text: NFC, scalar values, nothing disguising
    def test_manifest_strings_must_be_nfc(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        # Decomposed e + combining acute is the same title, spelled twice
        root = self.make_root([self.entry(title="Cafe\u0301 book")], files)
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)
        root = self.make_root([self.entry(title="Caf\u00e9 book")], files)
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_manifest_strings_reject_disguising_code_points(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for title in (
            "Example\ud800book",  # Lone surrogate from a JSON escape
            "Example\ufeffbook",  # Byte order mark
            "Example\u202ebook",  # Bidi override
            "Example\u2066book",  # Bidi isolate
            "Example\u2028book",  # Line separator
            "Example\u2029book",  # Paragraph separator
        ):
            with self.subTest(title=ascii(title)):
                root = self.make_root([self.entry(title=title)], files)
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_source_url_spelling_is_unambiguous(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "HTTPS://example.invalid/book",  # Scheme is literal lowercase
            "https://example.invalid\\@evil.invalid/",  # Backslash authority
            "https://example.invalid/%zz",  # Percent needs two hex digits
            "https://example.invalid/%2",  # Truncated percent-encoding
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        # Valid percent-encoding and a license-section fragment stay valid
        root = self.make_root(
            [
                self.entry(
                    source="https://example.invalid/my%20book#license",
                    retrieved="2026-12-31",
                )
            ],
            files,
        )
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_unreadable_files_are_validation_errors(self):
        # Permission failure is simulated, so the test runs as any user
        root = self.make_root(
            [self.entry()], {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        )
        with unittest.mock.patch(
            "builtins.open", side_effect=PermissionError("denied")
        ):
            with self.assertRaises(validate_book.BookError):
                validate_book.validate_root(root)

    def test_book_lines_reject_disguising_code_points(self):
        # Even a comment must not disguise the data lines around it
        for char in ("\ufeff", "\u202e", "\u2066", "\u2028", "\u2029"):
            with self.subTest(char=ascii(char)):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(
                        book(f"# comment{char}", f"sfen {INITIAL}", "7g7f 0 0 0")
                    )

    def test_source_url_host_grammar(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://exa_mple.invalid/book",  # Underscore label
            "https://example..invalid/book",  # Empty label
            "https://-example.invalid/book",  # Leading hyphen
            "https://example-.invalid/book",  # Trailing hyphen
            "https://example.invalid./book",  # Trailing dot: empty label
            "https://999.1.1.1/book",  # IPv4 part out of range
            "https://01.2.3.4/book",  # IPv4 leading zero
            "https://12345/book",  # All-numeric, not a dotted quad
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        for source in (
            "https://192.168.0.1/book",  # Dotted-quad IPv4
            "https://[::1]/book",  # Bracketed IP literal
            "https://sub.example.invalid/book",  # Ordinary DNS name
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_file_names_do_not_collide_or_use_reserved_stems(self):
        # Case-fold collision: distinct here, one file on other filesystems
        root = self.make_root(
            [
                self.entry(file="book.db", title="Book A"),
                self.entry(file="BOOK.db", title="Book B"),
            ],
            {
                "book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0"),
                "BOOK.db": book(f"sfen {AFTER_7G7F}", "8c8d 0 0 0"),
            },
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)
        for name in ("CON.db", "nul.db", "Com1.db", "LPT9.db"):
            with self.subTest(name=name):
                root = self.make_root(
                    [self.entry(file=name)],
                    {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_source_url_spelling_is_canonical(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://EXAMPLE.invalid/book",  # Host case respelling
            "https://example.invalid:443/book",  # Default port spelled out
            "https://example.invalid:0443/book",  # Port leading zero
            "https://example.invalid/my%2fbook",  # Lowercase percent hex
            "https://example.invalid/%62ook",  # Percent-encoded unreserved
            "https://example.invalid/a/../book",  # Dot segment
            "https://example.invalid/./book",  # Dot segment
            "https://example.invalid/book#frag#ment",  # Second '#'
            "https://example.invalid/<book>",  # Non-URL characters
            "https://exa!mple.invalid/book",  # Punctuation in a host label
            "https://[not-an-ip]/book",  # Bracketed non-address
            "https://[0:0:0:0:0:0:0:1]/book",  # Uncompressed IPv6
            "https://[FE80::1]/book",  # Uppercase IPv6
            "https://[fe80::1%25eth0]/book",  # IPv6 zone identifier
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        for source in (
            "https://example.invalid:8443/book",  # Non-default port
            "https://example.invalid/my%2Fbook",  # Uppercase percent hex
            "https://xn--r8jz45g.example.invalid/book",  # Punycode host
            "https://[fe80::1]/book",  # Compressed lowercase IPv6
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_source_url_must_be_ascii(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://例え.invalid/book",  # Internationalized host, not punycode
            "https://example.invalid/将棋",  # Non-ASCII path, not encoded
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_file_names_avoid_illegal_characters(self):
        for name in ("bo:ok.db", "bo?ok.db", "bo*ok.db", 'bo"ok.db', "bo|ok.db"):
            with self.subTest(name=name):
                root = self.make_root(
                    [self.entry(file=name)],
                    {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)

    def test_tag_characters_and_noncharacters_are_rejected(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for title in (
            "Example\U000e0041book",  # Invisible tag character
            "Example\U000e0001book",  # Language tag
            "Example\ufdd0book",  # Noncharacter
            "Example\ufffebook",  # Plane-ending noncharacter
            "Example\U0001ffffbook",  # Plane-ending noncharacter
        ):
            with self.subTest(title=ascii(title)):
                root = self.make_root([self.entry(title=title)], files)
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        # The same code points disguise a book comment just as well
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(
                book("# comment\U000e0041", f"sfen {INITIAL}", "7g7f 0 0 0")
            )

    def test_source_url_host_and_port_limits(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://example.invalid:/book",  # Empty port
            "https://[::1]:/book",  # Empty port after a literal
            "https://" + "a" * 64 + ".invalid/book",  # Label over 63 chars
            "https://0x7f.1/book",  # Hex address spelling, not a quad
            "https://0x7f000001/book",  # Single-number address spelling
            "https://example.123/book",  # Host ending in a number
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        # A 63-character label is exactly at the DNS limit and stays valid
        root = self.make_root(
            [
                self.entry(
                    source="https://" + "a" * 63 + ".invalid/book",
                    retrieved="2026-12-31",
                )
            ],
            files,
        )
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_file_name_byte_length_limit(self):
        # 252 ASCII stem bytes + ".db" is exactly 255 bytes and valid;
        # one more byte cannot be checked out under that name
        stem = "a" * 252
        root = self.make_root(
            [self.entry(file=stem + ".db")],
            {stem + ".db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))
        root = self.make_root(
            [self.entry(file="a" + stem + ".db")],
            {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")},
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_manifest_line_endings(self):
        # LF or CRLF with a final newline, as for book files
        root = self.make_root([], {})
        manifest = root / "data" / "sources.json"
        text = manifest.read_text(encoding="utf-8")
        manifest.write_bytes(text.replace("\n", "\r\n").encode("utf-8"))
        self.assertEqual(validate_book.validate_root(root), (0, 0, 0))
        manifest.write_bytes(text.rstrip("\n").encode("utf-8"))
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)
        manifest.write_bytes(text.replace("\n", "\r").encode("utf-8"))
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_source_url_path_and_suffix_spelling(self):
        files = {"book.db": book(f"sfen {INITIAL}", "7g7f 0 0 0")}
        for source in (
            "https://example.invalid",  # Bare host without its '/'
            "https://example.invalid//book",  # Empty path segment
            "https://example.invalid/book?",  # Empty query spelled out
            "https://example.invalid/book#",  # Empty fragment spelled out
            "https://example.invalid/book?#license",  # Empty query, fragment
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                with self.assertRaises(validate_book.BookError):
                    validate_book.validate_root(root)
        for source in (
            "https://example.invalid/",  # Root path spelled with '/'
            "https://example.invalid/book?edition=2#license",
            "https://example.invalid/book#what?",  # '?' inside a fragment
        ):
            with self.subTest(source=source):
                root = self.make_root(
                    [self.entry(source=source, retrieved="2026-12-31")], files
                )
                self.assertEqual(validate_book.validate_root(root), (1, 1, 1))

    def test_cli_takes_at_most_one_root_argument(self):
        root = self.make_root([], {})
        self.assertEqual(validate_book.main(["validate_book.py", str(root)]), 0)
        self.assertEqual(
            validate_book.main(["validate_book.py", str(root), "extra"]), 2
        )


if __name__ == "__main__":
    unittest.main()
