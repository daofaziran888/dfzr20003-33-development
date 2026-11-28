"""__NAME__领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services import catalogue
from app.services.base import BaseModuleService
from app.store import store


class AuthenticationService(BaseModuleService):
    MODULE = "authentication"
    ENTITY = "认证"
    OPERATION_TERM = "签发认证"
    LIST_FIELDS = [
        "认证类型", "评审专家", "认证日期", "有效期限", "登记编号", "负责人",
        "封样取用回执", "签发状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["认证类型", "评审专家", "认证日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"签发认证": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        """签发认证必须依据封样取用回执绑定实物，并同步图录版面。"""
        if action != "签发认证":
            return super().run_action(entry_id, action)

        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        result = catalogue.issue_authentication(entry_id)
        if not result.get("ok"):
            return None, str(result.get("message", "签发认证失败"))
        return store.find(self.MODULE, entry_id), str(result.get("message", ""))

    def domain_snapshot(self) -> dict[str, Any]:
        snapshot = super().domain_snapshot()
        snapshot["issued"] = sum(
            1 for row in store.rows(self.MODULE) if catalogue.auth_issued(row)
        )
        snapshot["bound_by_receipt"] = sum(
            1 for row in store.rows(self.MODULE) if row.get("封样取用回执")
        )
        return snapshot
