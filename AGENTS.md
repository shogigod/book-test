# AGENTS.md

- Shogi opening book data under CC0 1.0. Public text in English only.
- Book files use the YaneuraOu DB2016 text format defined in `README.md`;
  every data file needs a provenance entry in `data/sources.json`.
  Data of unknown origin is never imported.
- Formal tests in `test/`, expectations from SFEN/USI notation and the
  format definition, never from validator output.
- Gate: `python3 tools/validate_book.py` and
  `python3 -m unittest discover -s test -v`. Standard library only.
- Undefined design points stay undefined in README until decided; do not
  invent rules, formats, or interfaces.
- Code comments: concise headlinese English per unit.

- The `viewer/` SPA (Vite + react-native-web) serves the repository's
  own `data/*.db` books through shogigod-gui's book viewer, pinned by
  sha in `viewer/package.json`. Gate: `pnpm run typecheck`, `pnpm run
  test`, and `pnpm run build` inside `viewer/`; the build copies
  `data/*.db` and writes `dist/data/index.json` via
  `scripts/copy-data.mjs`.
