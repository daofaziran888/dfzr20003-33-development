"""图录缺证送审与付印回执测试。

覆盖：缺证异常下的送审入口、封样取用回执绑定签发、未签发作品禁止冒用
已认证标签、回执只覆盖列出的版面、留档快照不被后续补证改写、印务核对
实际版面并据此判断补印。
"""
from __future__ import annotations

import pytest

from app.services import catalogue, pipeline
from app.store import store


@pytest.fixture(autouse=True)
def scenario():
    """每个用例重建干净的内存数据，并把县馆小册场景恢复到缺证待办。"""
    from app.seed import SEED_ROWS

    for module, rows in SEED_ROWS.items():
        store._tables[module] = [dict(row) for row in rows]
    catalogue._CATALOGUE_READY = False
    pipeline.bootstrap_cross_references()
    catalogue.ensure_scenario()
    yield


class TestCatalogueMissingCertificate:
    def test_catalogue_records_title_and_publish_date(self):
        result = catalogue.create_catalogue(
            "县馆器物图录", "2026-12-01",
            [
                {"版面号": "P1", "作品ID": 1, "认证ID": 1},
                {"版面号": "P2", "作品ID": 3, "认证ID": 3},
            ],
            editor="县馆编辑部",
        )
        assert result["ok"] is True
        pub = store.find("publication", result["catalogue"]["出版物ID"])
        assert pub["出版物名称"] == "县馆器物图录"
        assert pub["出版日期"] == "2026-12-01"
        assert result["catalogue"]["缺证版面"] == ["P2"]

    def test_catalogue_requires_publish_date(self):
        result = catalogue.create_catalogue("无日期图录", "", [{"版面号": "P1"}])
        assert result["ok"] is False
        assert "出版日期" in result["message"]

    def test_missing_certificate_is_abnormal_but_reviewable(self):
        summary = catalogue.catalogue_summary(4)
        assert summary["缺证异常"] is True
        assert summary["缺证版面"] == ["P3"]

        review = catalogue.submit_review(4, actor="编辑")
        assert review["ok"] is True
        assert catalogue.catalogue_summary(4)["图录状态"] == "已送审"

        task_types = [t["类型"] for t in catalogue.catalogue_summary(4)["待办任务"]]
        assert "缺证图录送审" in task_types

    def test_print_receipt_blocked_before_review(self):
        result = catalogue.create_print_receipt(4, ["P1", "P2"])
        assert result["ok"] is False
        assert "送审" in result["message"]

    def test_two_tasks_pending_at_submission(self):
        tasks = {
            task["类型"]: task for task in catalogue.catalogue_summary(4)["待办任务"]
        }
        assert tasks["县展印样请求"]["状态"] == "待办"
        assert tasks["县展印样请求"]["提交人"] == "编辑"
        assert tasks["末件签发依据"]["状态"] == "待办"
        assert tasks["末件签发依据"]["提交人"] == "补证员"
        assert tasks["末件签发依据"]["封样取用回执"] == "QY-0003"


class TestAuthenticationIssuance:
    def test_issue_requires_sample_receipt(self):
        auth = store.find("authentication", 3)
        auth.pop("封样取用回执", None)
        result = catalogue.issue_authentication(3)
        assert result["ok"] is False
        assert "封样取用回执" in result["message"]

    def test_issue_rejects_mismatched_receipt(self):
        result = catalogue.issue_authentication(3, receipt_no="QY-9999")
        assert result["ok"] is False
        assert "不一致" in result["message"]

    def test_issue_binds_physical_work_and_updates_page(self):
        result = catalogue.issue_authentication(3)
        assert result["ok"] is True
        auth = store.find("authentication", 3)
        assert auth["status"] == "已确认"
        assert auth["封样取用回执"] == "QY-0003"
        page = next(p for p in catalogue.catalogue_summary(4)["图录版面"] if p["版面号"] == "P3")
        assert page["证书状态"] == "已发证"
        assert page["版面状态"] == "已证实版面"

    def test_authentication_action_flows_through_receipt(self):
        from app.services.authentication import AuthenticationService

        entry, message = AuthenticationService().run_action(3, "签发认证")
        assert entry is not None
        assert entry["status"] == "已确认"
        assert "封样取用回执" in message

    def test_issue_resolves_issuance_task(self):
        catalogue.issue_authentication(3)
        tasks = catalogue.catalogue_summary(4)["图录任务"]
        basis = next(t for t in tasks if t["类型"] == "末件签发依据")
        assert basis["状态"] == "已办理"


