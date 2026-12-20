import type { Metadata } from "next";
import Link from "next/link";
import { DocsHeader } from "@/components/docs/header";
import "./docs.css";

export const metadata: Metadata = {
  title: { default: "Documentação Tavat", template: "%s · Documentação Tavat" },
  description: "Tudo o que a Tavat faz: escalas 5x2, marketplace de profissionais, planos, segurança e API.",
  alternates: { types: { "text/plain": "/docs/llms.txt" } },
};

// Aplica o tema salvo antes de pintar a tela (evita piscar).
const THEME = `try{var t=localStorage.getItem('tavat.docs.theme')||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light');document.documentElement.dataset.docsTheme=t}catch(e){}`;

export default function DocsLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="dx">
      <script dangerouslySetInnerHTML={{ __html: THEME }} />
      <link rel="preconnect" href="https://fonts.googleapis.com" />
      <link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500&display=swap" />
      <a href="#conteudo" className="dx-skip">Pular para o conteúdo</a>
      <DocsHeader />
      <div id="conteudo" className="dx-main">{children}</div>
      <footer className="dx-foot">
        <div className="dx-foot-in">
          <span className="dx-brand-f">TAVAT</span>
          <Link href="/docs/novidades">Novidades</Link>
          <Link href="/docs/seguranca">Segurança e LGPD</Link>
          <a href="/api/reference">API (Scalar)</a>
          <a href="/api/docs">Swagger</a>
          <a href="/docs/llms.txt">/llms.txt</a>
          <span className="dx-sp" />
          <span>Conteúdo revisado pelo time Tavat. Viu algo errado? Pergunte à IA e registre.</span>
        </div>
      </footer>
    </div>
  );
}
