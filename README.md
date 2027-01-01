# book-test

[WIP] Shogi opening book data, dedicated to the public domain under CC0 1.0
(see `LICENSE`). The data file (`data/opening.db`) covers the main line
through move 6, three candidate moves per position listed best first.
Candidates are unvalued: no engine evaluation is stored. This repository
also establishes the data format, the provenance rules, and a validator
with formal tests.

## Scope

This is an opening book database, not a collection of game records. It
covers the principal variations from the initial position through move 10;
covering every combination is not the goal. The main lines come first, such
as Aigakari, Kakugawari, Yagura, and Yokofudori. Each position carries
exactly one move: the single best move chosen for that position. Candidate
lists are not stored, so a position with two or more move lines is invalid.
Positions from a main line may be present even when the preceding book move
leads elsewhere, because an opponent can deviate into that line.

## Data format

Book files live in `data/` as `*.db` text files in the YaneuraOu DB2016
text format, so existing shogi engines can read them directly:

```
#YANEURAOU-DB2016 1.00
sfen lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1
7g7f 0 32 1000
```

- The first line is exactly `#YANEURAOU-DB2016 1.00`.
- A position line is `sfen <SFEN>`, where SFEN is the four-field shogi
  Forsyth-Edwards notation: board, side to move (`b`/`w`), pieces in hand
  (`-` when empty), and ply. Hand pieces are canonical: the sente
  (uppercase) block comes first, then the gote (lowercase) block, and
  within each block pieces follow the order `R B G S N L P`, with a count
  prefix only for two or more. Interleaving the two blocks (for example
  `rR`) is not canonical SFEN and is rejected, so one position cannot
  enter twice under two spellings.
- Each position is followed by one or more candidate move lines
  `<move> <value> <depth> <num>`, where `move` is USI coordinate notation
  (`7g7f`, `8h2b+` for promotion, `P*5e` for a drop), and `value`, `depth`,
  and `num` are each a canonical integer — no plus sign, no leading zeros,
  and `-0` is not an integer spelling — or the literal `none`, as written
  by ShogiHome's book editor. Candidate moves are unique within a position
  and are listed best first: the file order is the preference order, and
  the first candidate is the best. This book stores no engine evaluation,
  so every candidate is unvalued (`none`).
- Blank lines and `#` comment lines carry no data. A blank line is an
  empty line; a comment starts with `#` in the first column. No line has
  leading whitespace, fields are separated by single spaces, and lines
  end with LF or CRLF, including a final newline at end of file. Trailing
  spaces and tabs are ignored, matching ShogiHome's export.
  Control characters (U+0000-U+001F and U+007F-U+009F) other than a tab
  inside a comment are not text data, and neither are the byte order mark
  (U+FEFF), the bidi embedding, override, and isolate controls
  (U+202A-U+202E, U+2066-U+2069), the line and paragraph separators
  (U+2028, U+2029), the invisible tag characters (U+E0001 and
  U+E0020-U+E007F), or the Unicode noncharacters (U+FDD0-U+FDEF and every
  code point ending in FFFE or FFFF) anywhere in a book file, comments
  included: a comment must not disguise the position and move lines
  around it, and noncharacters are not for interchange. Digits in SFEN and move lines are
  ASCII `0`-`9` only; other Unicode decimal digits are not SFEN/USI
  notation. Numeric fields have no validator-imposed length limit, so a
  canonical integer of any length is accepted here (the range a consumer
  must accept is undefined below).
- A book file contains at least one position; a header-only file is not
  book data. Book files and the manifest are UTF-8 text.
- A position (identified by board, side to move, and hands; ply is not part
  of the identity) appears at most once across all book files.
- Piece counts never exceed the physical shogi set (P18 L4 N4 S4 G4 B2 R2
  K2, promoted pieces counting as their unpromoted type).

The validator checks notation and structure only. Whether a book move is
legal in its position is not checked here; legality belongs to a shogi
rules library.

## Provenance

Every `data/*.db` file must have exactly one entry in `data/sources.json`,
and every entry must name an existing file. Data of unknown origin is not
accepted. Each entry records:

| Field | Meaning |
| --- | --- |
| `file` | Plain `*.db` file name under `data/` |
| `title` | Title of the source work |
| `author` | Author of the source work |
| `source` | `original`, or the `https://` URL the data came from |
| `license` | Must be `CC0-1.0` |
| `retrieved` | Retrieval date `YYYY-MM-DD`; required for external sources, absent for `original` |
| `notes` | Optional free-form notes; non-empty when present |

CC0 only waives rights the dedicator actually holds, so an external source
is admitted only when its own terms already place it under CC0 or the public
domain; the manifest entry is the record of that check.

Manifest integrity rules, all checked by the validator:

- `data/` contains only `sources.json` and the listed `*.db` files: no
  other files and no subdirectories, so no data can hide outside provenance.
  Every entry is a regular file, never a symlink or a special file, so the
  bytes validated are the bytes stored in the repository.
- The manifest is one JSON object; duplicate keys anywhere in it are
  rejected instead of silently keeping the last value. Like a book file,
  it is UTF-8 text whose lines end with LF or CRLF, including a final
  newline at end of file, with no lone carriage return.
