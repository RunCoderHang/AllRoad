"use client";

function escapeHtml(input: string): string {
  return input
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function inline(text: string): string {
  return escapeHtml(text)
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\n/g, "<br/>");
}

/** 轻量安全 Markdown 渲染：代码块 / 行内代码 / 粗体 / 换行（先转义 HTML 防 XSS）。 */
export function renderMarkdown(src: string): string {
  const blocks = src.split(/```/);
  const html: string[] = [];
  blocks.forEach((block, idx) => {
    if (idx % 2 === 1) {
      const lines = block.split("\n");
      const first = lines[0]?.trim() || "";
      const hasLang = /^[a-zA-Z0-9_+-]+$/.test(first);
      const code = hasLang ? lines.slice(1).join("\n") : block;
      const lang = hasLang ? `<span class="code-lang">${escapeHtml(first)}</span>` : "";
      html.push(`<pre class="codeblock">${lang}<code>${escapeHtml(code)}</code></pre>`);
    } else if (block) {
      html.push(`<p>${inline(block.trim())}</p>`);
    }
  });
  return html.join("");
}
