// Minimal, XSS-safe markdown renderer for chat replies.
// Supports: headings, fenced + inline code, bold, italic, links, lists,
// blockquotes, and paragraphs. Input is HTML-escaped before transforming, so
// model output can never inject raw markup.

function escapeHtml(str) {
  return str
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderInline(text) {
  // Protect inline code spans first so bold/italic/link regexes can't reach in.
  const stashed = [];
  const withCode = text.replace(/`([^`\n]+)`/g, (m, code) => {
    stashed.push(`<code>${code}</code>`);
    return `\u0000${stashed.length - 1}\u0000`;
  });

  let out = withCode
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\*([^*]+)\*/g, "<em>$1</em>")
    .replace(
      /\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g,
      (m, label, url) => `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
    );

  out = out.replace(/\u0000(\d+)\u0000/g, (m, i) => stashed[+i]);
  return out;
}

function renderBlock(block) {
  block = block.trim();
  if (!block) return "";

  const heading = block.match(/^(#{1,6})\s+(.+)$/m);
  if (heading) {
    const level = heading[1].length;
    return `<h${level}>${renderInline(heading[2])}</h${level}>`;
  }

  if (block.startsWith("&gt;")) {
    const inner = block
      .split("\n")
      .map((line) => line.replace(/^\s*&gt;\s?/, ""))
      .join("\n");
    return `<blockquote>${renderMarkdown(inner)}</blockquote>`;
  }

  if (/^\s*[-*]\s+/m.test(block)) {
    const items = block
      .split("\n")
      .map((line) => line.replace(/^\s*[-*]\s+/, ""))
      .filter(Boolean);
    return `<ul>${items.map((i) => `<li>${renderInline(i)}</li>`).join("")}</ul>`;
  }

  if (/^\s*\d+\.\s+/m.test(block)) {
    const items = block
      .split("\n")
      .map((line) => line.replace(/^\s*\d+\.\s+/, ""))
      .filter(Boolean);
    return `<ol>${items.map((i) => `<li>${renderInline(i)}</li>`).join("")}</ol>`;
  }

  const lines = block
    .split("\n")
    .map((line) => renderInline(line));
  return `<p>${lines.join("<br>")}</p>`;
}

function renderMarkdown(text) {
  const escaped = escapeHtml(text || "");

  // Stash fenced code blocks so their content is preserved verbatim.
  const fences = [];
  const withFences = escaped.replace(/```([\s\S]*?)```/g, (m, code) => {
    const body = code.trim().replace(/^[a-zA-Z0-9_+-]+\n/, "");
    fences.push(`<pre><code>${body}</code></pre>`);
    return `\u0001${fences.length - 1}\u0001`;
  });

  const blocks = withFences.split(/\n\n+/);
  const html = blocks
    .map((block) => (block.startsWith("\u0001") ? block : renderBlock(block)))
    .join("");

  return html.replace(/\u0001(\d+)\u0001/g, (m, i) => fences[+i]);
}