class TestPrintReceiptScope:
    def test_unissued_work_cannot_carry_certified_label(self):
        catalogue.submit_review(4)
        result = catalogue.create_print_receipt(
            4, ["P1", "P2", "P3"], labels={"P3": "已认证"},
        )
        assert result["ok"] is False
        assert "未签发" in result["message"]

    def test_unissued_page_can_print_as_pending(self):
        catalogue.submit_review(4)
        result = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        assert result["ok"] is True
        snapshot = {item["版面号"]: item for item in result["receipt"]["版面列表"]}
        assert snapshot["P3"]["认证标签"] == "待核"
        assert snapshot["P3"]["证书状态"] == "缺证"
        assert result["receipt"]["版面情况"] == "齐页"

    def test_receipt_only_covers_listed_pages(self):
        catalogue.submit_review(4)
        result = catalogue.create_print_receipt(
            4, ["P1", "P2"], labels={"P1": "已认证", "P2": "已认证"}, purpose="印样",
        )
        assert result["ok"] is True
        receipt = result["receipt"]
        assert [item["版面号"] for item in receipt["版面列表"]] == ["P1", "P2"]
        assert receipt["版面情况"] == "缩编"
        assert receipt["用途"] == "印样"

    def test_receipt_rejects_unknown_page(self):
        catalogue.submit_review(4)
        result = catalogue.create_print_receipt(4, ["P1", "P9"])
        assert result["ok"] is False
        assert "P9" in result["message"]

    def test_archived_receipt_unchanged_by_later_supplement(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        receipt_no = created["receipt"]["回执号"]
        assert catalogue.issue_authentication(3)["ok"] is True

        archived = catalogue.get_receipt(receipt_no)
        snapshot = {item["版面号"]: item for item in archived["版面列表"]}
        assert snapshot["P3"]["证书状态"] == "缺证"
        assert snapshot["P3"]["认证标签"] == "待核"

        summary = catalogue.catalogue_summary(4)
        live = {p["版面号"]: p for p in summary["图录版面"]}
        assert live["P3"]["证书状态"] == "已发证"

    def test_new_page_after_supplement_needs_own_receipt(self):
        catalogue.submit_review(4)
        first = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        receipt_no = first["receipt"]["回执号"]

        added = catalogue.add_catalogue_page(4, "P4", work_id=3, authentication_id=3)
        assert added["ok"] is True

        archived = catalogue.get_receipt(receipt_no)
        assert "P4" not in [item["版面号"] for item in archived["版面列表"]]

        verify = catalogue.verify_receipt(receipt_no, ["P1", "P2", "P3", "P4"])
        assert "P4" in verify["多页"]
        assert verify["未覆盖版面"] == ["P4"]
        assert verify["需另行开回执"] is True

    def test_duplicate_page_rejected(self):
        catalogue.submit_review(4)
        result = catalogue.create_print_receipt(4, ["P1", "P1"])
        assert result["ok"] is False


class TestPressVerification:
    def test_short_shipment_triggers_reprint(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        verify = catalogue.verify_receipt(created["receipt"]["回执号"], ["P1", "P2"])
        assert verify["版面情况"] == "缩编"
        assert verify["缺页"] == ["P3"]
        assert verify["需补印"] is True

    def test_complete_shipment_needs_no_reprint(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2"])
        verify = catalogue.verify_receipt(created["receipt"]["回执号"], ["P1", "P2"])
        assert verify["版面情况"] == "齐页"
        assert verify["需补印"] is False
        assert verify["图录完整性"] == "缩编"

    def test_over_shipment_not_covered_by_receipt(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2"])
        verify = catalogue.verify_receipt(created["receipt"]["回执号"], ["P1", "P2", "P3"])
        assert verify["版面情况"] == "超页"
        assert verify["多页"] == ["P3"]
        assert verify["未覆盖版面"] == ["P3"]

    def test_mixed_missing_and_extra_reported_together(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2"])
        added = catalogue.add_catalogue_page(4, "P4", work_id=3, authentication_id=3)
        assert added["ok"] is True
        verify = catalogue.verify_receipt(
            created["receipt"]["回执号"], ["P1", "P4"], {"P4": "已认证"},
        )
        assert verify["版面情况"] == "缺页且超页"
        assert verify["缺页"] == ["P2"]
        assert verify["多页"] == ["P4"]
        assert verify["需补印"] is True

    def test_missing_certificate_misuse_detected(self):
        catalogue.submit_review(4)
        created = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        verify = catalogue.verify_receipt(
            created["receipt"]["回执号"], ["P1", "P2", "P3"], {"P3": "已认证"},
        )
        assert verify["冒用证书"] == [
            {"版面号": "P3", "冒用标签": "已认证", "实际证书状态": "缺证"}
        ]
        assert verify["需补印"] is True

    def test_reprint_status_uses_latest_verifications(self):
        catalogue.submit_review(4)
        first = catalogue.create_print_receipt(4, ["P1", "P2"])
        second = catalogue.create_print_receipt(4, ["P1", "P2", "P3"])
        catalogue.verify_receipt(first["receipt"]["回执号"], ["P1", "P2"])
        catalogue.verify_receipt(second["receipt"]["回执号"], ["P1", "P2"])

        status = catalogue.reprint_status(4)
        assert status["回执数"] == 2
        assert status["需补印回执"] == [second["receipt"]["回执号"]]
        assert status["缺页"] == ["P3"]
        assert status["是否需补印"] is True


class TestCatalogueEndpoints:
    def test_endpoints_round_trip(self):
        from app.main import app

        # 不依赖 httpx TestClient：直接调用路由函数，验证 HTTP 层契约。
        from app.routers import catalogue as router_module

        assert router_module.list_catalogues()["total"] >= 1
        review = router_module.submit_review(4, None)
        assert review["ok"] is True
        receipt = router_module.create_receipt(
            4, router_module.ReceiptPayload(page_nos=["P1", "P2"], purpose="印样"),
        )
        assert receipt["ok"] is True
        no = receipt["receipt"]["回执号"]
        assert router_module.get_receipt(no)["回执号"] == no
        verified = router_module.verify_receipt(
            no, router_module.VerifyPayload(actual_pages=["P1", "P2"]),
        )
        assert verified["需补印"] is False
        assert app is not None
