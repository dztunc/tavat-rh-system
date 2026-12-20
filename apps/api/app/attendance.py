"""Ponto dos colaboradores: o realizado (marcações) comparado com o planejado (escala publicada).

É controle de presença, não ponto oficial (decidido em 20/12). Os números servem para o gerente acompanhar e para a
exportação à folha; o cálculo legal da jornada continua com o ponto oficial da empresa e o contador.
"""
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")

STATUS_LABEL = {
    "ok": "No horário", "late": "Atraso", "early": "Saída antecipada", "extra": "Tempo a mais",
    "absent": "Falta sem marcação", "missing": "Sem marcação ainda", "incomplete": "Sem saída",
    "unplanned": "Marcou fora da escala", "off": "Folga", "absence": "Ausência", "pending": "Aguardando o gerente",
    "none": "Sem escala",
}


@dataclass
class Planned:
    kind: str                     # work | off | absence
    start: time | None = None
    end: time | None = None
    break_min: int = 0

    def minutes(self) -> int:
        if self.kind != "work" or not self.start or not self.end:
            return 0
        a = self.start.hour * 60 + self.start.minute
        b = self.end.hour * 60 + self.end.minute
        return max(0, b - a - self.break_min)


@dataclass
class Day:
    date: date
    planned: Planned | None
    punches: list[dict] = field(default_factory=list)     # só as válidas (ok/approved, não substituídas)
    pending: int = 0
    first_in: datetime | None = None
    last_out: datetime | None = None
    break_min: int = 0
    worked_min: int = 0
    late_min: int = 0
    early_min: int = 0
    extra_min: int = 0
    flags: list[str] = field(default_factory=list)

    @property
    def status(self) -> str:
        for f in ("absent", "incomplete", "unplanned", "late", "early", "extra", "missing"):
            if f in self.flags:
                return f
        if self.pending:
            return "pending"
        if self.planned is None:
            return "none" if not self.punches else "unplanned"
        if self.planned.kind in ("off", "absence") and not self.punches:
            return self.planned.kind
        return "ok"

    def as_dict(self) -> dict:
        p = self.planned
        return {
            "date": self.date.isoformat(),
            "planned_kind": p.kind if p else None,
            "planned_start": p.start.strftime("%H:%M") if p and p.start else None,
            "planned_end": p.end.strftime("%H:%M") if p and p.end else None,
            "planned_min": p.minutes() if p else 0,
            "first_in": _hm(self.first_in), "last_out": _hm(self.last_out),
            "break_min": self.break_min, "worked_min": self.worked_min,
            "late_min": self.late_min, "early_min": self.early_min, "extra_min": self.extra_min,
            "pending": self.pending, "status": self.status, "status_label": STATUS_LABEL[self.status],
            "flags": self.flags,
            "punches": [{"id": str(x["id"]), "kind": x["kind"], "at": _hm(x["punched_at"]), "source": x["source"],
                         "status": x["status"], "receipt": x["receipt"]} for x in self.punches],
        }


def _hm(dt: datetime | None) -> str | None:
    return dt.astimezone(TZ).strftime("%H:%M") if dt else None


def _at(d: date, t: time) -> datetime:
    return datetime.combine(d, t, tzinfo=TZ)


def summarize(day: date, planned: Planned | None, punches: list[dict], pending: int, tolerance: int,
              now: datetime | None = None) -> Day:
    """Resume um dia. `punches` são as marcações válidas do dia, em qualquer ordem."""
    now = now or datetime.now(TZ)
    d = Day(date=day, planned=planned, punches=sorted(punches, key=lambda x: x["punched_at"]), pending=pending)
    open_in = open_break = None
    for x in d.punches:
        k, at = x["kind"], x["punched_at"]
        if k == "in":
            d.first_in = d.first_in or at
            open_in = at
        elif k == "break_start":
            open_break = at
        elif k == "break_end" and open_break:
            d.break_min += int((at - open_break).total_seconds() // 60)
            open_break = None
        elif k == "out" and open_in:
            d.worked_min += int((at - open_in).total_seconds() // 60)
            d.last_out = at
            open_in = None
    d.worked_min = max(0, d.worked_min - d.break_min)

    today = now.astimezone(TZ).date()
    if planned and planned.kind == "work" and planned.start and planned.end:
        start, end = _at(day, planned.start), _at(day, planned.end)
        if not d.punches:
            if day < today or (day == today and now > end):
                d.flags.append("absent")
            elif day == today and now > start + timedelta(minutes=tolerance):
                d.flags.append("missing")
            return d
        if d.first_in:
            late = int((d.first_in - start).total_seconds() // 60)
            if late > tolerance:
                d.late_min = late
                d.flags.append("late")
        if d.last_out:
            early = int((end - d.last_out).total_seconds() // 60)
            if early > tolerance:
                d.early_min = early
                d.flags.append("early")
        if open_in is not None and (day < today or now > end + timedelta(hours=2)):
            d.flags.append("incomplete")
        if not open_in:
            extra = d.worked_min - planned.minutes()
            if extra > tolerance:
                d.extra_min = extra
                d.flags.append("extra")
    elif d.punches:
        d.flags.append("unplanned")
        if open_in is not None and day < today:
            d.flags.append("incomplete")
    return d


def totals(days: list[Day]) -> dict:
    return {
        "planned_min": sum(d.planned.minutes() for d in days if d.planned),
        "worked_min": sum(d.worked_min for d in days),
        "late_min": sum(d.late_min for d in days),
        "early_min": sum(d.early_min for d in days),
        "extra_min": sum(d.extra_min for d in days),
        "absent_days": sum(1 for d in days if "absent" in d.flags),
        "worked_days": sum(1 for d in days if d.worked_min > 0),
        "pending": sum(d.pending for d in days),
    }


def hmin(m: int) -> str:
    return f"{m // 60}:{m % 60:02d}"