- String fields carry no leading or trailing whitespace and no control
  characters (U+0000-U+001F, U+007F-U+009F). They are in Unicode NFC, so
  one work cannot enter twice under two normalizations of the same title
  or author, and they contain only Unicode scalar values: a JSON escape
  naming a lone surrogate (U+D800-U+DFFF) is not text and is rejected, as
  are the byte order mark (U+FEFF), the bidi embedding, override, and
  isolate controls (U+202A-U+202E, U+2066-U+2069), the line and
  paragraph separators (U+2028, U+2029), the invisible tag characters
  (U+E0001 and U+E0020-U+E007F), and the Unicode noncharacters
  (U+FDD0-U+FDEF and every code point ending in FFFE or FFFF), none of
  which may disguise the recorded provenance. A `file` name has
  a non-empty stem, does not start with a dot, and contains no whitespace,
  control character, path separator (`/` or `\`), or character that is
  illegal in a file name on common filesystems (`<`, `>`, `:`, `"`, `|`,
  `?`, `*`), and is at most 255 bytes in UTF-8, so every listed file can
  be checked out as named. File names are
  unique under case folding, so two names cannot collide on a
  case-insensitive filesystem, and no stem is a reserved device name
  (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, in any case).
- An external `source` is a well-formed `https://` URL with a host, no
  embedded credentials, no whitespace or control characters, and a valid
  port when one is present. The scheme is the literal lowercase
  `https://`; a backslash anywhere in the URL is rejected, because URL
  parsers disagree on whether it separates the authority, and every `%`
  is followed by two hexadecimal digits, as percent-encoding requires.
  The host is a DNS name of non-empty labels without underscores and
  without a leading or trailing hyphen in any label, a dotted-quad IPv4
  address with each part in 0-255 and no leading zeros, or a bracketed
  IP literal; an all-numeric host that is not a dotted quad is rejected,
  because parsers disagree on which address it names.
  The spelling is canonical, so one source cannot enter twice under two
  spellings of the same URL: the URL is ASCII only (an internationalized
  host is written in punycode, other text percent-encoded), host labels
  consist of lowercase letters, digits, and hyphens and are at most 63
  characters each (the DNS label limit), a host whose last label is a
  decimal or `0x` hexadecimal number is an address spelling and is
  accepted only as the dotted quad above, a bracketed literal
  is a valid IPv6 address in its compressed lowercase form without a
  zone identifier, an explicit port is non-empty, has no leading zeros,
  and is never the default 443, percent-encoding uses uppercase hexadecimal digits
  and never encodes an unreserved character (`A`-`Z`, `a`-`z`, `0`-`9`,
  `-`, `.`, `_`, `~`), the path is non-empty (a bare host is spelled
  with its `/`), contains no `//` and no `.` or `..` segment, an empty
  query or fragment (`?` or `#` with nothing after it) is not spelled
  out, and characters that are not URL characters at all (`<`, `>`, `"`,
  `{`, `}`, `|`, `^`, `` ` ``, and a second `#`) do not appear.
- No two entries claim the same work: the (`title`, `author`, `source`)
  triple is unique across entries. How one work would be split across
  several files is undefined (see below), so one entry stands for one work.

## Book viewer

`viewer/` is a static SPA that serves the repository's own book data:
the build copies `data/*.db` into the deployment and the page hands it
to the book viewer of shogigod-gui (pinned by commit sha together with
shogi-js-test), which parses the format, lists candidate moves, and
checks legality through shogi-js-test. Adding a book to `data/` and
pushing updates the deployed viewer.

Build and test the viewer with pnpm:

```
cd viewer
pnpm install
pnpm run typecheck
pnpm run test
pnpm run build
```

`.github/workflows/pages.yml` runs the viewer checks and deploys
`viewer/dist` (book data included) to GitHub Pages on pushes to `main`.

## Validation

Standard-library Python 3 only, no dependencies:

```
python3 tools/validate_book.py
python3 -m unittest discover -s test -v
```

Book files are read line by line, so validation memory does not grow with
file size; only the cross-file position registry is held.

The validator takes at most one argument, the repository root (default:
the repository containing the tool); more arguments are a usage error.
An unreadable manifest or book file is a validation error naming the
file, never a traceback.

## Undefined

These points are deliberately not decided yet; do not invent rules for them:

- The scale and sign convention of `value`, and the exact semantics of
  `depth` and `num` (including how a consumer should weight move choice),
  and the integer range a consumer must accept for each numeric field.
- Whether ply should matter for position identity in any consumer.
- Mirror-symmetry deduplication of positions.
- Handicap positions and other non-standard starting positions.
- Which external sources to import, and how book files are split or named
  beyond the `data/*.db` rule.
- Binary book formats (for example YBB) and conversion to or from them.
- How the single best move of a position is determined (source, engine, or
  human judgement, and by what criterion), and how a position is classified
  as belonging to a named main line.
- Whether coverage ever extends beyond move 10, and the exact ply boundary
  that "through move 10" imposes on stored positions.
