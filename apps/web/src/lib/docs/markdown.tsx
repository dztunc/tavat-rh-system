// Markdown da documentação -> React (no servidor, sem HTML cru).
// Além do markdown comum (títulos, listas, tabelas, citações, código), entende diretivas:
//   :::nota|dica|atencao|planejado|perigo [título]   aviso colorido
//   :::passos                                         passos numerados (cada ### vira um passo)
//   :::codigo [tag MÉTODO /caminho]                    abas de código (cada bloco ``` lang Rótulo)
//   :::api tag MÉTODO /caminho                         cartão do endpoint com link para o Scalar
//   :::cartoes                                        lista de links "- [Título](/docs/x) — texto" em cartões
//   :::live nome                                      exemplo ao vivo (componente do cliente)
import Link from "next/link";
import type { ReactNode } from "react";
import { CodeTabs } from "@/components/docs/code";
import { scalarHref } from "./scalar";
import { Live } from "@/components/docs/live";
import { DIcon } from "@/components/docs/icons";
import { slugify } from "./source";

type Block =
  | { t: "h"; level: number; text: string }
  | { t: "p"; text: string }
  | { t: "code"; lang: string; label: string; code: string }
  | { t: "list"; ordered: boolean; items: Block[][] }
  | { t: "quote"; children: Block[] }
  | { t: "table"; head: string[]; rows: string[][] }
  | { t: "hr" }
  | { t: "dir"; name: string; args: string; children: Block[] };

const LIST_RE = /^(\s{0,3})([-*]|\d+[.)])\s+(.*)$/;

function parse(src: string): Block[] {
  const lines = src.replace(/\r\n/g, "\n").split("\n");
  const out: Block[] = [];
  let i = 0;
  const isBlank = (l: string) => !l.trim();
  const startsBlock = (l: string) =>
    /^(#{1,4}\s|```|:::|>|\||---\s*$)/.test(l) || LIST_RE.test(l);

  while (i < lines.length) {
    const line = lines[i];
    if (isBlank(line)) { i++; continue; }

    if (line.startsWith("```")) {
      const [lang = "", ...label] = line.slice(3).trim().split(/\s+/);
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith("```")) code.push(lines[i++]);
      i++;
      out.push({ t: "code", lang, label: label.join(" ") || lang, code: code.join("\n") });
      continue;
    }

    if (line.startsWith(":::") && line.trim() !== ":::") {
      const m = line.slice(3).trim().match(/^(\S+)\s*(.*)$/)!;
      const inner: string[] = [];
      let depth = 1, fence = false;
      i++;
      while (i < lines.length) {
        const l = lines[i];
        if (l.startsWith("```")) fence = !fence;
        if (!fence && l.startsWith(":::")) {
          if (l.trim() === ":::") { depth--; if (depth === 0) break; }
          else if (m[1] !== "live") depth++;
        }
        inner.push(l);
        i++;
      }
      i++;
      out.push({ t: "dir", name: m[1], args: m[2], children: parse(inner.join("\n")) });
      continue;
    }

    const h = line.match(/^(#{1,4})\s+(.+)$/);
    if (h) { out.push({ t: "h", level: h[1].length, text: h[2].trim() }); i++; continue; }

    if (/^---\s*$/.test(line)) { out.push({ t: "hr" }); i++; continue; }

    if (line.startsWith(">")) {
      const q: string[] = [];
      while (i < lines.length && lines[i].startsWith(">")) q.push(lines[i++].replace(/^>\s?/, ""));
      out.push({ t: "quote", children: parse(q.join("\n")) });
      continue;
    }

    if (line.startsWith("|") && i + 1 < lines.length && /^\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = cells(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].startsWith("|")) rows.push(cells(lines[i++]));
      out.push({ t: "table", head, rows });
      continue;
    }

    const li = line.match(LIST_RE);
    if (li) {
      const ordered = /\d/.test(li[2]);
      const items: Block[][] = [];
      while (i < lines.length) {
        const m = lines[i].match(LIST_RE);
        if (!m || m[1].length > 1 || /\d/.test(m[2]) !== ordered) break;
        const buf = [m[3]];
        i++;
        while (i < lines.length) {
          const l = lines[i];
          if (isBlank(l)) {
            if (i + 1 < lines.length && /^\s{2,}\S/.test(lines[i + 1])) { buf.push(""); i++; continue; }
            break;
          }
          const n = l.match(LIST_RE);
          if (n && n[1].length <= 1) break;
          if (!/^\s/.test(l) && startsBlock(l)) break;
          buf.push(l.replace(/^\s{1,4}/, ""));
          i++;
        }
        items.push(parse(buf.join("\n")));
        if (i < lines.length && isBlank(lines[i])) {
          const nx = lines[i + 1]?.match(LIST_RE);
          if (nx && nx[1].length <= 1 && /\d/.test(nx[2]) === ordered) { i++; continue; }
          break;
        }
      }
      out.push({ t: "list", ordered, items });
      continue;
    }

    const para: string[] = [];
    while (i < lines.length && !isBlank(lines[i]) && !(para.length && startsBlock(lines[i]))) para.push(lines[i++]);
    out.push({ t: "p", text: para.join(" ") });
  }
  return out;
}

// ---------------------------------------------------------------- inline
const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\[\[[^\]]+\]\])|(\[[^\]]+\]\([^)\s]+\))|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)/;

