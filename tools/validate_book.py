#!/usr/bin/env python3
"""Validate book-test opening-book data.

Standard library only. Expectations come from the SFEN/USI notation rules
and the format definition in README.md, not from any book producer.
"""

import datetime
import ipaddress
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

# Format constants
HEADER = "#YANEURAOU-DB2016 1.00"
MANIFEST_FORMAT = "book-test-sources/1"
REQUIRED_LICENSE = "CC0-1.0"

# Shogi piece inventory, by unpromoted type
INVENTORY = {"P": 18, "L": 4, "N": 4, "S": 4, "G": 4, "B": 2, "R": 2, "K": 2}
PROMOTABLE = set("PLNSBR")
BOARD_PIECES = set("PLNSGBRKplnsgbrk")
HAND_ORDER = "RBGSNLP"  # Canonical SFEN hand order, per side
DROP_PIECES = set("PLNSGBR")
# Reserved device-name stems, unusable as file names on some filesystems
RESERVED_STEMS = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in range(1, 10)
}

MOVE_RE = re.compile(r"^(?:[1-9][a-i][1-9][a-i]\+?|[PLNSGBR]\*[1-9][a-i])$")
INT_RE = re.compile(r"^(?:0|-?[1-9][0-9]*)$")  # Canonical: no -0, no leading zeros
DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class BookError(Exception):
    """One validation failure, with file and line when known."""

    def __init__(self, message, source=None, line=None):
        # Prefix location when available
        where = ""
        if source is not None:
            where = str(source)
            if line is not None:
                where += f":{line}"
            where += ": "
        super().__init__(where + message)


def _is_canonical_int(text):
    # No plus sign, no leading zeros
    return bool(INT_RE.match(text))


def _is_ascii_digit(char):
    # SFEN/USI digits are ASCII only, not other Unicode decimal digits
    return "0" <= char <= "9"


def _is_control(char):
    # C0 and C1 control characters, DEL included
    return ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F


def _is_disguising(char):
    # Non-scalar or provenance-disguising code points, per README
    code = ord(char)
    return (
        0xD800 <= code <= 0xDFFF  # Lone surrogate: not a Unicode scalar
        or code == 0xFEFF  # Byte order mark
        or 0x202A <= code <= 0x202E  # Bidi embedding and override controls
        or 0x2066 <= code <= 0x2069  # Bidi isolate controls
        or code in (0x2028, 0x2029)  # Line and paragraph separators
        or code == 0xE0001  # Language tag: invisible, deprecated
        or 0xE0020 <= code <= 0xE007F  # Tag characters: invisible text
        or 0xFDD0 <= code <= 0xFDEF  # Noncharacters: not for interchange
        or code & 0xFFFE == 0xFFFE  # Plane-ending noncharacters FFFE/FFFF
    )


