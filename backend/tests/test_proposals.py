"""Human-in-the-loop agent proposals: RBAC, safety rules, atomic approval, live checks, migration."""
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, inspect, select, text

from app.db.schema import agent_proposals, audit_logs, vendors
from app.db.seed import seed_sample_data

BACKEND_ROOT = Path(__file__).resolve().parents[1]
URL = "/api/v1/proposals"


@pytest.fixture()
def ledger(client, db_engine, seeded_tokens):
    """Sample ledger after a reconciliation run, plus auth headers."""
    seed_sample_data(db_engine)
    assert client.post("/api/v1/reconcile/run", headers=seeded_tokens["clerk"]).status_code == 200
    return seeded_tokens


def _vendor_id(db_engine) -> int:
    with db_engine.connect() as conn:
        return int(conn.execute(select(vendors.c.vendor_id).order_by(vendors.c.vendor_id)).scalars().first())


def _open_exception(client, headers, category="reference_format") -> dict:
    return client.get(f"/api/v1/exceptions?status=open&category={category}", headers=headers).json()[0]


def _audit_actions(db_engine) -> list[str]:
    with db_engine.connect() as conn:
        return list(conn.execute(select(audit_logs.c.action)).scalars())


def _draft_followup(client, headers, vendor_id, **overrides):
    body = {
        "proposal_type": "vendor_followup",
        "target_entity_id": str(vendor_id),
        "payload": {"subject": "Invoice follow-up", "body": "Could you confirm the payment status?"},
        "rationale": "Vendor has two overdue invoices with no payment on file.",
        "created_by_agent": "followup_agent",
    }
    body.update(overrides)
    return client.post(URL, json=body, headers=headers)


def _draft_manual_match(client, headers, invoice="INV-015", payment="P-010"):
    return client.post(
        URL,
        json={
            "proposal_type": "manual_match",
            "target_entity_id": invoice,
            "payload": {"payment_id": payment, "note": "Deposit amount and date line up"},
            "rationale": "Orphan deposit matches the amount of the missing-payment invoice.",
            "created_by_agent": "match_agent",
        },
        headers=headers,
    )


# ---------------------------------------------------------------- RBAC


def test_viewer_can_read_but_not_create_approve_or_reject(client, db_engine, ledger):
    clerk, viewer = ledger["clerk"], ledger["viewer"]
    created = _draft_followup(client, clerk, _vendor_id(db_engine))
    assert created.status_code == 201
    pid = created.json()["proposal_id"]

    assert client.get(URL, headers=viewer).status_code == 200
    assert client.get(f"{URL}/summary", headers=viewer).status_code == 200
    assert client.get(f"{URL}/{pid}", headers=viewer).status_code == 200

    assert _draft_followup(client, viewer, _vendor_id(db_engine)).status_code == 403
    assert client.post(f"{URL}/{pid}/approve", headers=viewer).status_code == 403
    assert client.post(f"{URL}/{pid}/reject", headers=viewer).status_code == 403
    assert client.get(URL).status_code == 401  # unauthenticated

    assert client.get(f"{URL}/{pid}", headers=viewer).json()["status"] == "pending"


# ---------------------------------------------------------------- vendor_followup safety


def test_do_not_contact_vendor_blocks_followup_with_409(client, db_engine, ledger):
    vendor_id = _vendor_id(db_engine)
    flag = client.patch(f"/api/v1/vendors/{vendor_id}", json={"do_not_contact": True}, headers=ledger["clerk"])
    assert flag.status_code == 200

    res = _draft_followup(client, ledger["clerk"], vendor_id)
    assert res.status_code == 409
    assert "Do Not Contact" in res.json()["error"]["message"]
    with db_engine.connect() as conn:
        assert conn.execute(select(agent_proposals)).first() is None


