"""Phase 2 tests: invoices CRUD, pagination, filtering, vendors summary, and RBAC."""


def test_invoices_crud_pagination_and_vendors(client, seeded_tokens):
    viewer_h = seeded_tokens["viewer"]
    clerk_h = seeded_tokens["clerk"]

    # Viewer cannot create invoice
    forbidden = client.post(
        "/api/v1/invoices",
        json={
            "invoice_id": "INV-031",
            "vendor": "Zen Office",
            "amount": 500.0,
            "due_date": "2026-12-30",
        },
        headers=viewer_h,
    )
    assert forbidden.status_code == 403

    # Clerk creates two invoices
    res1 = client.post(
        "/api/v1/invoices",
        json={
            "invoice_id": "INV-031",
            "vendor": "Zen Office",
            "amount": 500.0,
            "due_date": "2026-12-30",
        },
        headers=clerk_h,
    )
    assert res1.status_code == 201
    assert res1.headers["Location"] == "/api/v1/invoices/INV-031"
    assert res1.json()["status"] == "open"

    # Duplicate ID returns 409 conflict
    dup = client.post(
        "/api/v1/invoices",
        json={
            "invoice_id": "INV-031",
            "vendor": "Zen Office",
            "amount": 500.0,
            "due_date": "2026-12-30",
        },
        headers=clerk_h,
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "conflict"

    res2 = client.post(
        "/api/v1/invoices",
        json={
            "invoice_id": "INV-032",
            "vendor": "Acme Supplies",
            "amount": 1250.5,
            "due_date": "2027-01-15",
            "status": "matched",
        },
        headers=clerk_h,
    )
    assert res2.status_code == 201

    # Pagination & filter
    page1 = client.get("/api/v1/invoices?limit=1&offset=0", headers=viewer_h)
    assert page1.status_code == 200
    assert page1.json()["total"] == 2
    assert page1.json()["next_offset"] == 1
    assert len(page1.json()["items"]) == 1

    filtered = client.get("/api/v1/invoices?status=matched&search=Acme", headers=viewer_h)
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["invoice_id"] == "INV-032"

    # Empty PATCH -> 400
    empty_patch = client.patch("/api/v1/invoices/INV-031", json={}, headers=clerk_h)
    assert empty_patch.status_code == 400
    assert empty_patch.json()["error"]["code"] == "bad_request"

    # Valid PATCH -> 200
    patch_res = client.patch(
        "/api/v1/invoices/INV-031",
        json={"status": "exception", "notes": "Short paid"},
        headers=clerk_h,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "exception"
    assert patch_res.json()["notes"] == "Short paid"

    # Vendors summary reflects aggregated amounts and statuses
    vendors_res = client.get("/api/v1/vendors", headers=viewer_h)
    assert vendors_res.status_code == 200
    vendors = {v["name"]: v for v in vendors_res.json()}
    assert vendors["Zen Office"]["exception_count"] == 1
    assert vendors["Acme Supplies"]["matched_count"] == 1
