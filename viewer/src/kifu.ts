// Compact kifu URL tokens in the shogidb convention: piece letter,
// optional origin square for disambiguation, "x" on captures, "*" on
// drops, destination file/rank digits, "+" promotion. Hyphens and the
// "=" decline mark are dropped in URLs, so "P-76" becomes "P76".
import { allLegalMoves, type Move, type Position } from "shogigod-gui/src/shogi";
import { createGame, playMove, type Game } from "shogigod-gui/src/game";

import { currentPosition } from "shogigod-gui/src/game";

// Piece letters of the compact kifu notation.
const LETTERS: Record<Move["kind"], string> = {
  FU: "P",
  KY: "L",
  KE: "N",
  GI: "S",
  KI: "G",
  KA: "B",
  HI: "R",
  OU: "K",
};

// Destination file/rank digits of a board index ("76" for 7六).
function squareDigits(square: number): string {
  return `${9 - (square % 9)}${Math.floor(square / 9) + 1}`;
}

// URL token for one legal move at the position it is played from.
export function urlKifuToken(position: Position, move: Move): string {
  const digits = squareDigits(move.to);
  if (move.from === null) return `${LETTERS[move.kind]}*${digits}`;
  const piece = position.board[move.from]!;
  const letter = `${piece.promoted ? "+" : ""}${LETTERS[piece.kind]}`;
  const legal = allLegalMoves(position);
  // Origin only where another piece could make the same token.
  const ambiguous = legal.some(
    (other) =>
      other.from !== null &&
      other.from !== move.from &&
      other.to === move.to &&
      other.kind === move.kind &&
      other.promote === move.promote &&
      (position.board[other.from]?.promoted ?? false) === piece.promoted,
  );
  const origin = ambiguous ? squareDigits(move.from) : "";
  const capture = position.board[move.to] !== null;
  return `${letter}${origin}${capture ? "x" : "-"}${digits}${move.promote ? "+" : ""}`.replaceAll(
    "-",
    "",
  );
}

// Accepts the URL form plus the canonical compact spellings: hyphens,
// the "=" decline mark, and letter ranks ("P7f").
function normalizeToken(token: string): string {
  return token
    .replaceAll("-", "")
    .replaceAll("=", "")
    .replace(/([1-9])[a-i]/g, (_, file: string, rank: string) => file + String(rank.charCodeAt(0) - 96));
}

// Replays space-separated tokens from the initial position; null when
// any token is unparsable, ambiguous, or illegal.
export function replayKifu(tokens: readonly string[]): Game | null {
  let game = createGame();
  for (const raw of tokens) {
    const token = normalizeToken(raw);
    const position = currentPosition(game);
    const matches = allLegalMoves(position).filter(
      (move) => urlKifuToken(position, move) === token,
    );
    if (matches.length !== 1) return null;
    const next = playMove(game, matches[0]!);
    if (!next) return null;
    game = next;
  }
  return game;
}

// The kifu of the displayed position: tokens from the root to the
// cursor along the current line.
export function gameKifu(game: Game): string {
  const tokens: string[] = [];
  for (let i = 0; i < game.cursor; i += 1) {
    tokens.push(urlKifuToken(game.positions[i]!, game.played[i]!.move));
  }
  return tokens.join(" ");
}