def test_vendor_flipped_to_do_not_contact_after_draft_blocks_approval(client, db_engine, ledger):
    clerk = ledger["clerk"]
    vendor_id = _vendor_id(db_engine)
    pid = _draft_followup(client, clerk, vendor_id).json()["proposal_id"]
    assert client.get(f"{URL}/{pid}", headers=clerk).json()["can_approve"] is True

    client.patch(f"/api/v1/vendors/{vendor_id}", json={"do_not_contact": True}, headers=clerk)

    view = client.get(f"{URL}/{pid}", headers=clerk).json()
    assert view["can_approve"] is False
    assert view["warnings"][0]["code"] == "do_not_contact"
    approve = client.post(f"{URL}/{pid}/approve", headers=clerk)
    assert approve.status_code == 409
    assert client.get(f"{URL}/{pid}", headers=clerk).json()["status"] == "pending"


def test_vendor_followup_approval_only_logs_and_never_sends(client, db_engine, ledger):
    clerk = ledger["clerk"]
    pid = _draft_followup(client, clerk, _vendor_id(db_engine)).json()["proposal_id"]
    res = client.post(f"{URL}/{pid}/approve", json={"note": "Looks good"}, headers=clerk)
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "approved"
    assert "Nothing was sent" in body["outcome"]
    assert body["reviewed_by_username"] == "clerk"
    assert "proposal_approved" in _audit_actions(db_engine)


# ---------------------------------------------------------------- approve / reject lifecycle


def test_approve_resolve_exception_executes_service_and_audits(client, db_engine, ledger):
    clerk = ledger["clerk"]
    exc = _open_exception(client, clerk)
    created = client.post(
        URL,
        json={
            "proposal_type": "resolve_exception",
            "target_entity_id": str(exc["exception_id"]),
            "payload": {"status": "resolved", "resolution_note": "Reference typo confirmed", "mark_invoice_matched": True},
            "rationale": "Bank memo shows the same invoice number with a typo.",
            "created_by_agent": "triage_agent",
        },
        headers=clerk,
    )
    assert created.status_code == 201
    pid = created.json()["proposal_id"]
    # Drafting must not touch the ledger.
    assert client.get(f"/api/v1/exceptions/{exc['exception_id']}", headers=clerk).json()["status"] == "open"

    approved = client.post(f"{URL}/{pid}/approve", headers=clerk)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert client.get(f"/api/v1/exceptions/{exc['exception_id']}", headers=clerk).json()["status"] == "resolved"
    actions = _audit_actions(db_engine)
    assert "proposal_approved" in actions and "exception_resolved" in actions

    # Re-approving, or rejecting after approval, is a conflict.
    assert client.post(f"{URL}/{pid}/approve", headers=clerk).status_code == 409
    assert client.post(f"{URL}/{pid}/reject", headers=clerk).status_code == 409


def test_approve_manual_match_creates_manual_match(client, db_engine, ledger):
    clerk = ledger["clerk"]
    pid = _draft_manual_match(client, clerk).json()["proposal_id"]
    assert client.get("/api/v1/reconcile/matches?match_type=manual", headers=clerk).json() == []

    res = client.post(f"{URL}/{pid}/approve", headers=clerk)
    assert res.status_code == 200
    matches = client.get("/api/v1/reconcile/matches?match_type=manual", headers=clerk).json()
    assert [(m["invoice_id"], m["payment_id"]) for m in matches] == [("INV-015", "P-010")]
    assert "manual_match" in _audit_actions(db_engine)


def test_reject_leaves_ledger_untouched_and_blocks_later_approval(client, db_engine, ledger):
    clerk = ledger["clerk"]
    pid = _draft_manual_match(client, clerk).json()["proposal_id"]

    rejected = client.post(f"{URL}/{pid}/reject", json={"note": "Wrong deposit"}, headers=clerk)
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert client.get("/api/v1/reconcile/matches?match_type=manual", headers=clerk).json() == []
    assert "proposal_rejected" in _audit_actions(db_engine)
    assert client.post(f"{URL}/{pid}/approve", headers=clerk).status_code == 409
    assert client.post(f"{URL}/{pid}/reject", headers=clerk).status_code == 409


