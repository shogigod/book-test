// Viewer smoke tests: the example book the UI offers must parse
// under the YaneuraOu DB2016 format rules.
import { describe, expect, it } from "vitest";
import { parseBookDb } from "shogigod-gui/src/index";

describe("example book", () => {
  it("parses as a two-position DB2016 book", () => {
    const example = [
      "#YANEURAOU-DB2016 1.00",
      "# NOE:2",
      "sfen lnsgkgsnl/1r5b1/ppppppppp/9/9/9/PPPPPPPPP/1B5R1/LNSGKGSNL b - 1",
      "7g7f 3c3d 0 32 2",
      "2g2f 3c3d 0 24 1",
      "sfen lnsgkgsnl/1r5b1/ppppppppp/9/9/2P6/PP1PPPPPP/1B5R1/LNSGKGSNL w - 2",
      "3c3d 2g2f 0 32 1",
    ].join("\n");
    const parsed = parseBookDb(example);
    expect(parsed.ok).toBe(true);
    if (!parsed.ok) return;
    expect(parsed.book.entries.length).toBe(2);
    expect(parsed.book.entries[0]!.moves.map((move) => move.usi)).toEqual(["7g7f", "2g2f"]);
    expect(parsed.book.entries[1]!.moves.map((move) => move.usi)).toEqual(["3c3d"]);
  });
});
