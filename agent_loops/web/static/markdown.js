// Minimal, dependency-free markdown renderer shared by every page in the
// platform (Week 7-8 showcase, chat, evals). All text is HTML-escaped first,
// so model output and contract text can never inject markup; only http(s)
// links are turned into anchors.
(function () {
  const escapeHtml = (s) => String(s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const inline = (s) => escapeHtml(s)
    .replace(/&lt;br\s*\/?&gt;/gi, "<br>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');

  const isTableRow = (l) => /^\s*\|.*\|\s*$/.test(l);
  const isTableSeparator = (l) => /^\s*\|?(\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?\s*$/.test(l);
  const splitCells = (l) => l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

  function render(md) {
    const lines = String(md || "").replace(/\r/g, "").split("\n");
    let html = "";
    let list = null; // "ul" | "ol"
    let para = [];
    const flushPara = () => { if (para.length) { html += `<p>${para.join("<br>")}</p>`; para = []; } };
    const closeList = () => { if (list) { html += `</${list}>`; list = null; } };

    for (let i = 0; i < lines.length; i++) {
      const line = lines[i];

      if (line.trim().startsWith("```")) {
        flushPara(); closeList();
        let code = "";
        for (i++; i < lines.length && !lines[i].trim().startsWith("```"); i++) code += escapeHtml(lines[i]) + "\n";
        html += `<pre><code>${code}</code></pre>`;
        continue;
      }
      if (isTableRow(line) && isTableSeparator(lines[i + 1] || "")) {
        flushPara(); closeList();
        html += '<div class="table-wrap"><table><thead><tr>' +
          splitCells(line).map((c) => `<th>${inline(c)}</th>`).join("") + "</tr></thead><tbody>";
        for (i += 2; i < lines.length && isTableRow(lines[i]); i++) {
          html += "<tr>" + splitCells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join("") + "</tr>";
        }
        html += "</tbody></table></div>";
        i--;
        continue;
      }
      const heading = line.match(/^(#{1,4})\s+(.*)/);
      const bullet = line.match(/^\s*(?:[-*\u2022])\s+(.*)/);
      const numbered = line.match(/^\s*\d+[.)]\s+(.*)/);

      if (heading) { flushPara(); closeList(); const n = heading[1].length; html += `<h${n}>${inline(heading[2])}</h${n}>`; }
      else if (bullet || numbered) {
        flushPara();
        const kind = bullet ? "ul" : "ol";
        if (list !== kind) { closeList(); html += `<${kind}>`; list = kind; }
        html += `<li>${inline((bullet || numbered)[1])}</li>`;
      }
      else if (line.trim() === "" || /^-{3,}$/.test(line.trim())) { flushPara(); closeList(); }
      else { closeList(); para.push(inline(line)); }
    }
    flushPara(); closeList();
    return html;
  }

  window.Markdown = { render, escapeHtml };
})();