def test_concurrent_double_approve_executes_exactly_once(client, db_engine, ledger):
    clerk = ledger["clerk"]
    pid = _draft_manual_match(client, clerk).json()["proposal_id"]

    def approve(_):
        return client.post(f"{URL}/{pid}/approve", headers=clerk).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = sorted(pool.map(approve, range(4)))
    assert codes.count(200) == 1
    assert set(codes) <= {200, 409}
    with db_engine.connect() as conn:
        n = conn.execute(select(audit_logs.c.action).where(audit_logs.c.action == "proposal_approved")).all()
    assert len(n) == 1


def test_failed_execution_releases_claim_back_to_pending(client, db_engine, ledger, monkeypatch):
    clerk = ledger["clerk"]
    pid = _draft_manual_match(client, clerk).json()["proposal_id"]

    def boom(**_kwargs):
        raise RuntimeError("database exploded")

    monkeypatch.setattr(client.app.state.reconciliation_service, "manual_match", boom)
    with pytest.raises(RuntimeError):
        client.post(f"{URL}/{pid}/approve", headers=clerk)
    view = client.get(f"{URL}/{pid}", headers=clerk).json()
    assert view["status"] == "pending" and view["reviewed_by"] is None
    assert "proposal_approval_failed" in _audit_actions(db_engine)


# ---------------------------------------------------------------- stale / duplicate edge cases


def test_duplicate_pending_proposal_returns_409_with_existing_id(client, db_engine, ledger):
    clerk = ledger["clerk"]
    first = _draft_manual_match(client, clerk).json()["proposal_id"]
    dup = _draft_manual_match(client, clerk)
    assert dup.status_code == 409
    assert f"#{first}" in dup.json()["error"]["message"]

    # After rejection a fresh draft for the same target is allowed again.
    client.post(f"{URL}/{first}/reject", headers=clerk)
    assert _draft_manual_match(client, clerk).status_code == 201


def test_exception_closed_elsewhere_makes_proposal_stale(client, db_engine, ledger):
    clerk = ledger["clerk"]
    exc = _open_exception(client, clerk)
    pid = client.post(
        URL,
        json={
            "proposal_type": "resolve_exception",
            "target_entity_id": str(exc["exception_id"]),
            "payload": {"status": "dismissed"},
            "rationale": "Looks like a harmless duplicate notification.",
        },
        headers=clerk,
    ).json()["proposal_id"]

    client.patch(
        f"/api/v1/exceptions/{exc['exception_id']}",
        json={"status": "resolved", "resolution_note": "Handled manually"},
        headers=clerk,
    )
    view = client.get(f"{URL}/{pid}", headers=clerk).json()
    assert view["can_approve"] is False and view["warnings"][0]["code"] == "already_closed"
    assert client.post(f"{URL}/{pid}/approve", headers=clerk).status_code == 409
    assert client.get(f"{URL}/summary", headers=clerk).json()["blocked_pending"] == 1


def test_payment_already_linked_elsewhere_is_rejected_at_create(client, db_engine, ledger):
    clerk = ledger["clerk"]
    pid = _draft_manual_match(client, clerk).json()["proposal_id"]
    client.post(f"{URL}/{pid}/approve", headers=clerk)

    # P-010 is now settled against INV-015; a second invoice may not claim it.
    other = _draft_manual_match(client, clerk, invoice="INV-001", payment="P-010")
    assert other.status_code == 409
    assert "already linked" in other.json()["error"]["message"]


def test_missing_targets_return_404_and_wrong_target_type_422(client, db_engine, ledger):
    clerk = ledger["clerk"]
    assert _draft_manual_match(client, clerk, invoice="INV-999999").status_code == 404
    assert _draft_manual_match(client, clerk, payment="P-999999").status_code == 404
    assert _draft_followup(client, clerk, 999999).status_code == 404
    bad = _draft_followup(client, clerk, _vendor_id(db_engine), target_entity_type="invoice")
    assert bad.status_code == 422
    assert client.get(f"{URL}/999999", headers=clerk).status_code == 404
    assert client.post(f"{URL}/999999/approve", headers=clerk).status_code == 404


