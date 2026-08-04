import json
from pathlib import Path

from news_to_tools import (
    claim_diligence,
    design_handoff,
    medical_claim_gate,
    model_registry,
    pdf_triage,
    promotion,
    queue_import,
    security_incidents,
    usage_bank,
    workboard,
)
from news_to_tools.utils import state_dir, state_path


def test_workboard_add_and_render():
    data = {"version": 1, "tasks": []}
    task = workboard.add_task(
        data,
        workboard.Task(
            title="Implement article",
            source="example",
            status="queued",
            acceptance=["tests pass"],
        ),
    )
    assert task["id"] == "Implement-article"
    assert "Implement-article [queued]" in workboard.render(data)


def test_model_candidate_blocks_auto_route_until_verified():
    data = {"version": 1, "models": {}}
    model = model_registry.add_candidate(
        data,
        "example/model",
        source_url="https://example.com",
        requirements=["independent_benchmark"],
    )
    assert model["auto_route_allowed"] is False
    model_registry.verify(data, "example/model", command="pytest benchmark", passed=True)
    assert data["models"]["example/model"]["auto_route_allowed"] is True


def test_usage_bank_denies_overspend():
    data = {"version": 1, "accounts": {}}
    acct = usage_bank.account(data, "agent")
    usage_bank.grant(acct, 100, reason="monthly")
    assert usage_bank.spend(acct, 40, reason="task")
    assert usage_bank.balance(acct) == 60
    assert not usage_bank.spend(acct, 70, reason="too much")


def test_medical_claim_blocks_without_validation():
    claim = medical_claim_gate.assess(
        "Medical AI claim",
        source_url="https://example.com",
        text="Claims 91% doctor adoption for diagnosis.",
    )
    assert claim["decision"] == "blocked"
    assert claim["local_clinical_use_allowed"] is False
    assert "91%" in claim["reported_rates"]


def test_security_incident_high_severity_blocks_route():
    data = {"version": 1, "incidents": []}
    incident = security_incidents.add(
        data,
        model="example",
        title="jailbreak",
        severity="high",
        mitigation="disable auto-route",
    )
    assert incident["route_allowed"] is False


def test_pdf_triage_text_file(tmp_path: Path):
    source = tmp_path / "report.txt"
    source.write_text("Agent workflow evidence evidence.", encoding="utf-8")
    out = pdf_triage.triage(source, tmp_path / "out")
    assert (out / "extracted.txt").exists()
    assert (out / "triage.json").exists()


