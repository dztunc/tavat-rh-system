"use client";

import { Fragment, useState, type ReactNode } from "react";
import { DIcon } from "./icons";

// Realce simples: comentários, textos, números, métodos HTTP e palavras-chave.
const TOKEN = /((?<!\S)#[^\n]*|(?<![:\w])\/\/[^\n]*)|("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|\b(GET|POST|PUT|PATCH|DELETE)\b|\b(const|let|await|async|import|from|return|def|print|if|else|for|in|true|false|null|None|True|False|curl)\b|(-?\b\d+(?:\.\d+)?\b)|(\$[A-Z_]+|\{[a-z_]+\})/g;

export function highlight(code: string, lang: string): ReactNode[] {
  if (lang === "text" || lang === "csv") return [code];
  const out: ReactNode[] = [];
  let last = 0, n = 0;
  for (const m of code.matchAll(TOKEN)) {
    const i = m.index ?? 0;
    // "#" só é comentário em bash/python/yaml no começo ou após espaço
    if (m[1]?.startsWith("#") && !["bash", "sh", "python", "py", "yaml"].includes(lang)) continue;
    if (i > last) out.push(code.slice(last, i));
    const cls = m[1] ? "c" : m[2] ? "s" : m[3] ? "m" : m[4] ? "k" : m[5] ? "n" : "v";
    out.push(<span key={n++} className={`hl-${cls}`}>{m[0]}</span>);
    last = i + m[0].length;
  }
  out.push(code.slice(last));
  return out;
}

export function CopyButton({ text, label = "Copiar" }: { text: string | (() => Promise<string>); label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button type="button" className="dx-copy" onClick={async () => {
      try {
        await navigator.clipboard.writeText(typeof text === "string" ? text : await text());
        setDone(true);
        setTimeout(() => setDone(false), 1600);
      } catch { /* sem permissão de área de transferência */ }
    }}>
      <DIcon name={done ? "check" : "copy"} size={14} />{done ? "Copiado" : label}
    </button>
  );
}

export function CodeTabs({ tabs, scalar, single }: {
  tabs: { label: string; lang: string; code: string }[]; scalar?: string; single?: boolean;
}) {
  const [i, setI] = useState(0);
  const tab = tabs[Math.min(i, tabs.length - 1)];
  if (!tab) return null;
  return (
    <div className="dx-code">
      <div className="dx-code-bar" role={single ? undefined : "tablist"}>
        {single
          ? <span className="dx-code-lang">{tab.label || tab.lang || "código"}</span>
          : tabs.map((t, j) => (
            <button key={j} type="button" role="tab" aria-selected={j === i} className={j === i ? "on" : ""}
              onClick={() => setI(j)}>{t.label}</button>
          ))}
        <span className="dx-sp" />
        {scalar && <a href={scalar} target="_blank" rel="noreferrer" className="dx-code-link">Abrir no Scalar</a>}
        <CopyButton text={tab.code} />
      </div>
      <pre role={single ? undefined : "tabpanel"}><code>{highlight(tab.code, tab.lang).map((n, k) => <Fragment key={k}>{n}</Fragment>)}</code></pre>
    </div>
  );
}
