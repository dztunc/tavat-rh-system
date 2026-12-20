"use client";

// Exemplos ao vivo da documentação. Tudo roda no navegador: nada é enviado para a Tavat.
import { useMemo, useState } from "react";
import { DIcon } from "./icons";

const brl = (v: number) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

export function Live({ name }: { name: string }) {
  const C = { "calc-marketplace": CalcMarketplace, "escala-5x2": Escala5x2, "csv-tester": CsvTester }[name];
  if (!C) return null;
  return (
    <section className="dx-live" aria-label="Exemplo ao vivo">
      <div className="dx-live-tag"><DIcon name="bolt" size={14} />Exemplo ao vivo · roda só no seu navegador</div>
      <C />
    </section>
  );
}

// ---------------------------------------------------------------- custo de vagas
function CalcMarketplace() {
  const [rate, setRate] = useState(160);
  const [slots, setSlots] = useState(4);
  const [days, setDays] = useState(4);
  const n = Math.max(0, slots) * Math.max(0, days);
  const diarias = n * Math.max(0, rate);
  const fee = diarias * 0.15;
  return (
    <div className="dx-live-grid">
      <div className="dx-form">
        <label>Diária por profissional (R$)<input type="number" min={0} step={10} value={rate} onChange={(e) => setRate(+e.target.value)} /></label>
        <label>Pessoas por dia<input type="number" min={0} max={200} value={slots} onChange={(e) => setSlots(+e.target.value)} /></label>
        <label>Dias com lacuna no mês<input type="number" min={0} max={31} value={days} onChange={(e) => setDays(+e.target.value)} /></label>
      </div>
      <div className="dx-result">
        <div><span>Diárias ({n})</span><b>{brl(diarias)}</b></div>
        <div><span>15% Tavat</span><b>{brl(fee)}</b></div>
        <div className="tot"><span>Estimativa do mês</span><b>{brl(diarias + fee)}</b></div>
        <p>É a mesma conta do Planejamento 5x2 (diárias + 15%). Hoje nenhum valor é cobrado pela plataforma: o pagamento ainda é combinado fora dela.</p>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- folgas 5x2
const WD = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

function Escala5x2() {
  const [people, setPeople] = useState(8);
  const [sunday, setSunday] = useState(false);
  const [min, setMin] = useState(5);
  const grid = useMemo(() => {
    const open = sunday ? [0, 1, 2, 3, 4, 5, 6] : [0, 1, 2, 3, 4, 5];
    const extra = 2 - (7 - open.length);
    return Array.from({ length: Math.max(1, Math.min(people, 40)) }, (_, p) => {
      const off = new Set<number>(sunday ? [] : [6]);
      for (let k = 0; k < extra; k++) off.add(open[(p * extra + k * Math.ceil(open.length / 2)) % open.length]);
      // garante 2 folgas mesmo se a conta caiu no mesmo dia
      for (let d = 0; off.size < 2; d++) off.add(open[(p + d) % open.length]);
      return WD.map((_, d) => !off.has(d));
    });
  }, [people, sunday]);
  const cov = WD.map((_, d) => grid.filter((r) => r[d]).length);
  return (
    <div>
      <div className="dx-form row">
        <label>Pessoas na equipe<input type="number" min={2} max={40} value={people} onChange={(e) => setPeople(+e.target.value)} /></label>
        <label>Mínimo por dia<input type="number" min={0} max={40} value={min} onChange={(e) => setMin(+e.target.value)} /></label>
        <label className="ck"><input type="checkbox" checked={sunday} onChange={(e) => setSunday(e.target.checked)} />Abre no domingo</label>
      </div>
      <div className="dx-table-wrap">
        <table className="dx-week">
          <thead><tr><th scope="col">Pessoa</th>{WD.map((d) => <th key={d} scope="col">{d}</th>)}</tr></thead>
          <tbody>
            {grid.slice(0, 12).map((r, i) => (
              <tr key={i}><th scope="row">Pessoa {i + 1}</th>{r.map((w, d) => <td key={d}><span className={w ? "w" : "f"}>{w ? "T" : "F"}</span></td>)}</tr>
            ))}
            {grid.length > 12 && <tr><th scope="row" colSpan={8} className="more">+ {grid.length - 12} pessoas no mesmo padrão</th></tr>}
            <tr className="cov"><th scope="row">Cobertura</th>{cov.map((c, d) => {
              const closed = !sunday && d === 6;
              return <td key={d} className={!closed && c < min ? "bad" : ""}>{closed ? "fechado" : c}</td>;
            })}</tr>
          </tbody>
        </table>
      </div>
      <p className="dx-live-note">Uma semana ilustrativa: cada pessoa trabalha 5 dias e folga 2. O motor de verdade também
        considera ausências, domingos de folga, dias seguidos e o histórico; dias abaixo do mínimo (em vermelho) viram lacunas.</p>
    </div>
  );
}

// ---------------------------------------------------------------- testador de CSV
const COLUMNS = ["cpf", "nome", "email", "telefone", "matricula", "cargo", "data_admissao", "cnpj_empresa", "unidade", "departamento", "equipe"];
const SAMPLE = `cpf;nome;email;cargo;unidade;departamento;equipe
529.982.247-25;Ana Souza;ana@exemplo.com;Vendedora;Loja Goiânia;Vendas;Salão
111.111.111-11;Bruno Lima;bruno@;Caixa;Loja Goiânia;Vendas;Caixas
;Carla Dias;;Recepção;Loja Goiânia;;`;

const key = (h: string) => h.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");

function validCpf(raw: string) {
  const c = raw.replace(/\D/g, "");
  if (c.length !== 11 || /^(\d)\1{10}$/.test(c)) return false;
  const dv = (len: number) => {
    let s = 0;
    for (let i = 0; i < len; i++) s += +c[i] * (len + 1 - i);
    const r = (s * 10) % 11;
    return r === 10 ? 0 : r;
  };
  return dv(9) === +c[9] && dv(10) === +c[10];
}

function splitCsv(line: string, sep: string): string[] {
  const out: string[] = [];
  let cur = "", q = false;
  for (let i = 0; i < line.length; i++) {
    const ch = line[i];
    if (q) {
      if (ch === '"' && line[i + 1] === '"') { cur += '"'; i++; }
      else if (ch === '"') q = false;
      else cur += ch;
    } else if (ch === '"') q = true;
    else if (ch === sep) { out.push(cur); cur = ""; }
    else cur += ch;
  }
  out.push(cur);
  return out;
}

function checkCsv(text: string) {
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/);
  if (!text.trim()) return { ok: 0, errors: [{ line: 0, message: "Arquivo vazio" }], headers: [] as string[], unknown: [] as string[] };
  const sep = (lines[0].match(/;/g)?.length ?? 0) >= (lines[0].match(/,/g)?.length ?? 0) ? ";" : ",";
  const headers = splitCsv(lines[0], sep).map(key);
  const missing = ["cpf", "nome"].filter((c) => !headers.includes(c));
  if (missing.length) return { ok: 0, errors: [{ line: 1, message: `Colunas obrigatórias ausentes: ${missing.join(", ")}` }], headers, unknown: [] };
  const unknown = headers.filter((h) => h && !COLUMNS.includes(h));
  const errors: { line: number; message: string }[] = [];
  const seen = new Map<string, number>();
  let ok = 0;
  lines.slice(1).forEach((l, idx) => {
    const line = idx + 2;
    const vals = splitCsv(l, sep);
    if (!vals.some((v) => v.trim())) return;
    const rec: Record<string, string> = {};
    headers.forEach((h, i) => { rec[h] = (vals[i] ?? "").trim(); });
    const p: string[] = [];
    const cpf = (rec.cpf ?? "").replace(/\D/g, "");
    if (!validCpf(cpf)) p.push("CPF inválido");
    else if (seen.has(cpf)) p.push(`CPF repetido (linha ${seen.get(cpf)})`);
    if (!rec.nome) p.push("Nome vazio");
    if (rec.email && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(rec.email)) p.push("E-mail inválido");
    if (rec.data_admissao && !/^(\d{2}\/\d{2}\/\d{4}|\d{4}-\d{2}-\d{2})$/.test(rec.data_admissao)) p.push("Data de admissão inválida (use dd/mm/aaaa)");
    const cnpj = (rec.cnpj_empresa ?? "").replace(/\D/g, "");
    if (cnpj && cnpj.length !== 14) p.push("CNPJ da empresa inválido");
    const org = [rec.unidade, rec.departamento, rec.equipe].map((v) => v ?? "");
    if (org.some(Boolean) && !org.every(Boolean)) p.push("Informe unidade, departamento e equipe juntos");
    if (p.length) errors.push({ line, message: p.join("; ") });
    else { seen.set(cpf, line); ok++; }
  });
  return { ok, errors, headers, unknown };
}

function CsvTester() {
  const [text, setText] = useState(SAMPLE);
  const r = useMemo(() => checkCsv(text), [text]);
  return (
    <div>
      <div className="dx-form row">
        <label className="file">Abrir um arquivo .csv
          <input type="file" accept=".csv,text/csv" onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            const buf = await f.arrayBuffer();
            let t: string;
            try { t = new TextDecoder("utf-8", { fatal: true }).decode(buf); } catch { t = new TextDecoder("latin1").decode(buf); }
            setText(t.split(/\r?\n/).slice(0, 2001).join("\n"));
          }} />
        </label>
        <a className="dx-btn ghost sm" download="modelo-colaboradores.csv"
          href={`data:text/csv;charset=utf-8,${encodeURIComponent("cpf;nome;email;telefone;matricula;cargo;data_admissao;cnpj_empresa;unidade;departamento;equipe\n")}`}>
          <DIcon name="file" size={14} />Baixar modelo
        </a>
      </div>
      <label className="dx-sr" htmlFor="csvbox">Conteúdo do CSV</label>
      <textarea id="csvbox" className="dx-csv" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} rows={7} />
      <div className="dx-csv-res" aria-live="polite">
        <span className={`dx-pill ${r.errors.length ? "bad" : "ok"}`}>
          {r.errors.length ? `${r.errors.length} linha(s) com erro` : "Sem erros"}
        </span>
        <span className="dx-pill">{r.ok} linha(s) válidas</span>
        {r.unknown.length > 0 && <span className="dx-pill warn">Colunas ignoradas: {r.unknown.join(", ")}</span>}
      </div>
      {r.errors.length > 0 && (
        <ul className="dx-csv-err">{r.errors.slice(0, 50).map((e) => <li key={e.line}>Linha {e.line}: {e.message}</li>)}</ul>
      )}
      <p className="dx-live-note">Mesmas regras da importação. A Tavat ainda confere, ao gravar, o CNPJ da empresa e o limite de
        pessoas do plano. Se houver qualquer erro, nada é gravado. Arquivos grandes: só as 2.000 primeiras linhas são testadas aqui.</p>
    </div>
  );
}