def parse_sfen(sfen, source=None, line=None):
    """Validate one SFEN string; return its position key (ply excluded)."""
    fields = sfen.split(" ")
    if len(fields) != 4:
        raise BookError(f"SFEN must have 4 fields, got {len(fields)}", source, line)
    board, side, hands, ply = fields

    # Board: nine ranks, nine squares each
    ranks = board.split("/")
    if len(ranks) != 9:
        raise BookError(f"SFEN board must have 9 ranks, got {len(ranks)}", source, line)
    counts = {piece: 0 for piece in INVENTORY}
    for rank in ranks:
        squares = 0
        i = 0
        previous_digit = False
        while i < len(rank):
            char = rank[i]
            if _is_ascii_digit(char):
                if char == "0":
                    raise BookError("SFEN empty-square count 0 is invalid", source, line)
                if previous_digit:
                    raise BookError(
                        "SFEN empty squares use one digit, not consecutive digits",
                        source,
                        line,
                    )
                squares += int(char)
                previous_digit = True
                i += 1
                continue
            previous_digit = False
            promoted = False
            if char == "+":
                promoted = True
                i += 1
                if i >= len(rank):
                    raise BookError("SFEN '+' must precede a piece", source, line)
                char = rank[i]
            if char not in BOARD_PIECES:
                raise BookError(f"invalid SFEN board piece {char!r}", source, line)
            if promoted and char.upper() not in PROMOTABLE:
                raise BookError(f"SFEN piece {char!r} cannot be promoted", source, line)
            counts[char.upper()] += 1
            squares += 1
            i += 1
        if squares != 9:
            raise BookError(
                f"SFEN rank {rank!r} has {squares} squares, not 9", source, line
            )

    # Side to move
    if side not in ("b", "w"):
        raise BookError(f"SFEN side to move must be 'b' or 'w', got {side!r}", source, line)

    # Hands: '-' or sente block then gote block, canonical order in each
    if hands != "-":
        seen = set()
        order_index = {"upper": -1, "lower": -1}
        gote_started = False
        i = 0
        while i < len(hands):
            count = 1
            if _is_ascii_digit(hands[i]):
                j = i
                while j < len(hands) and _is_ascii_digit(hands[j]):
                    j += 1
                count_text = hands[i:j]
                # Length check first: no unbounded int conversion, and any
                # count above the largest inventory (18) cannot be real
                if len(count_text) > 2 or int(count_text) > 18:
                    raise BookError(
                        f"SFEN hand count {count_text!r} exceeds the piece "
                        "inventory",
                        source,
                        line,
                    )
                if not _is_canonical_int(count_text) or int(count_text) < 2:
                    raise BookError(
                        f"SFEN hand count {count_text!r} must be an integer >= 2 "
                        "(a single piece has no count)",
                        source,
                        line,
                    )
                count = int(count_text)
                i = j
                if i >= len(hands):
                    raise BookError("SFEN hand count must precede a piece", source, line)
            char = hands[i]
            if char.upper() not in DROP_PIECES:
                raise BookError(f"invalid SFEN hand piece {char!r}", source, line)
            if char in seen:
                raise BookError(f"duplicate SFEN hand piece {char!r}", source, line)
            seen.add(char)
            # Sente block first: no uppercase piece after a lowercase one
            if char.islower():
                gote_started = True
            elif gote_started:
                raise BookError(
                    "SFEN hand pieces must list the sente (uppercase) block "
                    "before the gote (lowercase) block",
                    source,
                    line,
                )
            side_key = "upper" if char.isupper() else "lower"
            position = HAND_ORDER.index(char.upper())
            if position <= order_index[side_key]:
                raise BookError(
                    "SFEN hand pieces must follow canonical order R B G S N L P per side",
                    source,
                    line,
                )
            order_index[side_key] = position
            counts[char.upper()] += count
            i += 1

    # Physical piece inventory is an upper bound for any real position
    for piece, total in INVENTORY.items():
        if counts[piece] > total:
            raise BookError(
                f"position has {counts[piece]} {piece} pieces, inventory is {total}",
                source,
                line,
            )

    # Ply: positive canonical integer, any length (no int conversion)
    if not _is_canonical_int(ply) or ply.startswith("-") or ply == "0":
        raise BookError(f"SFEN ply must be a positive integer, got {ply!r}", source, line)

    # Position identity ignores ply
    return (board, side, hands)


def parse_move_line(text, source=None, line=None):
    """Validate one '<move> <value> <depth> <num>' line; return the move.

    Each of value, depth, and num is a canonical integer or the literal
    ``none`` (registered without a recorded value), as written by
    ShogiHome's book editor.
    """
    fields = text.split(" ")
    if len(fields) != 4:
        raise BookError(
            f"move line must have 4 fields, got {len(fields)}", source, line
        )
    move, value, depth, num = fields
    if not MOVE_RE.match(move):
        raise BookError(f"invalid USI move {move!r}", source, line)
    if "*" not in move and move[0:2] == move[2:4]:
        raise BookError(f"USI move {move!r} stays on the same square", source, line)
    if value != "none" and not _is_canonical_int(value):
        raise BookError(
            f"move value must be an integer or none, got {value!r}", source, line
        )
    for name, field in (("depth", depth), ("num", num)):
        # Canonical non-negative means no minus sign; "none" is allowed
        if field != "none" and (
            not _is_canonical_int(field) or field.startswith("-")
        ):
            raise BookError(
                f"move {name} must be a non-negative integer or none, got {field!r}",
                source,
                line,
            )
    return move


def _check_line_text(line, source, number):
    # No surrounding whitespace, no control characters but a comment tab
    if line and (line[0].isspace() or line[-1].isspace()):
        raise BookError(
            "line must not have leading or trailing whitespace", source, number
        )
    for char in line:
        if _is_control(char) and char != "\t":
            raise BookError(
                f"line contains control character U+{ord(char):04X}", source, number
            )
        if _is_disguising(char):
            # A comment must not disguise the data lines around it
            raise BookError(
                f"line contains disguising code point U+{ord(char):04X}",
                source,
                number,
            )
    if "\t" in line and not line.startswith("#"):
        raise BookError("tab is only allowed inside a comment line", source, number)


