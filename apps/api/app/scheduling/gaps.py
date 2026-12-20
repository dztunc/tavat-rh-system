"""Tipos de lacuna da escala (docs/estudo-escala-e-marketplace.md, 5.3).

- imprevista (unforeseen): alguém que estava na escala publicada saiu depois (falta, atestado, afastamento,
  troca). Medida comparando a escala de hoje com a primeira versão publicada daquele período.
- pico (peak): a empresa declarou um dia de pico (scheduling.demand_peaks), somando pessoas à cobertura daquele
  dia. Pico que se repete no mesmo dia da semana há 3 semanas deixa de ser pico: vira estrutural.
- estrutural (structural): o resto. Já nasce na escala planejada.

A ponte para o marketplace aceita no máximo STRUCTURAL_MAX_WEEKS semanas seguidas de lacuna estrutural da mesma
equipe no mesmo dia da semana. Depois disso, só contratação, intermitente ou hora extra.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from uuid import UUID

STRUCTURAL_MAX_WEEKS = 3
KIND_LABEL = {"unforeseen": "imprevista", "peak": "pico", "structural": "estrutural"}


async def team_peaks(conn, tenant_id: UUID, team_id: UUID, start: date, end: date) -> dict[date, dict]:
    """Dias de pico da equipe no período (com 3 semanas antes, para ver repetição)."""
    rows = await conn.fetch(
        """select peak_date, extra_staff, reason from scheduling.demand_peaks
           where tenant_id = $1 and team_id = $2 and peak_date between $3::date - 21 and $4""",
        tenant_id, team_id, start, end)
    return {r["peak_date"]: {"extra": r["extra_staff"], "reason": r["reason"]} for r in rows}


def peak_repeats(peaks: dict[date, dict], d: date) -> bool:
    """Pico declarado no mesmo dia da semana nas 3 semanas anteriores: deixou de ser pontual."""
    return all((d - timedelta(days=7 * k)) in peaks for k in range(1, STRUCTURAL_MAX_WEEKS + 1))


async def classify_days(conn, tenant_id: UUID, version: dict, days: list[dict],
                        absences: dict[str, dict[date, datetime]], peaks: dict[date, dict],
                        work_now: dict[date, set[str]]) -> None:
    """Acrescenta a cada dia com falta o campo gap = {unforeseen, peak, structural}.

    absences: colaborador -> {dia: quando a ausência foi registrada}.
    work_now: dia -> colaboradores escalados para trabalhar na versão aberta.
    """
    base = await conn.fetchrow(
        """select id, published_at from scheduling.schedule_versions
           where tenant_id = $1 and schedule_id = $2 and published_at is not null
           order by published_at limit 1""", tenant_id, version["schedule_id"])
    work_base: dict[date, set[str]] = {}
    if base is not None:
        for r in await conn.fetch(
            """select employee_id::text, work_date from scheduling.assignments
               where tenant_id = $1 and version_id = $2 and kind = 'work'""", tenant_id, base["id"]):
            work_base.setdefault(r["work_date"], set()).add(r["employee_id"])

    for day in days:
        deficit = day["deficit"]
        if deficit <= 0:
            continue
        d = date.fromisoformat(day["date"])
        unforeseen = 0
        if base is not None:
            # Quem estava na escala publicada e não estava ausente (pelo que se sabia na publicação).
            planned = {e for e in work_base.get(d, set())
                       if not (d in absences.get(e, {}) and absences[e][d] <= base["published_at"])}
            lost = len(planned - {e for e in work_now.get(d, set()) if d not in absences.get(e, {})})
            unforeseen = min(deficit, lost)
        rest = deficit - unforeseen
        peak = 0
        p = peaks.get(d)
        if p and not peak_repeats(peaks, d):
            peak = min(rest, p["extra"])
        day["gap"] = {"unforeseen": unforeseen, "peak": peak, "structural": rest - peak}


async def structural_streak(conn, tenant_id: UUID, team_id: UUID, d: date) -> int:
    """Semanas seguidas (contando a de d) com vaga estrutural da ponte para a equipe no mesmo dia da semana."""
    async def has(day: date) -> bool:
        return bool(await conn.fetchval(
            """select exists (select 1 from marketplace.opportunities
                 where tenant_id = $1 and team_id = $2 and work_date = $3
                   and gap_kind = 'structural' and status <> 'cancelled')""", tenant_id, team_id, day))

    n = 1
    for step in (-7, 7):
        w = d + timedelta(days=step)
        while n <= STRUCTURAL_MAX_WEEKS and await has(w):
            n += 1
            w += timedelta(days=step)
    return n


def blocked_message(d: date) -> str:
    return (f"{d:%d/%m}: lacuna estrutural pela {STRUCTURAL_MAX_WEEKS + 1}ª semana seguida neste dia da semana. "
            "A ponte para o marketplace para aqui: avalie contratar, o módulo intermitente ou hora extra.")
