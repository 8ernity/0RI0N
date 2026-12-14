/** Parsing helpers for the Changes panel. Pure functions, no React. */

export type DiffLineKind = "hunk" | "add" | "del" | "context" | "note";

export interface DiffLine {
  kind: DiffLineKind;
  text: string;
  oldNo: number | null;
  newNo: number | null;
  /** For changed lines that have a close partner: the character ranges [start, end) that differ. */
  emphasis?: Array<[number, number]>;
}

const HUNK_RE = /^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@/;

/** Turns the hunks of one file's patch into numbered lines (old/new line numbers, kind, text). */
export function parsePatch(patch: string): DiffLine[] {
  if (!patch) return [];
  const lines: DiffLine[] = [];
  let oldNo = 0;
  let newNo = 0;
  for (const raw of patch.split("\n")) {
    const hunk = HUNK_RE.exec(raw);
    if (hunk) {
      oldNo = Number(hunk[1]);
      newNo = Number(hunk[2]);
      lines.push({ kind: "hunk", text: raw, oldNo: null, newNo: null });
    } else if (raw.startsWith("+")) {
      lines.push({ kind: "add", text: raw.slice(1), oldNo: null, newNo: newNo++ });
    } else if (raw.startsWith("-")) {
      lines.push({ kind: "del", text: raw.slice(1), oldNo: oldNo++, newNo: null });
    } else if (raw.startsWith("\\")) {
      lines.push({ kind: "note", text: raw.replace(/^\\\s?/, ""), oldNo: null, newNo: null });
    } else {
      lines.push({ kind: "context", text: raw.startsWith(" ") ? raw.slice(1) : raw, oldNo: oldNo++, newNo: newNo++ });
    }
  }
  markChangedWords(lines);
  return lines;
}

const TOKEN_RE = /\w+|\s+|[^\w\s]/g;
const MAX_WORD_DIFF_CHARS = 400;
const MAX_PAIRING_RUN = 150;
const MIN_SIMILARITY = 0.4;

interface Token {
  text: string;
  start: number;
}

function tokenize(text: string): Token[] {
  return Array.from(text.matchAll(TOKEN_RE), (m) => ({ text: m[0], start: m.index ?? 0 }));
}

/** Longest common subsequence of two token lists, as the matched index pairs. */
function commonTokens(a: Token[], b: Token[]): Array<[number, number]> {
  const table: number[][] = Array.from({ length: a.length + 1 }, () => new Array<number>(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) {
    for (let j = b.length - 1; j >= 0; j--) {
      table[i][j] = a[i].text === b[j].text ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
    }
  }
  const pairs: Array<[number, number]> = [];
  let i = 0;
  let j = 0;
  while (i < a.length && j < b.length) {
    if (a[i].text === b[j].text) {
      pairs.push([i, j]);
      i++;
      j++;
    } else if (table[i + 1][j] >= table[i][j + 1]) {
      i++;
    } else {
      j++;
    }
  }
  return pairs;
}

/** Character ranges of the tokens that were not matched. Neighbouring changes join into one range. */
function rangesOf(tokens: Token[], matched: Set<number>): Array<[number, number]> {
  const ranges: Array<[number, number]> = [];
  let open: [number, number] | null = null;
  tokens.forEach((token, index) => {
    const end = token.start + token.text.length;
    const blank = /^\s+$/.test(token.text);
    if (matched.has(index)) {
      open = null;
    } else if (open && (blank || open[1] === token.start)) {
      if (!blank) open[1] = end;
    } else if (!blank) {
      open = [token.start, end];
      ranges.push(open);
    }
  });
  return mergeNearby(ranges, tokens);
}

/** Joins ranges that are only separated by a bit of punctuation, so `user:password` reads as one change. */
function mergeNearby(ranges: Array<[number, number]>, tokens: Token[]): Array<[number, number]> {
  const text = tokens.map((token) => token.text).join("");
  const merged: Array<[number, number]> = [];
  for (const range of ranges) {
    const last = merged[merged.length - 1];
    if (last && /^[\s:._/-]{0,2}$/.test(text.slice(last[1], range[0]))) last[1] = range[1];
    else merged.push([range[0], range[1]]);
  }
  return merged;
}

/** Fills `emphasis` on removed/added lines that are edits of each other (the changed words). */
function markChangedWords(lines: DiffLine[]): void {
  let index = 0;
  while (index < lines.length) {
    if (lines[index].kind !== "del") {
      index++;
      continue;
    }
    const removedStart = index;
    while (index < lines.length && lines[index].kind === "del") index++;
    const addedStart = index;
    while (index < lines.length && lines[index].kind === "add") index++;
    const removed = lines.slice(removedStart, addedStart);
    const added = lines.slice(addedStart, index);
    if (removed.length === 0 || added.length === 0) continue;
    if (removed.length > MAX_PAIRING_RUN || added.length > MAX_PAIRING_RUN) continue;
    const sameSize = removed.length === added.length;
    let nextAdded = 0;
    for (const before of removed) {
      if (before.text.length > MAX_WORD_DIFF_CHARS) {
        if (sameSize) nextAdded++;
        continue;
      }
      const tokensBefore = tokenize(before.text);
      // Same-size blocks pair up line by line; otherwise take the most similar later line.
      const candidates = sameSize ? [nextAdded] : added.map((_, k) => k).filter((k) => k >= nextAdded);
      let best: { k: number; ratio: number; pairs: Array<[number, number]>; tokensAfter: Token[] } | null = null;
      for (const k of candidates) {
        const after = added[k];
        if (!after || after.text.length > MAX_WORD_DIFF_CHARS) continue;
        const tokensAfter = tokenize(after.text);
        const pairs = commonTokens(tokensBefore, tokensAfter);
        // Spaces match in almost any two lines, so only real tokens count towards similarity.
        const words = (tokens: Token[]) => tokens.filter((token) => !/^\s+$/.test(token.text)).length;
        const matchedWords = pairs.filter(([i]) => !/^\s+$/.test(tokensBefore[i].text)).length;
        const total = words(tokensBefore) + words(tokensAfter);
        const ratio = total === 0 ? 0 : (2 * matchedWords) / total;
        if (!best || ratio > best.ratio) best = { k, ratio, pairs, tokensAfter };
      }
      if (sameSize) nextAdded++;
      if (!best || best.ratio < MIN_SIMILARITY) continue;
      const after = added[best.k];
      const emphasisBefore = rangesOf(tokensBefore, new Set(best.pairs.map((p) => p[0])));
      const emphasisAfter = rangesOf(best.tokensAfter, new Set(best.pairs.map((p) => p[1])));
      if (emphasisBefore.length) before.emphasis = emphasisBefore;
      if (emphasisAfter.length) after.emphasis = emphasisAfter;
      if (!sameSize) nextAdded = best.k + 1;
    }
  }
}

export function splitPath(path: string): { dir: string; name: string } {
  const index = path.lastIndexOf("/");
  return index < 0 ? { dir: "", name: path } : { dir: path.slice(0, index + 1), name: path.slice(index + 1) };
}

/** A diff is "large" once reading it all at once stops being practical. */
export function isLargeDiff(fileCount: number, additions: number, deletions: number): boolean {
  return fileCount > 10 || additions + deletions > 600;
}
