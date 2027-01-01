"""Formal tests for the book validator.

Fixtures are constructed from the SFEN/USI notation rules and the format
definition in README.md, never copied from validator output.
"""

import importlib.util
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
AFTER_7G7F_8C8D = (
    "lnsgkgsnl/1r5b1/p1ppppppp/1p7/9/2P6/PP1PPPPPP/1B5R1/LNSGKGSNL b - 3"
)
HEADER = validate_book.HEADER


def book(*body_lines):
    # Assemble a book file from body lines
    return "\n".join([HEADER, *body_lines]) + "\n"


def make_root(files):
    # Build a temporary repository root with data/ files
    tmp = tempfile.TemporaryDirectory()
    addCleanup = getattr(unittest.TestCase, "addCleanup", None)
    tmp_root = Path(tmp.name)
    (tmp_root / "data").mkdir()
    for name, text in files.items():
        (tmp_root / "data" / name).write_text(text, encoding="utf-8")
    return tmp_root


def write_root(root, files):
    for name, text in files.items():
        (root / "data" / name).write_text(text, encoding="utf-8")


class ParseBookTest(unittest.TestCase):
    def test_valid_book_counts_positions_and_moves(self):
        text = book(
            f"sfen {INITIAL}",
            "7g7f 65 22 1",
            "2g2f 0 22 1",
            "7i7h 0 22 1",
            f"sfen {AFTER_7G7F}",
            "8c8d -108 25 1",
            "3c3d 0 25 1",
            "5c5d 0 25 1",
        )
        self.assertEqual(validate_book.parse_book(text), (2, 6))

    def test_blank_lines_and_comments_are_ignored(self):
        text = book("", "# NOE:2", f"sfen {INITIAL}", "7g7f 65 22 1", "# tail")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    def test_drop_and_promotion_moves_are_valid_usi(self):
        text = book(f"sfen {INITIAL}", "P*5e 0 0 0", "2g2f 65 22 1")
        self.assertEqual(validate_book.parse_book(text), (1, 2))

    def test_missing_header_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(f"sfen {INITIAL}\n7g7f 65 22 1\n")

    def test_move_before_position_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book("7g7f 65 22 1"))

    def test_position_without_moves_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}"))

    def test_duplicate_position_ignoring_ply_is_rejected(self):
        later = INITIAL.rsplit(" ", 1)[0] + " 7"
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(
                book(f"sfen {INITIAL}", "7g7f 65 22 1", f"sfen {later}", "2g2f 0 22 1")
            )

    def test_duplicate_candidate_move_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(
                book(f"sfen {INITIAL}", "7g7f 65 22 1", "7g7f 0 22 1")
            )

    def test_multiple_candidate_moves_are_valid(self):
        text = book(
            f"sfen {INITIAL}",
            "7g7f 65 22 1",
            "2g2f 0 22 1",
            "6i7h 0 22 1",
        )
        self.assertEqual(validate_book.parse_book(text), (1, 3))

    def test_invalid_moves_are_rejected(self):
        for move in ("7x7f", "7g7", "K*5e", "9i9x"):
            with self.subTest(move=move):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(book(f"sfen {INITIAL}", f"{move} 0 0 0"))

    def test_move_fields_must_be_canonical_integers(self):
        for fields in ("7g7f x 0 0", "7g7f 65 x 1", "7g7f 65 1 x"):
            with self.subTest(fields=fields):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(book(f"sfen {INITIAL}", fields))

    def test_negative_value_is_allowed(self):
        text = book(f"sfen {AFTER_7G7F}", "8c8d -108 25 1")
        self.assertEqual(validate_book.parse_book(text), (1, 1))

    def test_minus_zero_is_not_a_canonical_integer(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}", "7g7f -0 22 1"))

    def test_surrounding_whitespace_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(f" {book(f'sfen {INITIAL}', '7g7f 65 22 1')} ")

    def test_tab_outside_comment_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book("# comment\tok", f"sfen\t{INITIAL}"))

    def test_control_character_is_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book("# comment\x00", f"sfen {INITIAL}"))

    def test_line_endings_are_lf_or_crlf_with_final_newline(self):
        lf = book(f"sfen {INITIAL}", "7g7f 65 22 1")
        self.assertEqual(validate_book.parse_book(lf.replace("\n", "\r\n")), (1, 1))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(lf.rstrip("\n"))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(lf.replace("\n", "\r"))

    def test_book_lines_reject_disguising_code_points(self):
        for char in ("\ufeff", "\u202e", "\u2066", "\u2028", "\u2029"):
            with self.subTest(char=ascii(char)):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(
                        book(f"# comment{char}", f"sfen {INITIAL}", "7g7f 65 22 1")
                    )

    def test_tag_characters_and_noncharacters_are_rejected(self):
        for char in ("\U000e0041", "\U000e0001", "\ufdd0", "\ufffe", "\U0001ffff"):
            with self.subTest(char=ascii(char)):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(
                        book(f"# comment{char}", f"sfen {INITIAL}", "7g7f 65 22 1")
                    )

    def test_c1_control_character_is_rejected(self):
        for char in ("\x7f", "\x80", "\x9f"):
            with self.subTest(char=repr(char)):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_book(
                        book(f"# comment{char}", f"sfen {INITIAL}", "7g7f 65 22 1")
                    )