export function inline(text: string, key = "i"): ReactNode[] {
  const out: ReactNode[] = [];
  let rest = text, n = 0;
  while (rest) {
    const m = rest.match(INLINE);
    if (!m || m.index === undefined) { out.push(rest); break; }
    if (m.index) out.push(rest.slice(0, m.index));
    const tok = m[0], k = `${key}-${n++}`;
    if (m[1]) out.push(<code key={k}>{tok.slice(1, -1)}</code>);
    else if (m[2]) out.push(<strong key={k}>{inline(tok.slice(2, -2), k)}</strong>);
    else if (m[3]) out.push(<kbd key={k}>{tok.slice(2, -2)}</kbd>);
    else if (m[4]) {
      const [, label, href] = tok.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/)!;
      out.push(href.startsWith("/docs")
        ? <Link key={k} href={href}>{inline(label, k)}</Link>
        : <a key={k} href={href} {...(/^https?:/.test(href) ? { target: "_blank", rel: "noreferrer" } : {})}>{inline(label, k)}</a>);
    } else out.push(<em key={k}>{inline(tok.slice(1, -1), k)}</em>);
    rest = rest.slice(m.index + tok.length);
  }
  return out;
}

// ---------------------------------------------------------------- blocos
const CALLOUT: Record<string, { cls: string; icon: string; title: string }> = {
  nota: { cls: "info", icon: "info", title: "Nota" },
  dica: { cls: "ok", icon: "check", title: "Dica" },
  atencao: { cls: "warn", icon: "alert", title: "Atenção" },
  planejado: { cls: "plan", icon: "clock", title: "Ainda não é possível hoje" },
  perigo: { cls: "bad", icon: "alert", title: "Cuidado" },
};

const METHOD_CLS: Record<string, string> = { GET: "get", POST: "post", PUT: "put", PATCH: "patch", DELETE: "del" };

function textOf(blocks: Block[]): string {
  return blocks.map((b) => ("text" in b ? b.text : "")).join(" ");
}

