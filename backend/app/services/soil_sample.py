"""土样采集领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.handover_form import _sample_project
from app.store import store


class SoilSampleService(BaseModuleService):
    MODULE = "soil_sample"
    ENTITY = "土样档案"
    OPERATION_TERM = "登记样品"
    ACTION_HOLD = None
    LIST_FIELDS = ["样品编号", "所属项目", "取样钻孔", "取样深度", "样品类型", "取样方法", "取样人", "取样日期", "备注说明"]
    REQUIRED_FIELDS = ["样品编号", "取样钻孔", "取样深度"]
    STATUS_ORDER = ["待取样", "已取样", "已送检", "检测完成"]
    ACTION_RULES = {"登记样品": "已取样", "送检登记": "已送检", "确认结果": "检测完成"}
    NEGATIVE_ACTIONS = []

    def _run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and action == "送检登记":
            # 批量送检只认受理单：单支「送检登记」不得绕过交接箱单。
            form = next(
                (
                    row for row in store.rows("handover_form")
                    if row.get("status") == "已受理"
                    and entry.get("id") in {
                        item.get("土样ID") for item in row.get("样品明细", [])
                        if item.get("状态") == "已签收"
                    }
                    and str(row.get("所属项目", "")).strip() == _sample_project(entry)
                ),
                None,
            )
            if form is None:
                return None, (
                    f"样品 {entry.get('样品编号')} 尚未由送检受理单签收；"
                    "请通过批量送检提交交接，不能单支直接登记送检"
                )
        return super()._run_action(entry_id, action, values)
