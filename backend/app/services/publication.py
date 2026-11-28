"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services import catalogue
from app.services.base import BaseModuleService
from app.store import store


class PublicationService(BaseModuleService):
    MODULE = "publication"
    ENTITY = "出版物"
    OPERATION_TERM = "登记出版"
    LIST_FIELDS = [
        "出版物名称", "编著者", "出版社", "出版日期", "登记编号", "负责人",
        "图录类型", "图录状态", "缺证数量", "生效版本", "备注说明",
    ]
    REQUIRED_FIELDS = ["出版物名称", "编著者", "出版社"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "登记出版": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "缺证图录送审": "待确认",
    }
    NEGATIVE_ACTIONS = []

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        catalogue.ensure_scenario()
        rows, total = super().list_entries(**kwargs)
        for row in rows:
            if row.get("图录版面"):
                catalogue._refresh_catalogue(row)
        return rows, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        catalogue.ensure_scenario()
        entry = super().get_entry(entry_id)
        if entry is not None and entry.get("图录版面"):
            catalogue._refresh_catalogue(entry)
            entry = dict(entry)
            entry["图录摘要"] = catalogue.catalogue_summary(entry_id)
        return entry

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "缺证图录送审":
            result = catalogue.submit_review(entry_id)
            if not result.get("ok"):
                return None, str(result.get("message", "缺证图录送审失败"))
            return store.find(self.MODULE, entry_id), str(result.get("message", ""))
        return super().run_action(entry_id, action)

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        catalogues = catalogue.list_catalogues()
        snapshot["catalogues"] = len(catalogues)
        snapshot["catalogues_with_missing_certificate"] = sum(
            1 for item in catalogues if item.get("缺证异常")
        )
        snapshot["catalogues_pending_reprint"] = sum(
            1 for item in catalogues if item.get("是否需补印")
        )
        return snapshot
