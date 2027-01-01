// Thin book host: this deployment only supplies DB2016 (*.db) data;
// the viewer experience itself lives in shogigod-gui. A book is
// fetched from ./book/book.db beside the page when present.
import React, { useEffect, useState } from "react";
import { StyleSheet, Text, View } from "react-native-web";
import { BookApp } from "shogigod-gui/src/index";

const COLUMN_WIDTH = "min(92vw, 540px)" as unknown as number;

export default function ViewerApp(): React.JSX.Element {
  const [book, setBook] = useState<string | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    fetch("./book/book.db")
      .then((response) => (response.ok ? response.text() : Promise.reject(response.status)))
      .then((body) => {
        if (!cancelled && body.trim().length > 0) setBook(body);
        else if (!cancelled) setMissing(true);
      })
      .catch(() => {
        if (!cancelled) setMissing(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <View style={styles.root}>
      <Text style={styles.title}>shogigod book viewer</Text>
      {book !== null ? (
        <BookApp bookText={book} />
      ) : missing ? (
        <>
          <Text style={styles.note}>
            No book is deployed here yet. Place a DB2016 (*.db) file at
            ./book/book.db beside this page. The viewer demo with a
            bundled example lives in the GUI pages:
          </Text>
          <Text style={styles.link} accessibilityLabel="GUI demo link">
            shogigod.github.io/shogigod-gui/book.html
          </Text>
        </>
      ) : (
        <Text style={styles.note}>Loading…</Text>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1, alignItems: "center", paddingVertical: 10, gap: 6, backgroundColor: "#faf6ee" },
  title: { width: COLUMN_WIDTH, textAlign: "center", fontSize: 22, fontWeight: "bold" },
  note: { width: COLUMN_WIDTH, fontSize: 12, color: "#555", textAlign: "center" },
  link: { width: COLUMN_WIDTH, fontSize: 12, textAlign: "center", color: "#1565c0" },
});