class SfenTest(unittest.TestCase):
    def test_rank_must_have_nine_squares(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("8/9/9/9/9/9/9/9/9 b - 1")

    def test_board_must_have_nine_ranks(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9 b - 1")

    def test_consecutive_empty_digits_are_rejected(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("99/9/9/9/9/9/9/9/9 b - 1")

    def test_gold_and_king_cannot_be_promoted(self):
        for sfen in ("+G8/9/9/9/9/9/9/9/9 b - 1", "+K8/9/9/9/9/9/9/9/9 b - 1"):
            with self.subTest(sfen=sfen):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(sfen)

    def test_promoted_piece_is_allowed(self):
        key = validate_book.parse_sfen("+P8/9/9/9/9/9/9/9/9 b - 1")
        self.assertEqual(key, validate_book.parse_sfen("+P8/9/9/9/9/9/9/9/9 b - 1"))

    def test_side_must_be_b_or_w(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 x - 1")

    def test_hands_canonical_order_and_counts(self):
        # Canonical hand order is R B G S N L P per side; counts may
        # prefix kinds, and a well-formed hand parses without error
        key = validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b RBSNLP 1")
        self.assertEqual(
            key, validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b RBSNLP 1")
        )
        with self.assertRaises(validate_book.BookError):
            # Interleaved blocks are not canonical
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b rR 1")

    def test_hands_sente_block_precedes_gote_block(self):
        # Interleaved blocks are not canonical SFEN
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b rR 1")

    def test_piece_inventory_is_an_upper_bound(self):
        # Nineteen Black pawns exceed the physical set
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen(
                "4K4/PPPPPPPPP/PPPPPPPPP/9/9/9/9/9/4k4 b P 1"
            )

    def test_ply_must_be_positive(self):
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen("9/9/9/9/9/9/9/9/9 b - 0")

    def test_position_key_ignores_ply(self):
        self.assertEqual(
            validate_book.parse_sfen(INITIAL),
            validate_book.parse_sfen(INITIAL.rsplit(" ", 1)[0] + " 7"),
        )


class RootTest(unittest.TestCase):
    # Build a temporary repository root per test
    def make_root(self, files):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "data").mkdir()
        write_root(root, files)
        return root

    def test_valid_root_counts_files_positions_and_moves(self):
        root = self.make_root(
            {
                "a.db": book(
                    f"sfen {INITIAL}", "7g7f 65 22 1", "2g2f 0 22 1", "6i7h 0 22 1"
                ),
                "b.db": book(f"sfen {AFTER_7G7F}", "8c8d -108 25 1"),
            }
        )
        self.assertEqual(validate_book.validate_root(root), (2, 2, 4))

    def test_duplicate_position_across_files_is_rejected(self):
        # Same position in two files, differing only in ply, is one position
        later = INITIAL.rsplit(" ", 1)[0] + " 9"
        root = self.make_root(
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1"),
                "b.db": book(f"sfen {later}", "2g2f 0 22 1"),
            }
        )
        with self.assertRaises(validate_book.BookError) as caught:
            validate_book.validate_root(root)
        self.assertIn("a.db", str(caught.exception))
        self.assertIn("b.db", str(caught.exception))

    def test_distinct_positions_across_files_are_valid(self):
        root = self.make_root(
            {
                "a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1"),
                "b.db": book(f"sfen {AFTER_7G7F}", "8c8d -108 25 1"),
            }
        )
        self.assertEqual(validate_book.validate_root(root), (2, 2, 2))

    def test_header_only_book_is_rejected(self):
        root = self.make_root({"a.db": book("# only a comment")})
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_empty_data_is_rejected(self):
        root = self.make_root({})
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_non_db_file_in_data_is_rejected(self):
        root = self.make_root(
            {"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")}
        )
        (root / "data" / "notes.txt").write_text("hello", encoding="utf-8")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_data_symlinks_are_rejected(self):
        root = self.make_root({"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")})
        (root / "real.db").write_text(
            book(f"sfen {INITIAL}", "7g7f 65 22 1"), encoding="utf-8"
        )
        (root / "data" / "book.db").symlink_to(root / "real.db")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_non_utf8_book_is_a_validation_error(self):
        root = self.make_root({"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")})
        (root / "data" / "book.db").write_bytes(b"#YANEURAOU-DB2016 1.00\n\xff\n")
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_unreadable_files_are_validation_errors(self):
        root = self.make_root({"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")})
        with unittest.mock.patch("builtins.open", side_effect=PermissionError("denied")):
            with self.assertRaises(validate_book.BookError):
                validate_book.validate_root(root)

    def test_book_file_line_endings_on_disk(self):
        root = self.make_root({"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")})
        crlf = book(f"sfen {INITIAL}", "7g7f 65 22 1").replace("\n", "\r\n")
        (root / "data" / "a.db").write_bytes(crlf.encode("utf-8"))
        self.assertEqual(validate_book.validate_root(root), (1, 1, 1))
        (root / "data" / "a.db").write_bytes(
            book(f"sfen {INITIAL}", "7g7f 65 22 1").rstrip("\n").encode("utf-8")
        )
        with self.assertRaises(validate_book.BookError):
            validate_book.validate_root(root)

    def test_non_ascii_digits_are_not_sfen(self):
        for sfen in (
            "９/9/9/9/9/9/9/9/9 b - 1",
            "9/9/9/9/9/9/9/9/9 b ２P 1",
            "9/9/9/9/9/9/9/9/9 b - １",
        ):
            with self.subTest(sfen=sfen):
                with self.assertRaises(validate_book.BookError):
                    validate_book.parse_sfen(sfen)

    def test_huge_canonical_integers_do_not_crash(self):
        huge = "9" * 5000
        validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b - {huge}")
        text = book(f"sfen {INITIAL}", f"7g7f {huge} {huge} {huge}")
        self.assertEqual(validate_book.parse_book(text), (1, 1))
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_sfen(f"9/9/9/9/9/9/9/9/9 b {huge}P 1")
        with self.assertRaises(validate_book.BookError):
            validate_book.parse_book(book(f"sfen {INITIAL}", "7g7f 0 -1 0"))

    def test_cli_takes_at_most_one_root_argument(self):
        root = self.make_root({"a.db": book(f"sfen {INITIAL}", "7g7f 65 22 1")})
        self.assertEqual(validate_book.main(["validate_book.py", str(root)]), 0)
        self.assertEqual(
            validate_book.main(["validate_book.py", str(root), "extra"]), 2
        )


if __name__ == "__main__":
    unittest.main()
