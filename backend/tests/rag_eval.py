"""Retrieval quality harness for the RAG index.

Cases are generated from the ledger itself (so labels cannot drift from the data) and phrased the way a clerk
would ask, not the way the documents are written. `evaluate()` returns recall@k and MRR per case family; the test
suite pins a floor, and `python tests/rag_eval.py` prints the numbers against any database (e.g. the dev DB).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy import text
from sqlalchemy.engine import Engine


@dataclass
class Case:
    family: str
    query: str
    relevant: set[str]  # any one of these doc keys counts as a hit
    kinds: list[str] | None = None


@dataclass
class Report:
    by_family: dict[str, dict[str, float]] = field(default_factory=dict)
    misses: list[tuple[str, str, list[str]]] = field(default_factory=list)

    def overall(self, metric: str) -> float:
        vals = [m[metric] * m["n"] for m in self.by_family.values()]
        n = sum(m["n"] for m in self.by_family.values())
        return sum(vals) / n if n else 0.0


_CATEGORY_PHRASES = {
    "duplicate": "invoices that were paid twice",
    "missing_payment": "invoices nobody has paid yet",
    "value_mismatch": "payments where the amount paid differs from the invoice",
    "name_mismatch": "payer name does not match the vendor",
    "orphan_payment": "bank payments that reference no invoice",
}


def build_cases(engine: Engine, per_family: int = 8) -> list[Case]:
    cases: list[Case] = []
    with engine.connect() as c:
        invs = c.execute(text("select invoice_id from invoices order by invoice_id limit :n"), {"n": per_family}).scalars().all()
        pays = c.execute(text("select payment_id, invoice_ref from payments order by payment_id limit :n"), {"n": per_family}).all()
        vends = c.execute(text("select name from vendors order by vendor_id limit :n"), {"n": per_family}).scalars().all()
        cats = c.execute(text("select category from exceptions group by category")).scalars().all()
        origins = c.execute(text("select distinct origin from invoices where origin is not null")).scalars().all()

        for inv in invs:
            cases.append(Case("invoice_id", f"what is the status of {inv.lower()}?", {f"invoice:{inv}"}))
        for pid, ref in pays:
            cases.append(Case("payment_id", f"details for bank payment {pid}", {f"payment:{pid}"}))
        for name in vends:
            cases.append(Case("vendor_name", f"tell me about {name.lower()}", {f"vendor:{v}" for v in _vendor_ids(c, name)}))
        for cat in cats:
            keys = {f"exception:{i}" for i in c.execute(text("select exception_id from exceptions where category=:c"), {"c": cat}).scalars()}
            cases.append(Case("exception_category", _CATEGORY_PHRASES.get(cat, cat.replace("_", " ")), keys, ["exception"]))
        for origin in origins:
            label = origin.replace("_", " ")
            cases.append(Case("source", f"what did the {label} feed bring in", {f"source:{origin}"}))
    return cases


def _vendor_ids(conn, name: str) -> list[int]:
    return list(conn.execute(text("select vendor_id from vendors where name=:n"), {"n": name}).scalars())


def evaluate(service, cases: list[Case], k: int = 5) -> Report:
    buckets: dict[str, list[tuple[float, float]]] = {}
    report = Report()
    for case in cases:
        hits = [h.key for h in service.search(case.query, k=k, kinds=case.kinds)]
        rank = next((i + 1 for i, key in enumerate(hits) if key in case.relevant), None)
        buckets.setdefault(case.family, []).append((1.0 if rank else 0.0, 1.0 / rank if rank else 0.0))
        if rank is None:
            report.misses.append((case.family, case.query, hits[:3]))
    for family, rows in buckets.items():
        n = len(rows)
        report.by_family[family] = {"n": n, "recall": sum(r for r, _ in rows) / n, "mrr": sum(m for _, m in rows) / n}
    return report


def format_report(report: Report, k: int = 5) -> str:
    lines = [f"{'family':<20}{'n':>4}  recall@{k}   MRR"]
    for fam, m in sorted(report.by_family.items()):
        lines.append(f"{fam:<20}{int(m['n']):>4}  {m['recall']:>8.2f}  {m['mrr']:.2f}")
    lines.append(f"{'OVERALL':<20}{sum(int(m['n']) for m in report.by_family.values()):>4}  {report.overall('recall'):>8.2f}  {report.overall('mrr'):.2f}")
    for fam, q, got in report.misses[:12]:
        lines.append(f"  MISS [{fam}] {q!r} -> {got}")
    return "\n".join(lines)


if __name__ == "__main__":  # python tests/rag_eval.py [sqlite-url]
    import sys

    from app.core.database import get_engine
    from app.repositories.rag_repo import RagRepository
    from app.services.rag_index_service import RagIndexService

    eng = get_engine(sys.argv[1] if len(sys.argv) > 1 else "sqlite:///../database/db/dev.db")
    svc = RagIndexService(RagRepository(eng), min_refresh_seconds=0)
    svc.sync()
    print(format_report(evaluate(svc, build_cases(eng))))