function renderDir(b: Extract<Block, { t: "dir" }>, k: string): ReactNode {
  if (CALLOUT[b.name]) {
    const c = CALLOUT[b.name];
    return (
      <aside key={k} className={`dx-callout ${c.cls}`}>
        <DIcon name={c.icon} size={18} />
        <div><b className="dx-callout-t">{b.args || c.title}</b>{render(b.children, k)}</div>
      </aside>
    );
  }
  if (b.name === "passos") {
    const steps: { title: string; body: Block[] }[] = [];
    for (const c of b.children) {
      if (c.t === "h" && c.level === 3) steps.push({ title: c.text, body: [] });
      else if (steps.length) steps[steps.length - 1].body.push(c);
    }
    return (
      <ol key={k} className="dx-steps">
        {steps.map((s, i) => (
          <li key={i}>
            <span className="dx-step-n" aria-hidden="true">{i + 1}</span>
            <div className="dx-step-b">
              <h3 id={slugify(s.title)}>{inline(s.title, `${k}-${i}`)}</h3>
              {render(s.body, `${k}-${i}`)}
            </div>
          </li>
        ))}
      </ol>
    );
  }
  if (b.name === "codigo") {
    const tabs = b.children.filter((c): c is Extract<Block, { t: "code" }> => c.t === "code")
      .map((c) => ({ label: c.label, lang: c.lang, code: c.code }));
    const [tag, method, p] = b.args.split(/\s+/);
    return <CodeTabs key={k} tabs={tabs} scalar={tag && method && p ? scalarHref(tag, method, p) : undefined} />;
  }
  if (b.name === "api") {
    const [tag, method, p] = b.args.split(/\s+/);
    return (
      <a key={k} className="dx-endpoint" href={scalarHref(tag, method, p)} target="_blank" rel="noreferrer">
        <span className={`dx-method ${METHOD_CLS[method] ?? ""}`}>{method}</span>
        <span className="dx-endpoint-b">
          <code>/api{p}</code>
          {b.children.length > 0 && <span>{inline(textOf(b.children), k)}</span>}
        </span>
        <span className="dx-endpoint-go">Scalar <DIcon name="ext" size={14} /></span>
      </a>
    );
  }
  if (b.name === "cartoes") {
    const items = b.children.flatMap((c) => (c.t === "list" ? c.items : []));
    return (
      <div key={k} className="dx-cards">
        {items.map((it, i) => {
          const raw = textOf(it);
          const m = raw.match(/^\[([^\]]+)\]\(([^)]+)\)\s*[—-]?\s*(.*)$/);
          if (!m) return null;
          return (
            <Link key={i} href={m[2]} className="dx-card">
              <b>{m[1]}</b><span>{inline(m[3], `${k}-${i}`)}</span>
              <span className="dx-card-go">Abrir <DIcon name="arrow" size={14} /></span>
            </Link>
          );
        })}
      </div>
    );
  }
  if (b.name === "live") return <Live key={k} name={b.args.trim()} />;
  return <div key={k}>{render(b.children, k)}</div>;
}

export function render(blocks: Block[], key = "b"): ReactNode[] {
  return blocks.map((b, i) => {
    const k = `${key}.${i}`;
    switch (b.t) {
      case "h": {
        const id = slugify(b.text);
        if (b.level <= 2) return <h2 key={k} id={id}><a href={`#${id}`} className="dx-anchor">{inline(b.text, k)}</a></h2>;
        if (b.level === 3) return <h3 key={k} id={id}>{inline(b.text, k)}</h3>;
        return <h4 key={k}>{inline(b.text, k)}</h4>;
      }
      case "p": return <p key={k}>{inline(b.text, k)}</p>;
      case "code": return <CodeTabs key={k} tabs={[{ label: b.label, lang: b.lang, code: b.code }]} single />;
      case "list": {
        const items = b.items.map((it, j) => (
          <li key={j}>{it.length === 1 && it[0].t === "p" ? inline(it[0].text, `${k}-${j}`) : render(it, `${k}-${j}`)}</li>
        ));
        return b.ordered ? <ol key={k} className="dx-ol">{items}</ol> : <ul key={k} className="dx-ul">{items}</ul>;
      }
      case "quote": return <blockquote key={k}>{render(b.children, k)}</blockquote>;
      case "table":
        return (
          <div key={k} className="dx-table-wrap">
            <table className="dx-table">
              <thead><tr>{b.head.map((c, j) => <th key={j} scope="col">{inline(c, `${k}h${j}`)}</th>)}</tr></thead>
              <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, x) => <td key={x}>{inline(c, `${k}r${j}${x}`)}</td>)}</tr>)}</tbody>
            </table>
          </div>
        );
      case "hr": return <hr key={k} />;
      case "dir": return renderDir(b, k);
    }
  });
}

export function Markdown({ source }: { source: string }) {
  return <>{render(parse(source))}</>;
}