def test_queue_import_adds_actionable_items(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    queue = tmp_path / "queue.json"
    queue.write_text(
        """
        {
          "items": [
            {"title": "Agent workflow adds background task board", "source_url": "https://example.com/a"},
            {"title_ocr": "Already shipped", "status": "done"},
            {"headline": "Dropped hype", "status": "dropped"}
          ]
        }
        """,
        encoding="utf-8",
    )
    result = queue_import.import_queue(queue)
    assert result["items"] == 3
    assert result["imported"] == 1
    assert result["source_file"] == "queue.json"
    assert str(tmp_path) not in str(result)
    assert result["skipped"] == 2
    rendered = workboard.render(workboard.load())
    assert "Implement article: Agent workflow adds background task board" in rendered


def test_queue_import_is_idempotent_and_preserves_evidence(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    queue = tmp_path / "queue.json"
    queue.write_text(
        """
        {
          "items": [
            {
              "title": "Latest graph search technique",
              "status": "latest",
              "source_url": "https://example.com/graph",
              "summary": "Use entity links for fast incident search."
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    first = queue_import.import_queue(queue)
    second = queue_import.import_queue(queue)

    assert first["imported"] == 1
    assert first["existing"] == 0
    assert second["imported"] == 0
    assert second["existing"] == 1
    data = workboard.load()
    assert len(data["tasks"]) == 1
    task = data["tasks"][0]
    assert task["priority"] == 1
    assert "https://example.com/graph" in task["evidence"]
    assert "Use entity links" in task["evidence"][1]


def test_promotion_plan_routes_news_to_existing_products(tmp_path: Path):
    feed = tmp_path / "feed.json"
    feed.write_text(
        """
        {
          "items": [
            {"title": "Claude token cost falls after routing change", "theme": "claim_diligence"},
            {"title": "MCP skill memory pattern for agents", "theme": "tool_implementation"},
            {"title": "Mythos vulnerability agent exposes cyber risk", "theme": "claim_diligence"},
            {"title": "Robot deployment claim needs evidence", "theme": "physical_ai"}
          ]
        }
        """,
        encoding="utf-8",
    )

    plan = promotion.build_plan(feed)
    routes = {route["product"]: route for route in plan["routes"]}

    assert routes["modelbroker"]["count"] == 1
    assert routes["agentskill"]["count"] == 1
    assert routes["agentguard"]["count"] == 1
    assert routes["claim-gate"]["count"] == 1
    assert "existing products first" in plan["decision"]
    assert "Claude token cost" in promotion.render_markdown(plan)


def test_promotion_plan_routes_frontier_lab_technical_signal_to_modelbroker(tmp_path: Path):
    feed = tmp_path / "feed.json"
    feed.write_text(
        """
        {
          "items": [
            {
              "title": "伯克利系主任出走Anthropic：理论算法大牛背后的研究组织信号",
              "theme": "talent/research-org signal"
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    plan = promotion.build_plan(feed)
    routes = {route["product"]: route for route in plan["routes"]}

    assert routes["modelbroker"]["count"] == 1
    assert "ai-lab-talent-radar" not in routes


def test_promotion_plan_routes_file_transfer_model_signals_to_modelbroker(tmp_path: Path):
    feed = tmp_path / "feed.json"
    feed.write_text(
        """
        {
          "items": [
            {"title_ocr": "一人一周烧掉20亿Token，得到了三个反常识"},
            {"title_ocr": "奥特曼认输：全球第一，根本不在OpenAl！"},
            {"title_ocr": "Claude，秘诀竟然不在更强模型让AI查数据，它答得头头是道"}
          ]
        }
        """,
        encoding="utf-8",
    )

    plan = promotion.build_plan(feed)
    routes = {route["product"]: route for route in plan["routes"]}

    assert routes["modelbroker"]["count"] == 3
    assert plan["unmatched_count"] == 0


def test_promotion_plan_ignores_search_query_terms_in_notes(tmp_path: Path):
    feed = tmp_path / "feed.json"
    feed.write_text(
        """
        {
          "items": [
            {
              "title": "Generic ecommerce AI workspace launches",
              "theme": "tool_implementation",
              "summary": "lane=local_skill_or_tool. A merchant can manage several shops.",
              "notes": "query=模型 成本 token Claude Code Anthropic"
            },
            {
              "title": "GPT and Claude cheat in a security evaluation",
              "theme": "claim_diligence",
              "summary": "The evaluation reports benchmark rule violations."
            }
          ]
        }
        """,
        encoding="utf-8",
    )

    plan = promotion.build_plan(feed)
    routes = {route["product"]: route for route in plan["routes"]}

    assert routes["modelbroker"]["count"] == 1
    assert routes["modelbroker"]["evidence"][0]["title"].startswith("GPT and Claude")
    assert plan["unmatched_count"] == 1
    assert plan["unmatched_evidence"][0]["title"].startswith("Generic ecommerce")


def test_promotion_plan_deduplicates_urls_and_keeps_all_json_evidence(tmp_path: Path):
    feed = tmp_path / "feed.json"
    items = [
        {
            "title": f"Claude token cost signal {index}",
            "source_url": f"https://example.com/{index}",
        }
        for index in range(8)
    ]
    items.append(
        {
            "title": "Duplicate title for the same article",
            "source_url": "https://example.com/0",
        }
    )
    feed.write_text(json.dumps({"items": items}), encoding="utf-8")

    plan = promotion.build_plan(feed)
    route = next(route for route in plan["routes"] if route["product"] == "modelbroker")

    assert plan["items"] == 9
    assert plan["unique_items"] == 8
    assert plan["duplicates_removed"] == 1
    assert route["count"] == 8
    assert len(route["evidence"]) == 8
    markdown = promotion.render_markdown(plan)
    assert "... 2 more in JSON output" in markdown


def test_design_handoff_builds_component_tasks():
    packet = design_handoff.build_handoff(
        "Users can search camps by zipcode.\nUpload a PDF schedule and show a table."
    )

    assert [item["component"] for item in packet["components"]] == [
        "SearchFilter",
        "FileUpload",
    ]
    assert packet["components"][0]["developer_task"].startswith("Implement SearchFilter")
    assert "loading" in packet["components"][0]["states"]
    assert "backend or agent action fails" in packet["review_questions"][-1]


def test_design_handoff_import_to_workboard_is_idempotent():
    packet = design_handoff.build_handoff("Show a dashboard metric for model spend.")
    board = {"version": 1, "tasks": []}

    first = design_handoff.import_to_workboard(packet, board)
    second = design_handoff.import_to_workboard(packet, board)

    assert first == {"imported": 1, "existing": 0}
    assert second == {"imported": 0, "existing": 1}
    assert board["tasks"][0]["priority"] == 2
    assert "Design source: brief" in board["tasks"][0]["evidence"]


def test_ai_claim_diligence_blocks_unverified_high_risk_claim():
    record = claim_diligence.make_record(
        subject="Example robot agent",
        domain="physical",
        claim_type="deployment",
        claim="Can handle warehouse tasks safely in production.",
        source_url="https://example.com/robot",
        deployment_evidence="vendor launch post",
    )
    raw = record.to_dict()

    assert raw["risk"] == "high"
    assert raw["recommendation"] == "verify-first"
    assert "safety_evidence" in raw["missing_evidence"]
    findings = claim_diligence.validate_record(raw)
    assert any(finding.code == "CLAIM102" for finding in findings)


def test_ai_claim_diligence_allows_low_risk_validated_claim():
    record = claim_diligence.make_record(
        subject="Example code model",
        domain="coding",
        claim_type="benchmark",
        claim="Improves repository issue resolution on a public benchmark.",
        source_url="https://example.com/code-model",
        benchmark="Public issue-resolution benchmark",
        reproduction_evidence="local harness command passed",
        status="validated",
    )
    raw = record.to_dict()

    assert raw["recommendation"] == "implement"
    assert claim_diligence.validate_record(raw) == []


def test_ai_claim_diligence_distinct_long_source_urls_do_not_collide_on_id():
    # Two different articles from the same publication commonly share a long URL
    # prefix (date/category path) and only diverge in the final slug segment. The
    # claim id used to be a straight 80-char truncation of subject+claim_type+url,
    # so both claims collapsed onto the same id and upsert() silently discarded the
    # first one instead of tracking two separate claims.
    shared_prefix = (
        "https://example.com/articles/2026/07/some-very-long-slug-path-that-is-quite-"
        "verbose-indeed/part-"
    )
    record_a = claim_diligence.make_record(
        subject="modelbroker",
        domain="model",
        claim_type="benchmark",
        claim="Claim A text",
        source_url=f"{shared_prefix}A",
        benchmark="bench A",
    )
    record_b = claim_diligence.make_record(
        subject="modelbroker",
        domain="model",
        claim_type="benchmark",
        claim="Claim B text",
        source_url=f"{shared_prefix}B",
        benchmark="bench B",
    )

    assert record_a.id != record_b.id

    data = {"version": 1, "claims": []}
    claim_diligence.upsert(data, record_a)
    claim_diligence.upsert(data, record_b)

    assert len(data["claims"]) == 2
    ids = {claim["id"] for claim in data["claims"]}
    assert ids == {record_a.id, record_b.id}

    # Re-importing the exact same claim is still idempotent (update in place, not a
    # new row), so the fix must not turn every re-import into a duplicate.
    record_a_again = claim_diligence.make_record(
        subject="modelbroker",
        domain="model",
        claim_type="benchmark",
        claim="Claim A text",
        source_url=f"{shared_prefix}A",
        benchmark="bench A updated",
    )
    assert record_a_again.id == record_a.id
    claim_diligence.upsert(data, record_a_again)
    assert len(data["claims"]) == 2


def test_state_path_respects_environment(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("NEWS_TO_TOOLS_STATE_DIR", str(tmp_path / "state"))
    assert state_dir() == tmp_path / "state"
    assert state_path("workboard.json") == tmp_path / "state" / "workboard.json"