# ---------------------------------------------------------------- PII + payload validation


def test_pii_is_redacted_everywhere_before_storage(client, db_engine, ledger):
    clerk = ledger["clerk"]
    res = _draft_followup(
        client,
        clerk,
        _vendor_id(db_engine),
        rationale="Contact jane.doe@vendor.example about the late invoice.",
        payload={"subject": "Hello", "body": "Please email billing.team@vendor.example or reply here."},
    )
    assert res.status_code == 201
    body = res.json()
    assert "@vendor.example" not in body["rationale"]
    assert "@vendor.example" not in json.dumps(body["payload"])
    assert body["redacted_kinds"]
    with db_engine.connect() as conn:
        row = conn.execute(select(agent_proposals)).mappings().first()
    assert "@vendor.example" not in row["rationale"] and "@vendor.example" not in row["payload_json"]


def test_payload_validation_rules(client, db_engine, ledger):
    clerk = ledger["clerk"]
    vendor_id = _vendor_id(db_engine)
    # Unknown payload field, missing required field, oversize payload, unknown proposal type
    assert _draft_followup(client, clerk, vendor_id, payload={"subject": "x", "body": "y", "cc": "z"}).status_code == 422
    assert _draft_followup(client, clerk, vendor_id, payload={"subject": "only subject"}).status_code == 422
    assert _draft_followup(client, clerk, vendor_id, payload={"subject": "x", "body": "A" * 5000}).status_code == 422
    assert _draft_followup(client, clerk, vendor_id, proposal_type="delete_everything").status_code == 422
    assert _draft_followup(client, clerk, vendor_id, rationale="no").status_code == 422
    # Non-numeric vendor id
    assert _draft_followup(client, clerk, "abc").status_code == 422
    # Error envelope is the standard one
    err = _draft_followup(client, clerk, vendor_id, rationale="no").json()["error"]
    assert err["code"] == "validation_error"


def test_list_filters_and_summary(client, db_engine, ledger):
    clerk = ledger["clerk"]
    first = _draft_manual_match(client, clerk).json()["proposal_id"]
    _draft_followup(client, clerk, _vendor_id(db_engine))
    client.post(f"{URL}/{first}/reject", headers=clerk)

    assert len(client.get(f"{URL}?status=pending", headers=clerk).json()) == 1
    assert len(client.get(f"{URL}?status=rejected", headers=clerk).json()) == 1
    assert len(client.get(f"{URL}?proposal_type=manual_match", headers=clerk).json()) == 1
    assert client.get(f"{URL}?status=bogus", headers=clerk).status_code == 422
    summary = client.get(f"{URL}/summary", headers=clerk).json()
    assert (summary["pending"], summary["approved"], summary["rejected"]) == (1, 0, 1)


# ---------------------------------------------------------------- migration


def test_migration_upgrades_downgrades_and_reupgrades(tmp_path, monkeypatch):
    db_url = f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)
    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_ROOT / "migrations"))
    engine = create_engine(db_url)

    command.upgrade(cfg, "head")
    assert "agent_proposals" in inspect(engine).get_table_names()
    columns = {c["name"] for c in inspect(engine).get_columns("agent_proposals")}
    assert {"proposal_id", "proposal_type", "status", "target_entity_type", "target_entity_id", "payload_json",
            "rationale", "created_by_agent", "reviewed_by", "reviewed_at", "created_at"} <= columns

    command.downgrade(cfg, "m32prematch")
    assert "agent_proposals" not in inspect(engine).get_table_names()

    command.upgrade(cfg, "head")
    assert "agent_proposals" in inspect(engine).get_table_names()
    with engine.connect() as conn:
        head = ScriptDirectory.from_config(cfg).get_current_head()  # whatever the newest migration is
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == head
    engine.dispose()


def test_runtime_role_gets_select_insert_update_but_never_delete_on_proposals():
    from app.db.roles import GRANTS

    stmt = next(s for s in GRANTS if "agent_proposals" in s)
    assert "SELECT, INSERT, UPDATE" in stmt and "DELETE" not in stmt
