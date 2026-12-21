"""Ferramentas de ponto, lado do RH e do gerente: resumo das marcações da equipe e pendências para decidir.

Usam as mesmas funções da tela de Ponto (as permissões e o RLS são os dela). Sem CPF, matrícula, local ou distância.
Aprovar ou recusar marcações continua na tela.
"""

from datetime import date
from uuid import UUID

from ...attendance import hmin
from ...routers import attendance as att_router
from . import ToolContext, dumps, third_party, tool

LABELS = {
    "attendance_summary": "Consultando o ponto da equipe…",
    "attendance_pending": "Conferindo as marcações pendentes…",
}

PROBLEM = {"late", "early", "absent", "incomplete", "unplanned", "pending", "missing"}


def tools(ctx: ToolContext) -> list:
    claims, tenant_id = ctx.claims, ctx.tenant_id

    @tool
    async def attendance_summary(start: str, end: str, team_id: str = "") -> str:
        """Resumo do ponto da equipe num período de até 31 dias: horas previstas e trabalhadas, atrasos, faltas e
        horas a mais por pessoa, e os dias com problema (atraso, falta, sem saída, marcação fora da escala).

        Args:
            start: primeiro dia, AAAA-MM-DD.
            end: último dia, AAAA-MM-DD.
            team_id: id da equipe (de list_teams). Vazio = todas as equipes que a pessoa gerencia.
        """
        r = await att_router.report(tenant_id, date.fromisoformat(start), date.fromisoformat(end),
                                    UUID(team_id) if team_id else None, claims=claims)
        people = []
        for e in r["employees"]:
            t = e["totals"]
            people.append({
                "name": e["name"], "team": third_party(e["team"]),
                "planned": hmin(t["planned_min"]), "worked": hmin(t["worked_min"]), "late": hmin(t["late_min"]),
                "extra": hmin(t["extra_min"]), "absent_days": t["absent_days"], "pending": t["pending"],
                "problem_days": [{"date": d["date"], "status": d["status_label"], "planned": d["planned_start"] and
                                  f"{d['planned_start']}-{d['planned_end']}", "in": d["first_in"], "out": d["last_out"]}
                                 for d in e["days"] if d["status"] in PROBLEM][:15],
            })
        return dumps({"enabled": r["enabled"], "tolerance_min": r["tolerance_min"], "days_by_status": r["counts"],
                      "employees": people[:80]})

    @tool
    async def attendance_pending() -> str:
        """Marcações e ajustes de ponto que esperam a decisão do RH ou do gerente."""
        r = await att_router.pending(tenant_id, claims=claims)
        return dumps({
            "punches": [{"date": p["date"], "name": p["name"], "kind": p["kind_label"], "at": p["at"],
                         "reason": p["reason"]} for p in r["punches"]][:60],
            "adjustments": [{"date": a["date"], "name": a["name"], "kind": a["kind_label"], "proposed": a["at"],
                             "original": a["original_at"], "reason": third_party(a["reason"])}
                            for a in r["adjustments"]][:60],
        })

    return [attendance_summary, attendance_pending]
