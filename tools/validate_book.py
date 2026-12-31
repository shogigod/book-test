#!/usr/bin/env python3
"""Validate book-test opening-book data and its provenance manifest.

Standard library only. Expectations come from the SFEN/USI notation rules
and the format definition in README.md, not from any book producer.
"""

import datetime
import json
import re
import sys
from pathlib import Path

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

MOVE_RE = re.compile(r"^(?:[1-9][a-i][1-9][a-i]\+?|[PLNSGBR]\*[1-9][a-i])$")
INT_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)$")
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
            if char.isdigit():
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

    # Hands: '-' or counted pieces in canonical order per side
    if hands != "-":
        seen = set()
        order_index = {"upper": -1, "lower": -1}
        i = 0
        while i < len(hands):
            count = 1
            if hands[i].isdigit():
                j = i
                while j < len(hands) and hands[j].isdigit():
                    j += 1
                count_text = hands[i:j]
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

    # Ply: positive canonical integer
    if not _is_canonical_int(ply) or int(ply) < 1:
        raise BookError(f"SFEN ply must be a positive integer, got {ply!r}", source, line)

    # Position identity ignores ply
    return (board, side, hands)


def parse_move_line(text, source=None, line=None):
    """Validate one '<move> <value> <depth> <num>' line; return the move."""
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
    if not _is_canonical_int(value):
        raise BookError(f"move value must be an integer, got {value!r}", source, line)
    for name, field in (("depth", depth), ("num", num)):
        if not _is_canonical_int(field) or int(field) < 0:
            raise BookError(
                f"move {name} must be a non-negative integer, got {field!r}",
                source,
                line,
            )
    return move


def parse_book(text, source="<book>", seen_positions=None):
    """Parse and validate one book file; return (positions, moves) counts.

    seen_positions optionally maps position keys to (source, line) of their
    first occurrence across files, so validate_root can reject a position
    that appears in more than one book file. It is updated in place.
    """
    lines = text.splitlines()
    if not lines or lines[0] != HEADER:
        raise BookError(f"first line must be {HEADER!r}", source, 1)

    positions = 0
    moves = 0
    if seen_positions is None:
        seen_positions = {}
    current_moves = None  # Moves of the open position; None before first sfen
    current_line = None

    def close_position():
        # Every position needs at least one book move
        if current_moves is not None and not current_moves:
            raise BookError("position has no moves", source, current_line)

    for number, raw in enumerate(lines[1:], start=2):
        line = raw.strip()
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
                raise BookError(f"duplicate move {move!r} in position", source, number)
            current_moves.add(move)
            moves += 1
    close_position()
    return positions, moves


def validate_manifest(root):
    """Validate data/sources.json against the data files under root/data."""
    root = Path(root)
    data_dir = root / "data"
    manifest_path = data_dir / "sources.json"
    if not manifest_path.is_file():
        raise BookError("missing provenance manifest", manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise BookError(f"manifest is not valid JSON: {error}", manifest_path) from error

    # Manifest shape
    if not isinstance(manifest, dict) or set(manifest) != {"format", "sources"}:
        raise BookError(
            "manifest must be an object with exactly 'format' and 'sources'",
            manifest_path,
        )
    if manifest["format"] != MANIFEST_FORMAT:
        raise BookError(f"manifest format must be {MANIFEST_FORMAT!r}", manifest_path)
    if not isinstance(manifest["sources"], list):
        raise BookError("manifest 'sources' must be a list", manifest_path)

    listed = {}
    for entry in manifest["sources"]:
        if not isinstance(entry, dict):
            raise BookError("manifest source entry must be an object", manifest_path)
        required = {"file", "title", "author", "source", "license"}
        optional = {"retrieved", "notes"}
        if not required <= set(entry) <= required | optional:
            raise BookError(
                f"manifest entry keys must be {sorted(required)} plus optional "
                f"{sorted(optional)}, got {sorted(entry)}",
                manifest_path,
            )
        for key in required:
            if not isinstance(entry[key], str) or not entry[key].strip():
                raise BookError(
                    f"manifest entry {key!r} must be a non-empty string", manifest_path
                )
        if entry["license"] != REQUIRED_LICENSE:
            raise BookError(
                f"data license must be {REQUIRED_LICENSE}, got {entry['license']!r}",
                manifest_path,
            )
        # Optional fields keep their declared types when present
        if "notes" in entry and not isinstance(entry["notes"], str):
            raise BookError("manifest entry 'notes' must be a string", manifest_path)
        if "retrieved" in entry:
            retrieved = entry["retrieved"]
            valid_date = isinstance(retrieved, str) and bool(DATE_RE.match(retrieved))
            if valid_date:
                try:
                    datetime.date.fromisoformat(retrieved)
                except ValueError:
                    valid_date = False
            if not valid_date:
                raise BookError(
                    "manifest entry 'retrieved' must be a real date (YYYY-MM-DD)",
                    manifest_path,
                )
        # Provenance: an original work, or an https source with a retrieval date
        if entry["source"] != "original":
            if not entry["source"].startswith("https://"):
                raise BookError(
                    "manifest source must be 'original' or an https URL", manifest_path
                )
            if "retrieved" not in entry:
                raise BookError(
                    "externally sourced data needs a 'retrieved' date (YYYY-MM-DD)",
                    manifest_path,
                )
        name = entry["file"]
        if Path(name).name != name or not name.endswith(".db"):
            raise BookError(
                f"manifest file {name!r} must be a plain .db file name under data/",
                manifest_path,
            )
        if name in listed:
            raise BookError(f"duplicate manifest entry for {name!r}", manifest_path)
        listed[name] = entry

    # Every data file listed, every listed file present: no unknown provenance
    on_disk = {path.name for path in data_dir.glob("*.db")} if data_dir.is_dir() else set()
    for name in sorted(on_disk - set(listed)):
        raise BookError(f"data file {name!r} has no provenance entry", manifest_path)
    for name in sorted(set(listed) - on_disk):
        raise BookError(f"manifest lists missing data file {name!r}", manifest_path)
    return listed


def validate_root(root):
    """Validate manifest and every listed book; return summary counts."""
    root = Path(root)
    listed = validate_manifest(root)
    total_positions = 0
    total_moves = 0
    # One position registry across every file: no cross-file duplicates
    seen_positions = {}
    for name in sorted(listed):
        path = root / "data" / name
        positions, moves = parse_book(
            path.read_text(encoding="utf-8"), path, seen_positions
        )
        total_positions += positions
        total_moves += moves
    return len(listed), total_positions, total_moves


def main(argv):
    # Default root is the repository containing this tool
    root = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parent.parent
    try:
        files, positions, moves = validate_root(root)
    except BookError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"ok: {files} book file(s), {positions} position(s), {moves} move(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
