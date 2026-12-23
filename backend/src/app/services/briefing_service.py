"""Daily AP Briefing built only from live application data."""
from datetime import datetime, timezone
from typing import Any


def build_daily_briefing(
    summary: dict[str, Any],
    aging: dict[str, Any],
    charts: dict[str, Any],
    sync: dict[str, Any],
    model: dict[str, Any],
) -> dict[str, Any]:
    active = summary["active_exceptions_count"]
    high = summary["high_severity_exceptions"]
    over_90 = aging["over_90_count"]
    quarantine = summary["quarantine_pending_count"]
    categories = ", ".join(
        f"{row['category'].replace('_', ' ')}: {row['open_count']}"
        for row in charts["exception_category_breakdown"]
        if row["open_count"]
    )

    highlights = [
        f"Total invoices: {summary['total_invoices']}",
        f"Match rate: {summary['match_rate_percent']}%",
        f"Open exposure: {summary['open_exposure_amount']:,.2f}",
        f"Latest sync status: {sync['last_status']}",
        f"ML risk model: deployed ({model['model']})"
        if model["deployed"]
        else "ML risk model: not deployed (rule-based only)",
    ]
    risks: list[str] = []
    actions: list[str] = []
    if active:
        risks.append(
            f"Active exceptions: {active} (high {high}, "
            f"medium {summary['medium_severity_exceptions']}, low {summary['low_severity_exceptions']})"
        )
        if categories:
            risks.append(f"By category: {categories}")
        actions.append("Review open exceptions, starting with high severity")
    if over_90:
        risks.append(f"Unpaid invoices over 90 days: {over_90}")
        actions.append("Follow up on invoices unpaid for over 90 days")
    if quarantine:
        risks.append(f"Records pending in quarantine: {quarantine}")
        actions.append("Fix or discard quarantined records")
    if sync["last_status"] == "error":
        risks.append("The latest data sync failed")
        actions.append("Check the sync and run it again")

    return {
        "headline": f"{active} active exceptions, {summary['match_rate_percent']}% match rate",
        "highlights": highlights,
        "risks": risks,
        "recommended_actions": actions or ["No urgent action needed"],
        "generated_at": datetime.now(timezone.utc),
    }