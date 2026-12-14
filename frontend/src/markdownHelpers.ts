const RAW_LATEX_COMMAND_RE =
  /(?:\\times|\\approx|\\frac|\\sqrt|\\sum|\\cdot|\\leq|\\geq|\\neq|\\infty|\\pm)(?![A-Za-z])/;

function isIdentifierOrEscapeOrBang(ch: string | undefined): boolean {
  if (!ch) return false;
  return ch === "\\" || ch === "!" || /[A-Za-z0-9_]/.test(ch);
}

function isOnOwnLine(text: string, start: number, end: number): boolean {
  let left = start - 1;
  while (left >= 0 && (text[left] === " " || text[left] === "\t")) {
    left -= 1;
  }
  const atLineStart = left < 0 || text[left] === "\n";

  let right = end;
  while (right < text.length && (text[right] === " " || text[right] === "\t")) {
    right += 1;
  }
  const atLineEnd = right >= text.length || text[right] === "\n" || text[right] === "\r";

  return atLineStart && atLineEnd;
}

function normalizeProseSegment(prose: string): string {
  // 1. Convert \[ ... \] (single-line or multi-line) -> $$ ... $$
  let out = prose.replace(/\\\[([\s\S]*?)\\\]/g, (_match, inner: string) => {
    const trimmed = inner.trim();
    if (!trimmed) return _match;
    return trimmed.includes("\n") ? `$$\n${trimmed}\n$$` : `$$${trimmed}$$`;
  });

  // 2. Convert \( ... \) -> $ ... $
  out = out.replace(/\\\(([\s\S]*?)\\\)/g, (_match, inner: string) => {
    const trimmed = inner.trim();
    if (!trimmed) return _match;
    return `$${trimmed}$`;
  });

  // 3. Safely convert raw [ ... ] only when it contains explicit LaTeX math commands
  // and is not a Markdown link [text](url), reference link [text][ref], image ![alt](url),
  // escaped bracket \[...\], or array indexing like arr[i].
  out = out.replace(/\[([^\[\]]+)\]/g, (match, inner: string, offset: number, full: string) => {
    const prevChar = offset > 0 ? full[offset - 1] : undefined;
    const nextChar = offset + match.length < full.length ? full[offset + match.length] : undefined;

    if (isIdentifierOrEscapeOrBang(prevChar)) {
      return match;
    }
    if (nextChar === "(" || nextChar === "[") {
      return match;
    }
    if (!RAW_LATEX_COMMAND_RE.test(inner)) {
      return match;
    }

    const trimmed = inner.trim();
    if (!trimmed) return match;

    if (trimmed.includes("\n")) {
      return `$$\n${trimmed}\n$$`;
    }
    if (isOnOwnLine(full, offset, offset + match.length)) {
      return `$$${trimmed}$$`;
    }
    return `$${trimmed}$`;
  });

  return out;
}

function findFenceClose(markdown: string, searchFrom: number, fenceChar: string, fenceLen: number): number {
  let pos = searchFrom;
  while (pos < markdown.length) {
    const lineEnd = markdown.indexOf("\n", pos);
    const actualEnd = lineEnd === -1 ? markdown.length : lineEnd + 1;
    const line = markdown.slice(pos, lineEnd === -1 ? markdown.length : lineEnd).replace(/\r$/, "");
    const closeMatch = new RegExp(`^ {0,3}${fenceChar}{${fenceLen},}[ \\t]*$`).exec(line);
    if (closeMatch) {
      return actualEnd;
    }
    pos = actualEnd;
  }
  return markdown.length;
}

/**
 * Normalizes LaTeX delimiters (`\[...\]`, `\(...\)`, and unambiguous raw `[...]`
 * containing LaTeX math commands) to `$$...$$` / `$...$` while leaving fenced code
 * blocks, inline code spans, Markdown links, and array indexing untouched.
 */
export function normalizeLatexDelimiters(markdown: string): string {
  if (!markdown) return markdown;

  const segments: string[] = [];
  let proseStart = 0;
  let i = 0;

  while (i < markdown.length) {
    const atLineStart = i === 0 || markdown[i - 1] === "\n";
    if (atLineStart) {
      const rest = markdown.slice(i);
      const fenceMatch = /^( {0,3})(`{3,}|~{3,})([^\n]*)/.exec(rest);
      if (fenceMatch) {
        const fenceStr = fenceMatch[2];
        const fenceChar = fenceStr[0];
        const info = fenceMatch[3] ?? "";
        // CommonMark: backtick code fence info strings cannot contain backticks
        if (fenceChar === "~" || !info.includes("`")) {
          if (i > proseStart) {
            segments.push(normalizeProseSegment(markdown.slice(proseStart, i)));
          }
          const firstNewline = markdown.indexOf("\n", i);
          const blockStartAfterHeader = firstNewline === -1 ? markdown.length : firstNewline + 1;
          const blockEnd = findFenceClose(markdown, blockStartAfterHeader, fenceChar, fenceStr.length);
          segments.push(markdown.slice(i, blockEnd));
          i = blockEnd;
          proseStart = i;
          continue;
        }
      }
    }

    if (markdown[i] === "`") {
      let tickLen = 1;
      while (i + tickLen < markdown.length && markdown[i + tickLen] === "`") {
        tickLen += 1;
      }
      // Search for matching closing run of exact tickLen backticks
      let j = i + tickLen;
      let foundClose = -1;
      while (j < markdown.length) {
        if (markdown[j] === "`") {
          let closeLen = 1;
          while (j + closeLen < markdown.length && markdown[j + closeLen] === "`") {
            closeLen += 1;
          }
          if (closeLen === tickLen) {
            foundClose = j + closeLen;
            break;
          }
          j += closeLen;
        } else {
          j += 1;
        }
      }

      if (foundClose !== -1) {
        if (i > proseStart) {
          segments.push(normalizeProseSegment(markdown.slice(proseStart, i)));
        }
        segments.push(markdown.slice(i, foundClose));
        i = foundClose;
        proseStart = i;
        continue;
      }

      i += tickLen;
      continue;
    }

    i += 1;
  }

  if (proseStart < markdown.length) {
    segments.push(normalizeProseSegment(markdown.slice(proseStart)));
  }

  return segments.join("");
}
