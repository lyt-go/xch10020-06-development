"""室内试验领域服务：只对已由受理单签收的土样开放试验。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.handover_form import _sample_number, _sample_project
from app.store import store

# 未签收样品开试验时必须被拦下。
GATED_ACTIONS = {"开始试验"}


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


class LabTestService(BaseModuleService):
    MODULE = "lab_test"
    ENTITY = "试验记录"
    OPERATION_TERM = "开始试验"
    ACTION_HOLD = None
    LIST_FIELDS = ["试验编号", "样品编号", "所属项目", "试验项目", "试验方法", "试验结果", "试验人", "试验日期", "备注说明"]
    REQUIRED_FIELDS = ["试验编号", "样品编号", "试验项目"]
    STATUS_ORDER = ["待试验", "试验中", "已报告", "需重做"]
    ACTION_RULES = {"开始试验": "试验中", "提交报告": "已报告", "申请重做": "需重做"}
    NEGATIVE_ACTIONS = []

    def _check_received(self, values: dict[str, Any]) -> str | None:
        """试验室只接收受理单上实际签收的土样。"""
        number = _text(values.get("样品编号"))
        if not number:
            return "缺少样品编号，无法核对受理范围"
        project = _text(values.get("所属项目"))
        candidates = [
            row for row in store.rows("soil_sample")
            if _sample_number(row) == number
            and (not project or _sample_project(row) == project)
        ]
        if not candidates:
            return f"样品 {number} 不在土样档案中，不能开试验"
        # 凭「样品编号 + 送检受理单」精确核销：同编号的其他项目土样不能借用本单。
        signers = {
            _text(row.get("送检受理单"))
            for row in candidates
            if _text(row.get("送检受理单"))
        }
        if signers:
            # 已有受理单签收记录，样品可进入试验。
            return None
        # 尚未受理的样品必须继续办理后续交接，不能提前开试验。
        return (
            f"样品 {number} 尚未由送检受理单签收，试验室不能开试验；"
            "请先完成送检受理，再录入试验结果"
        )

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        if action in GATED_ACTIONS:
            entry = store.find(self.MODULE, entry_id)
            if entry is not None:
                combined = {**entry, **(values or {})}
                reason = self._check_received(combined)
                if reason:
                    return None, reason
        return super()._run_action(entry_id, action, values)