def parse_book_lines(lines, source="<book>", seen_positions=None):
    """Validate book lines (no terminators) from any iterable, streaming.

    seen_positions optionally maps position keys to (source, line) of their
    first occurrence across files, so validate_root can reject a position
    that appears in more than one book file. It is updated in place.
    """
    positions = 0
    moves = 0
    if seen_positions is None:
        seen_positions = {}
    current_moves = None  # Moves of the open position; None before first sfen
    current_line = None
    header_seen = False

    def close_position():
        # Every position carries at least one candidate move
        if current_moves is not None and not current_moves:
            raise BookError("position has no candidate move", source, current_line)

    for number, line in enumerate(lines, start=1):
        _check_line_text(line, source, number)
        if not header_seen:
            if line != HEADER:
                raise BookError(f"first line must be {HEADER!r}", source, 1)
            header_seen = True
            continue
        if not line or line.startswith("#"):
            # Blank lines and comments carry no data
            continue
        if line.startswith("sfen "):
            close_position()
            key = parse_sfen(line[len("sfen "):], source, number)
            if key in seen_positions:
                first_source, first_line = seen_positions[key]
                raise BookError(
                    "duplicate position (ply ignored); "
                    f"first seen at {first_source}:{first_line}",
                    source,
                    number,
                )
            seen_positions[key] = (source, number)
            positions += 1
            current_moves = set()
            current_line = number
        else:
            if current_moves is None:
                raise BookError("move line before any sfen line", source, number)
            move = parse_move_line(line, source, number)
            if move in current_moves:
                raise BookError(
                    f"duplicate candidate move {move!r} in one position",
                    source,
                    number,
                )
            current_moves.add(move)
            moves += 1
    if not header_seen:
        raise BookError(f"first line must be {HEADER!r}", source, 1)
    close_position()
    if positions == 0:
        # A header-only file carries no book data
        raise BookError("book file has no positions", source, 1)
    return positions, moves


def _split_book_text(text, source):
    # Lines end LF or CRLF, final newline required, no lone CR
    if text and not text.endswith("\n"):
        raise BookError("book file must end with a newline", source)
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    result = []
    for number, line in enumerate(lines, start=1):
        if line.endswith("\r"):
            line = line[:-1]
        if "\r" in line:
            raise BookError("line contains a lone carriage return", source, number)
        # Trailing spaces and tabs are ignored, matching ShogiHome's
        # export; other trailing code points stay subject to the rules
        result.append(line.rstrip(" \t"))
    return result


def parse_book(text, source="<book>", seen_positions=None):
    """Parse and validate one book file held in memory."""
    return parse_book_lines(_split_book_text(text, source), source, seen_positions)


def parse_book_file(path, seen_positions=None):
    """Validate one book file line by line, without loading it whole."""
    def lines():
        # Stream UTF-8 lines; terminators checked, never translated
        try:
            with open(path, encoding="utf-8", newline="") as handle:
                for number, raw in enumerate(handle, start=1):
                    if not raw.endswith("\n"):
                        raise BookError(
                            "book file must end with a newline", path, number
                        )
                    line = raw[:-1]
                    if line.endswith("\r"):
                        line = line[:-1]
                    if "\r" in line:
                        raise BookError(
                            "line contains a lone carriage return", path, number
                        )
                    # Trailing spaces and tabs are ignored, matching
                    # ShogiHome's export
                    yield line.rstrip(" \t")
        except UnicodeDecodeError as error:
            raise BookError(f"file is not valid UTF-8: {error}", path) from error
        except OSError as error:
            # Unreadable book file: validation error, never a traceback
            raise BookError(f"cannot read book file: {error}", path) from error

    return parse_book_lines(lines(), path, seen_positions)


def validate_root(root):
    """Validate every book file in data/; return summary counts."""
    root = Path(root)
    data = root / "data"
    names = sorted(p.name for p in data.iterdir() if p.is_file() and not p.name.startswith("."))
    unexpected = [name for name in names if not name.endswith(".db")]
    if unexpected:
        raise BookError(
            f"data/ must contain only *.db book files, found {unexpected[0]!r}"
        )
    if not names:
        raise BookError("data/ contains no book files")
    total_positions = 0
    total_moves = 0
    # One position registry across every file: no cross-file duplicates
    seen_positions = {}
    for name in names:
        positions, moves = parse_book_file(data / name, seen_positions)
        total_positions += positions
        total_moves += moves
    return len(names), total_positions, total_moves


def main(argv):
    # At most one argument: the root; default is this tool's repository
    if len(argv) > 2:
        print("usage: validate_book.py [root]", file=sys.stderr)
        return 2
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    try:
        files, positions, moves = validate_root(root)
    except (BookError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"ok: {files} book file(s), {positions} position(s), {moves} move(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
