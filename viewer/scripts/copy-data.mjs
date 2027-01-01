// Copy the repository's book data into the deployment and write the
// index the viewer fetches: dist/data/index.json = [file names].
import { copyFileSync, mkdirSync, readdirSync, writeFileSync } from "node:fs";

const dataDir = new URL("../../data/", import.meta.url);
const distDir = new URL("../dist/data/", import.meta.url);
mkdirSync(distDir, { recursive: true });
const books = readdirSync(dataDir)
  .filter((name) => name.endsWith(".db"))
  .sort();
for (const name of books) {
  copyFileSync(new URL(name, dataDir), new URL(name, distDir));
}
writeFileSync(new URL("index.json", distDir), `${JSON.stringify(books, null, 2)}\n`);
console.log(`copied ${books.length} book file(s)`);
