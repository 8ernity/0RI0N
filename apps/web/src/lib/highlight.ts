/** Small per-line syntax colouring for the Changes panel. No dependencies, no multi-line state. */

export interface Token {
  text: string;
  color?: string;
}

const COLORS = {
  comment: "#7F9A6F",
  string: "#D9A27E",
  number: "#B5CEA8",
  keyword: "#C79BE8",
  key: "#7DB4F5",
} as const;

const HASH_COMMENT = new Set(["py", "yml", "yaml", "sh", "bash", "zsh", "toml", "rb", "env", "conf", "dockerfile"]);
const SLASH_COMMENT = new Set([
  "js", "jsx", "ts", "tsx", "mjs", "cjs", "java", "c", "h", "cpp", "cs", "go", "rs", "kt", "swift", "php", "scss", "css",
]);
const YAML_KEYS = new Set(["yml", "yaml"]);

const KEYWORDS: Record<string, string[]> = {
  py: ["def", "class", "import", "from", "return", "if", "elif", "else", "for", "while", "with", "as", "try", "except", "finally", "raise", "assert", "in", "not", "and", "or", "is", "None", "True", "False", "lambda", "yield", "async", "await", "pass"],
  js: ["const", "let", "var", "function", "return", "if", "else", "for", "while", "import", "from", "export", "default", "class", "new", "await", "async", "try", "catch", "finally", "throw", "typeof", "null", "true", "false", "undefined", "interface", "type", "extends"],
  yaml: ["true", "false", "null", "yes", "no"],
  go: ["func", "package", "import", "return", "if", "else", "for", "range", "struct", "type", "var", "const", "nil", "true", "false"],
  rs: ["fn", "pub", "let", "mut", "use", "struct", "impl", "return", "if", "else", "for", "while", "match", "true", "false"],
  java: ["public", "private", "static", "void", "class", "new", "return", "if", "else", "for", "while", "import", "package", "null", "true", "false"],
};

const KEYWORD_GROUP: Record<string, string> = {
  py: "py", rb: "py",
  js: "js", jsx: "js", ts: "js", tsx: "js", mjs: "js", cjs: "js", json: "yaml",
  yml: "yaml", yaml: "yaml", toml: "yaml",
  go: "go", rs: "rs",
  java: "java", kt: "java", cs: "java", c: "java", cpp: "java", h: "java", php: "java",
};

const NEVER = "((?!))";
const cache = new Map<string, RegExp>();

function extensionOf(path: string): string {
  const name = path.slice(path.lastIndexOf("/") + 1).toLowerCase();
  if (name === "dockerfile") return "dockerfile";
  const dot = name.lastIndexOf(".");
  return dot < 0 ? "" : name.slice(dot + 1);
}

function patternFor(ext: string): RegExp {
  const cached = cache.get(ext);
  if (cached) return cached;
  const comment = HASH_COMMENT.has(ext) ? "(#.*$)" : SLASH_COMMENT.has(ext) ? "(\\/\\/.*$)" : NEVER;
  const string = "(\"(?:[^\"\\\\]|\\\\.)*\"|'(?:[^'\\\\]|\\\\.)*'|`(?:[^`\\\\]|\\\\.)*`)";
  const number = "(\\b\\d+(?:\\.\\d+)?\\b)";
  const words = KEYWORDS[KEYWORD_GROUP[ext] ?? ""];
  const keyword = words ? `(\\b(?:${words.join("|")})\\b)` : NEVER;
  const key = YAML_KEYS.has(ext) ? "((?<![\\w.-])[A-Za-z_][\\w.-]*(?=\\s*:(?:\\s|$)))" : NEVER;
  const pattern = new RegExp([comment, string, number, keyword, key].join("|"), "g");
  cache.set(ext, pattern);
  return pattern;
}

const GROUP_COLORS = [COLORS.comment, COLORS.string, COLORS.number, COLORS.keyword, COLORS.key];

/** Splits one line of code into coloured pieces. Long lines are returned as plain text. */
export function highlightLine(text: string, path: string): Token[] {
  if (!text || text.length > 500) return [{ text }];
  const pattern = patternFor(extensionOf(path));
  const tokens: Token[] = [];
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    const start = match.index ?? 0;
    if (!match[0]) continue;
    if (start > last) tokens.push({ text: text.slice(last, start) });
    const group = match.findIndex((value, index) => index > 0 && value !== undefined) - 1;
    tokens.push({ text: match[0], color: GROUP_COLORS[group] });
    last = start + match[0].length;
  }
  if (last < text.length) tokens.push({ text: text.slice(last) });
  return tokens.length ? tokens : [{ text }];
}

export interface EmphasisToken extends Token {
  /** True for the part of the line that differs from its partner line. */
  changed?: boolean;
}

/** Splits coloured tokens at the edges of the changed ranges so those parts can get a stronger background. */
export function applyEmphasis(tokens: Token[], ranges: Array<[number, number]> | undefined): EmphasisToken[] {
  if (!ranges || ranges.length === 0) return tokens;
  const out: EmphasisToken[] = [];
  let offset = 0;
  for (const token of tokens) {
    const end = offset + token.text.length;
    let cursor = offset;
    for (const [from, to] of ranges) {
      if (to <= cursor || from >= end) continue;
      const start = Math.max(from, cursor);
      const stop = Math.min(to, end);
      if (start > cursor) out.push({ text: token.text.slice(cursor - offset, start - offset), color: token.color });
      out.push({ text: token.text.slice(start - offset, stop - offset), color: token.color, changed: true });
      cursor = stop;
    }
    if (cursor < end) out.push({ text: token.text.slice(cursor - offset), color: token.color });
    offset = end;
  }
  return out;
}