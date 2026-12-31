#!/usr/bin/env python3
"""Validate book-test opening-book data and its provenance manifest.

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


def _is_manifest_string(value):
    # Non-empty NFC text, no surrounding whitespace, nothing disguising
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == value.strip()
        and unicodedata.normalize("NFC", value) == value
        and not any(_is_control(char) or _is_disguising(char) for char in value)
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
        # Canonical non-negative means no minus sign; length is unbounded
        if not _is_canonical_int(field) or field.startswith("-"):
            raise BookError(
                f"move {name} must be a non-negative integer, got {field!r}",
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
        # Every position carries exactly one best move
        if current_moves is not None and not current_moves:
            raise BookError("position has no best move", source, current_line)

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
            if current_moves:
                # One best move per position; no candidate lists
                raise BookError(
                    f"position already has best move {next(iter(current_moves))!r}; "
                    f"second move {move!r} is not allowed",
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
        result.append(line)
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
                    yield line
        except UnicodeDecodeError as error:
            raise BookError(f"file is not valid UTF-8: {error}", path) from error
        except OSError as error:
            # Unreadable book file: validation error, never a traceback
            raise BookError(f"cannot read book file: {error}", path) from error

    return parse_book_lines(lines(), path, seen_positions)


def _object_no_duplicates(pairs):
    # Reject duplicate JSON keys instead of keeping the last value
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate key {key!r}")
        result[key] = value
    return result


def _read_utf8(path):
    # Read UTF-8 text untranslated, reporting bad bytes as a validation
    # error; newline="" keeps CRLF and lone CR visible to the checks
    try:
        with open(path, encoding="utf-8", newline="") as handle:
            return handle.read()
    except UnicodeDecodeError as error:
        raise BookError(f"file is not valid UTF-8: {error}", path) from error
    except OSError as error:
        # Unreadable manifest: validation error, never a traceback
        raise BookError(f"cannot read file: {error}", path) from error


def _check_source_url(url, manifest_path):
    # External source: well-formed https URL, host present, no credentials
    if not url.startswith("https://"):
        raise BookError(
            "manifest source must start with the literal lowercase 'https://'",
            manifest_path,
        )
    if "\\" in url:
        # Parsers disagree on backslash in the authority: never ambiguous
        raise BookError(
            "manifest source URL must not contain a backslash", manifest_path
        )
    if re.search(r"%(?![0-9A-Fa-f]{2})", url):
        raise BookError(
            "manifest source URL percent-encoding must be % plus two "
            "hexadecimal digits",
            manifest_path,
        )
    if any(char.isspace() or _is_control(char) for char in url):
        raise BookError(
            "manifest source URL must not contain whitespace or control characters",
            manifest_path,
        )
    # Canonical spelling: ASCII only, no non-URL characters, one fragment
    if not url.isascii() or any(char in '<>"{}|^`' for char in url):
        raise BookError(
            "manifest source URL must be ASCII without non-URL characters "
            "(punycode host, percent-encoded text)",
            manifest_path,
        )
    if url.count("#") > 1:
        raise BookError(
            "manifest source URL must not contain a second '#'",
            manifest_path,
        )
    # Canonical percent-encoding: uppercase hex, unreserved spelled literally
    for match in re.finditer(r"%([0-9A-Fa-f]{2})", url):
        hex_digits = match.group(1)
        if hex_digits != hex_digits.upper():
            raise BookError(
                "manifest source URL percent-encoding must use uppercase "
                "hexadecimal digits",
                manifest_path,
            )
        if chr(int(hex_digits, 16)) in (
            "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
        ):
            raise BookError(
                "manifest source URL must not percent-encode an unreserved "
                "character",
                manifest_path,
            )
    try:
        parts = urlsplit(url)
        port = parts.port  # Raises ValueError on a malformed port
    except ValueError as error:
        raise BookError(f"manifest source is not a valid URL: {error}", manifest_path) from error
    if parts.scheme != "https" or not parts.hostname:
        raise BookError(
            "manifest source must be 'original' or an https URL with a host",
            manifest_path,
        )
    if parts.username is not None or parts.password is not None:
        raise BookError(
            "manifest source URL must not embed credentials", manifest_path
        )
    if port is not None and not 1 <= port <= 65535:
        raise BookError("manifest source URL port is out of range", manifest_path)
    # Canonical port spelling: no leading zeros, never the default 443
    if port is not None:
        netloc = parts.netloc.rsplit("@", 1)[-1]
        if netloc.startswith("["):
            port_text = netloc.split("]", 1)[1].removeprefix(":")
        else:
            port_text = netloc.rsplit(":", 1)[1]
        if port_text != str(port) or port == 443:
            raise BookError(
                "manifest source URL port must have no leading zeros and "
                "must not spell the default port 443",
                manifest_path,
            )
    # No dot segments: /a/../b and /b are one source spelled twice
    if any(segment in (".", "..") for segment in parts.path.split("/")):
        raise BookError(
            "manifest source URL path must not contain '.' or '..' segments",
            manifest_path,
        )
    # Canonical path and suffixes: bare host spelled with '/', no '//',
    # no empty query or fragment spelled out
    if (
        not parts.path
        or "//" in parts.path
        or url.split("#", 1)[0].endswith("?")
        or ("#" in url and not parts.fragment)
    ):
        raise BookError(
            "manifest source URL path must be non-empty without '//', "
            "and an empty query or fragment must not be spelled out",
            manifest_path,
        )
    # Host grammar: DNS labels, dotted-quad IPv4, or bracketed IP literal
    # Raw spelling from the netloc: urlsplit lowercases hostname, which
    # would hide a non-canonical uppercase host
    raw_netloc = parts.netloc.rsplit("@", 1)[-1]
    if raw_netloc.startswith("["):
        raw_host = raw_netloc[1:].split("]", 1)[0]
        bracketed = True
    else:
        raw_host = raw_netloc.rsplit(":", 1)[0] if port is not None else raw_netloc
        bracketed = False
    host = parts.hostname
    if raw_netloc.endswith(":"):
        # A trailing colon spells an empty port, which urlsplit hides
        raise BookError(
            "manifest source URL port must not be empty", manifest_path
        )
    if bracketed and ":" not in raw_host:
        raise BookError(
            "manifest source URL bracketed host must be an IPv6 literal",
            manifest_path,
        )
    if ":" in host:
        # Bracketed literal: valid IPv6, compressed lowercase, no zone id
        if "%" in raw_host:
            raise BookError(
                "manifest source URL IPv6 host must not carry a zone "
                "identifier",
                manifest_path,
            )
        try:
            address = ipaddress.IPv6Address(raw_host)
        except ValueError:
            raise BookError(
                "manifest source URL bracketed host must be a valid IPv6 "
                "address without a zone identifier",
                manifest_path,
            ) from None
        if str(address) != raw_host:
            raise BookError(
                "manifest source URL IPv6 host must use its compressed "
                "lowercase form",
                manifest_path,
            )
    if ":" not in host:  # A colon means a bracketed IP literal
        labels = raw_host.split(".")
        if all(label.isascii() and label.isdigit() for label in labels):
            # All-numeric hosts are addresses; only a dotted quad is clear
            if len(labels) != 4 or any(
                len(label) > 3
                or int(label) > 255
                or (len(label) > 1 and label.startswith("0"))
                for label in labels
            ):
                raise BookError(
                    "manifest source URL numeric host must be a dotted-quad "
                    "IPv4 address without leading zeros",
                    manifest_path,
                )
        elif re.fullmatch(r"[0-9]+|0[xX][0-9A-Fa-f]+", labels[-1]):
            # Ends in a number but is not a dotted quad: address parsers
            # disagree on hosts like 0x7f.1 or 127.1
            raise BookError(
                "manifest source URL host ending in a number must be a "
                "dotted-quad IPv4 address",
                manifest_path,
            )
        elif any(
            not label
            or len(label) > 63
            or label.startswith("-")
            or label.endswith("-")
            or any(
                char not in "abcdefghijklmnopqrstuvwxyz0123456789-"
                for char in label
            )
            for label in labels
        ):
            # Lowercase letters, digits, hyphens only: no underscores, no
            # uppercase respelling, no other punctuation in a host label
            raise BookError(
                "manifest source URL host labels must be non-empty lowercase "
                "letters, digits, and hyphens of at most 63 characters, "
                "without leading or trailing hyphens",
                manifest_path,
            )


def validate_manifest(root):
    """Validate data/sources.json against the data files under root/data."""
    root = Path(root)
    data_dir = root / "data"
    manifest_path = data_dir / "sources.json"
    if manifest_path.is_symlink() or not manifest_path.is_file():
        raise BookError(
            "missing provenance manifest (a regular file, not a symlink)",
            manifest_path,
        )
    manifest_text = _read_utf8(manifest_path)
    # Canonical text form, as for book files: LF/CRLF, final newline
    if not manifest_text.endswith("\n"):
        raise BookError("manifest must end with a newline", manifest_path)
    for line in manifest_text.split("\n"):
        if "\r" in line.removesuffix("\r"):
            raise BookError(
                "manifest contains a lone carriage return", manifest_path
            )
    try:
        manifest = json.loads(
            manifest_text, object_pairs_hook=_object_no_duplicates
        )
    except (json.JSONDecodeError, ValueError) as error:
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
    listed_folded = set()  # Case-folded names: no filesystem collision
    works = set()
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
            if not _is_manifest_string(entry[key]):
                raise BookError(
                    f"manifest entry {key!r} must be a non-empty NFC string "
                    "without leading or trailing whitespace, control "
                    "characters, or disguising code points",
                    manifest_path,
                )
        if entry["license"] != REQUIRED_LICENSE:
            raise BookError(
                f"data license must be {REQUIRED_LICENSE}, got {entry['license']!r}",
                manifest_path,
            )
        # Optional fields keep their declared types when present
        if "notes" in entry and not _is_manifest_string(entry["notes"]):
            raise BookError(
                "manifest entry 'notes' must be a non-empty NFC string "
                "without leading or trailing whitespace, control "
                "characters, or disguising code points",
                manifest_path,
            )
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
        if entry["source"] == "original":
            if "retrieved" in entry:
                raise BookError(
                    "original data has no retrieval date; 'retrieved' is only "
                    "for external sources",
                    manifest_path,
                )
        else:
            _check_source_url(entry["source"], manifest_path)
            if "retrieved" not in entry:
                raise BookError(
                    "externally sourced data needs a 'retrieved' date (YYYY-MM-DD)",
                    manifest_path,
                )
        name = entry["file"]
        if (
            Path(name).name != name
            or not name.endswith(".db")
            or name == ".db"
            or name.startswith(".")
            or "\\" in name
            or any(char.isspace() or _is_control(char) for char in name)
            or any(char in '<>:"|?*' for char in name)
            or len(name.encode("utf-8")) > 255
        ):
            raise BookError(
                f"manifest file {name!r} must be a plain .db file name under data/ "
                "with a non-empty stem, no leading dot, no whitespace or "
                "control character, no path separator, no character "
                "illegal in a file name on common filesystems, and at most "
                "255 bytes in UTF-8",
                manifest_path,
            )
        # Reserved device stems cannot be checked out on every filesystem
        if name[: -len(".db")].upper() in RESERVED_STEMS:
            raise BookError(
                f"manifest file {name!r} has a reserved device-name stem",
                manifest_path,
            )
        if name in listed:
            raise BookError(f"duplicate manifest entry for {name!r}", manifest_path)
        if name.casefold() in listed_folded:
            raise BookError(
                f"manifest file {name!r} collides with another file name "
                "under case folding",
                manifest_path,
            )
        listed_folded.add(name.casefold())
        # One entry stands for one work until file splitting is defined
        work = (entry["title"], entry["author"], entry["source"])
        if work in works:
            raise BookError(
                f"duplicate manifest work {work[0]!r} by {work[1]!r} "
                f"from {work[2]!r}",
                manifest_path,
            )
        works.add(work)
        listed[name] = entry

    # data/ holds only the manifest and listed .db files: nothing unprovenanced
    if data_dir.is_symlink():
        raise BookError("data/ must be a directory, not a symlink", manifest_path)
    if data_dir.is_dir():
        try:
            entries = sorted(data_dir.iterdir())
        except OSError as error:
            raise BookError(
                f"cannot list data directory: {error}", manifest_path
            ) from error
        for path in entries:
            if path.name == "sources.json":
                continue
            if path.is_symlink() or not path.is_file() or not path.name.endswith(".db"):
                raise BookError(
                    f"unexpected entry {path.name!r} in data/; only sources.json "
                    "and listed regular .db files belong there, no symlinks, "
                    "subdirectories, or special files",
                    manifest_path,
                )
    # Every data file listed, every listed file present: no unknown provenance
    try:
        on_disk = (
            {path.name for path in data_dir.glob("*.db")} if data_dir.is_dir() else set()
        )
    except OSError as error:
        raise BookError(
            f"cannot list data directory: {error}", manifest_path
        ) from error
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
        positions, moves = parse_book_file(path, seen_positions)
        total_positions += positions
        total_moves += moves
    return len(listed), total_positions, total_moves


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
