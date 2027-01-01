// Book viewer host: this deployment serves the repository's own DB2016
// (*.db) book data from ./data/, and hands it to the book viewer of
// shogigod-gui (pinned by commit sha together with shogi-js-test).
// The browsed position is kept in the ?kifu= URL parameter (shogidb
// compact-kifu tokens), so the browser back and forward buttons
// restore browsed positions.
import React, { useEffect, useMemo, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native-web";
import { App } from "shogigod-gui/src/index";
import { createGame, type Game } from "shogigod-gui/src/game";
import { gameKifu, replayKifu } from "./kifu";

const COLUMN_WIDTH = "min(92vw, 540px)" as unknown as number;

type BookLang = "ja" | "en";

// English is the default interface language.
const langOf = (search: string): BookLang =>
  new URLSearchParams(search).get("lang") === "ja" ? "ja" : "en";
const kifuOf = (search: string): string => new URLSearchParams(search).get("kifu") ?? "";

export default function ViewerApp(): React.JSX.Element {
  const [books, setBooks] = useState<{ name: string; text: string }[] | null>(null);
  const [missing, setMissing] = useState(false);
  const [selected, setSelected] = useState(0);
  const [lang, setLang] = useState<BookLang>(() => langOf(window.location.search));
  const [kifu, setKifu] = useState<string>(() => kifuOf(window.location.search));
  // Bumped on popstate so the app remounts at the replayed position.
  const [visit, setVisit] = useState(0);

  // Replay ?kifu= from the initial position; an unparsable parameter
  // falls back to the initial position with a note.
  const game = useMemo<Game | null>(
    () => (kifu.trim() === "" ? createGame() : replayKifu(kifu.trim().split(/\s+/))),
    [kifu, visit],
  );

  // Every game change appends a history entry whose URL carries the
  // kifu; browser back and forward restore the browsed positions.
  const onGameChange = (next: Game): void => {
    // Only games from the initial position map to the parameter.
    if (JSON.stringify(next.positions[0]) !== JSON.stringify(createGame().positions[0])) return;
    const nextKifu = gameKifu(next);
    if (nextKifu === kifu) return;
    setKifu(nextKifu);
    const params = new URLSearchParams();
    if (nextKifu !== "") params.set("kifu", nextKifu);
    params.set("lang", lang);
    window.history.pushState(null, "", `${window.location.pathname}?${params}`);
  };

  useEffect(() => {
    const onPopState = (): void => {
      setKifu(kifuOf(window.location.search));
      setLang(langOf(window.location.search));
      setVisit((previous) => previous + 1);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  // lang switches rewrite the query string without a reload.
  const changeLang = (next: BookLang): void => {
    setLang(next);
    const params = new URLSearchParams(window.location.search);
    params.set("lang", next);
    window.history.replaceState(null, "", `${window.location.pathname}?${params}`);
  };

  useEffect(() => {
    let cancelled = false;
    fetch("./data/index.json")
      .then((response) => (response.ok ? response.json() : Promise.reject(response.status)))
      .then(async (names: string[]) => {
        const loaded = [];
        for (const name of names) {
          const response = await fetch(`./data/${name}`);
          if (!response.ok) throw new Error(name);
          loaded.push({ name, text: await response.text() });
        }
        if (!cancelled) setBooks(loaded);
      })
      .catch(() => {
        if (!cancelled) setMissing(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  if (books === null) {
    return (
      <View style={styles.root}>
        <Text style={styles.title}>shogigod book</Text>
        <Text style={styles.note}>{missing ? "No book data is deployed here." : "Loading…"}</Text>
      </View>
    );
  }

  const current = books[Math.min(selected, books.length - 1)]!;

  return (
    <View style={styles.root}>
      <Text style={styles.title}>shogigod book</Text>
      {books.length > 1 ? (
        <View style={styles.row}>
          {books.map((book, index) => (
            <Pressable
              key={book.name}
              accessibilityLabel={`Book ${book.name}`}
              onPress={() => setSelected(index)}
              style={[styles.button, index === selected ? styles.active : null]}
            >
              <Text style={styles.buttonText}>{book.name}</Text>
            </Pressable>
          ))}
        </View>
      ) : null}
      {game === null ? (
        <Text style={styles.note}>Invalid kifu parameter; showing the initial position.</Text>
      ) : null}
      <App
        key={visit}
        initialGame={game ?? createGame()}
        clock={false}
        bookText={current.text}
        bookLang={lang}
        onBookLangChange={changeLang}
        onGameChange={onGameChange}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, alignItems: "center", paddingVertical: 10, gap: 6, backgroundColor: "#faf6ee" },
  title: { width: COLUMN_WIDTH, textAlign: "center", fontSize: 22, fontWeight: "bold" },
  note: { width: COLUMN_WIDTH, fontSize: 12, color: "#555", textAlign: "center" },
  row: { width: COLUMN_WIDTH, flexDirection: "row", gap: 8, justifyContent: "center", flexWrap: "wrap" },
  button: { paddingHorizontal: 12, paddingVertical: 6, backgroundColor: "#333", borderRadius: 6 },
  active: { backgroundColor: "#8a6d3b" },
  buttonText: { color: "#fff", fontSize: 13 },
});
