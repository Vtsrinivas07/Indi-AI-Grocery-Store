"""Structural & security tests for n8n workflows and database SQL scripts."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
N8N_DIR = ROOT / "n8n"
DB_DIR = ROOT / "db"


def test_main_workflow_has_89_working_nodes_and_92_connections():
    wf = json.loads((N8N_DIR / "workflow.json").read_text(encoding="utf-8"))
    notes = [n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.stickyNote"]
    working = [n for n in wf["nodes"] if n["type"] != "n8n-nodes-base.stickyNote"]
    total_conns = sum(
        len(targets)
        for ports in wf["connections"].values()
        for branches in ports.values()
        for targets in branches
    )

    assert len(notes) == 9
    assert len(working) == 89
    assert total_conns == 92
    assert wf["settings"]["errorWorkflow"] == "indi-kirana-error-alert"

    names = {n["name"] for n in working}
    assert len(names) == 89
    for expected_name in [
        "Read Cart Products",
        "Cart To Items",
        "Send Location Request Button",
        "Send Catalogue",
        "Send Catalogue Fallback",
    ]:
        assert expected_name in names

    switch = next(n for n in working if n["name"] == "Switch Route")
    route_keys = [r["outputKey"] for r in switch["parameters"]["rules"]["values"]]
    assert route_keys == ["order", "location", "confirm", "cancel", "pin_only", "nothing_pending", "cart", "menu"]

    for src, ports in wf["connections"].items():
        assert src in names
        for branches in ports.values():
            for targets in branches:
                for edge in targets:
                    assert edge["node"] in names


def test_postgres_nodes_use_parameterized_queries_and_no_sql_interpolation():
    wf = json.loads((N8N_DIR / "workflow.json").read_text(encoding="utf-8"))
    pg_nodes = [n for n in wf["nodes"] if n["type"] == "n8n-nodes-base.postgres"]
    assert len(pg_nodes) == 19

    for node in pg_nodes:
        query = node["parameters"]["query"]
        assert "{{" not in query, f"Unsafe expression interpolation in SQL of {node['name']}"
        assert "'$1'" not in query, f"Quoted placeholder '$1' found in {node['name']}"
        assert node.get("alwaysOutputData") is True


def test_no_retired_text_embedding_004_or_hardcoded_secrets():
    for path in [
        ROOT / "ai-service" / "embeddings.py",
        ROOT / "ai-service" / "main.py",
        N8N_DIR / "workflow.json",
    ]:
        txt = path.read_text(encoding="utf-8")
        assert '"text-embedding-004"' not in txt
        assert "'text-embedding-004'" not in txt
        assert "AIzaSy" not in txt
    assert 'DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"' in (ROOT / "ai-service" / "embeddings.py").read_text(encoding="utf-8")
    assert "gemini-3.5-flash-lite" in (N8N_DIR / "workflow.json").read_text(encoding="utf-8")


def test_error_and_meta_verify_workflows_are_valid():
    err = json.loads((N8N_DIR / "error-workflow.json").read_text(encoding="utf-8"))
    assert err["id"] == "indi-kirana-error-alert"
    assert any(n["type"] == "n8n-nodes-base.errorTrigger" for n in err["nodes"])

    verify = json.loads((N8N_DIR / "meta-verify-workflow.json").read_text(encoding="utf-8"))
    assert verify["id"] == "indi-kirana-meta-verify"
    assert any(n["parameters"].get("httpMethod") == "GET" for n in verify["nodes"])


def test_database_scripts_cover_all_14_tables_and_least_privilege():
    schema = (DB_DIR / "schema.sql").read_text(encoding="utf-8")
    n8n_sql = (DB_DIR / "n8n-setup.sql").read_text(encoding="utf-8")
    seed = (DB_DIR / "seed.sql").read_text(encoding="utf-8")
    priv = (DB_DIR / "least-privilege.sql").read_text(encoding="utf-8")

    for tbl in [
        "stores",
        "products",
        "store_products",
        "purchase_orders",
        "customers",
        "request_deduplication",
        "master_orders",
        "store_sub_orders",
        "order_items",
        "delivery_queue",
        "order_audit_logs",
        "customer_sessions",
    ]:
        assert f"CREATE TABLE IF NOT EXISTS {tbl}" in schema

    assert "CREATE TABLE IF NOT EXISTS n8n_processed_messages" in n8n_sql
    assert "CREATE TABLE IF NOT EXISTS n8n_sessions" in n8n_sql
    assert "Balaji Kirana" in seed
    assert "STORE004" in seed
    assert "kirana_app" in priv
    assert "REVOKE ALL ON order_audit_logs FROM kirana_app" in priv
