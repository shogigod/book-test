// Book viewer host: this deployment serves the repository's own DB2016
// (*.db) book data from ./data/, and hands it to the book viewer of
// shogigod-gui (pinned by commit sha together with shogi-js-test).
import React, { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native-web";
import { App } from "shogigod-gui/src/index";

const COLUMN_WIDTH = "min(92vw, 540px)" as unknown as number;

type BookLang = "ja" | "en";

export default function ViewerApp(): React.JSX.Element {
  const [books, setBooks] = useState<{ name: string; text: string }[] | null>(null);
  const [missing, setMissing] = useState(false);
  const [selected, setSelected] = useState(0);
  // English is the default interface language.
  const [lang, setLang] = useState<BookLang>(() =>
    new URLSearchParams(window.location.search).get("lang") === "ja" ? "ja" : "en",
  );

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
      <App bookText={current.text} bookLang={lang} onBookLangChange={changeLang} />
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
