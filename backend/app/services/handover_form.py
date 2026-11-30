"""送检受理单：按项目打包土样批量送检，记录实际交付与试验室受理范围。

一支土样由「所属项目 + 样品编号」共同定位：不同项目允许出现同编号土样，
但箱单只接收本项目的样品，核销时也只按本单记录的土样主键处理。
"""
from __future__ import annotations

from datetime import date
import re
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

ACTIVE_STATUSES = ("待受理", "已受理")
ITEM_DELIVERED = "已交付"
ITEM_ACCEPTED = "已签收"
ITEM_CONFLICT = "冲突"
ITEM_REJECTED = "不可交付"

# 受理单上可以一次登记多支土样；前端文本框、逗号串或数组都接受。
SPLIT_PATTERN = re.compile(r"[,，、;；\r\n\t ]+")


def _first(values: dict[str, Any], *names: str) -> Any:
    for name in names:
        if name in values and values[name] not in (None, ""):
            return values[name]
    return None


def _text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _split_samples(value: Any) -> list[tuple[str, str | None]]:
    """把多种入参形式归一成 [(样品编号, 所属项目或 None), ...]，保持顺序去重。"""
    raw: list[Any]
    if value is None:
        raw = []
    elif isinstance(value, (list, tuple, set)):
        raw = list(value)
    elif isinstance(value, dict):
        raw = [value]
    else:
        raw = [part for part in SPLIT_PATTERN.split(str(value)) if part.strip()]
    result: list[tuple[str, str | None]] = []
    seen: set[tuple[str, str | None]] = set()
    for item in raw:
        project: str | None = None
        if isinstance(item, dict):
            number = _first(item, "样品编号", "土样编号", "sample_no", "sample", "number")
            project = _text(_first(item, "所属项目", "项目编号", "project", "project_no")) or None
        else:
            number = item
        number = _text(number)
        if not number:
            continue
        key = (number, project)
        if key not in seen:
            seen.add(key)
            result.append(key)
    return result


def _today() -> str:
    return date.today().isoformat()


def _sample_project(row: dict[str, Any]) -> str:
    """土样的项目归属：优先取样品自身字段，其次沿取样钻孔回查钻孔档案。"""
    direct = _text(_first(row, "所属项目", "项目编号", "项目名称"))
    if direct:
        return direct
    borehole_no = _text(_first(row, "取样钻孔", "钻孔编号"))
    if not borehole_no:
        return ""
    for borehole in store.rows("borehole_record"):
        if _text(_first(borehole, "钻孔编号")) == borehole_no:
            return _text(_first(borehole, "所属项目", "项目编号", "项目名称"))
    return ""


def _sample_number(row: dict[str, Any]) -> str:
    return _text(row.get("样品编号"))


def _active_forms(exclude_id: int | None = None) -> list[dict[str, Any]]:
    return [
        form for form in store.rows("handover_form")
        if form.get("status") in ACTIVE_STATUSES and form.get("id") != exclude_id
    ]


def _delivered_item(form: dict[str, Any], sample: dict[str, Any]) -> bool:
    return any(
        item.get("状态") in (ITEM_DELIVERED, ITEM_ACCEPTED)
        and item.get("土样ID") == sample.get("id")
        and _text(item.get("所属项目")) == _sample_project(sample)
        for item in form.get("样品明细", [])
    )


def _active_form_for(sample: dict[str, Any]) -> dict[str, Any] | None:
    for form in _active_forms():
        if _delivered_item(form, sample):
            return form
    return None


def _item_message(form: dict[str, Any]) -> str:
    if form.get("status") == "已受理":
        return f"已在受理单 {form.get('交接编号')} 签收，无需重复送检"
    return (
        f"已在受理单 {form.get('交接编号')}（{form.get('status')}），"
        "同一土样不能同时处在两张有效受理单里；如该单撤回，可安排下一次交接"
    )


def _next_action(form: dict[str, Any]) -> str:
    if form.get("status") == "已受理":
        return "无需重复送检"
    return "等待受理单处理或撤回后安排下一次交接"


class HandoverFormService(BaseModuleService):
    MODULE = "handover_form"
    ENTITY = "送检受理单"
    OPERATION_TERM = "提交送检"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "交接编号", "所属项目", "送检人", "送检日期", "样品编号", "样品数量",
        "受理人", "受理日期", "受理结果", "备注说明",
    ]
    REQUIRED_FIELDS = ["交接编号", "所属项目"]
    STATUS_ORDER = ["待受理", "已受理", "已撤回"]
    ACTION_RULES = {
        "提交送检": "待受理",
        "受理签收": "已受理",
        "撤回受理单": "已撤回",
    }
    NEGATIVE_ACTIONS = []

    # ---------- 登记 / 提交 ----------

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit_many([self.MODULE, "soil_sample"]):
            entry, missing = self._create_entry(values)
        if entry is not None:
            return entry, []
        if isinstance(missing, list):
            return None, missing
        return None, [str(missing)] if missing else ["送检受理单未能登记"]

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str] | str]:
        handover_no = _text(_first(values, "交接编号", "交接单号", "受理单号", "handover_no", "form_no"))
        project = _text(_first(values, "所属项目", "项目编号", "project", "project_no"))
        missing = [
            label
            for label, present in (("交接编号", handover_no), ("所属项目", project))
            if not present
        ]
        if missing:
            return None, missing

        # 按交接编号回查：断线重投或重复点击都返回同一张单，绝不增发。
        existing = next(
            (row for row in store.rows(self.MODULE) if _text(row.get("交接编号")) == handover_no),
            None,
        )
        if existing is not None:
            return existing, []

        requested = _split_samples(
            _first(values, "样品编号", "送检样品", "土样编号", "样品列表", "样品明细", "samples", "sample_nos")
        )
        if not requested:
            return None, "请至少选择一支送检土样"

        rows = store.rows(self.MODULE)
        samples = store.rows("soil_sample")

        items: list[dict[str, Any]] = []
        delivered: list[str] = []
        conflicts: list[str] = []
        rejected: list[str] = []
        next_handover: list[str] = []
        next_reasons: list[dict[str, str]] = []
        elsewhere: list[dict[str, str]] = []

        for number, item_project in requested:
            # 项目必须与箱单一致；不同项目的同编号土样在这里被隔开。
            if item_project and item_project != project:
                rejected.append(number)
                items.append(self._item(
                    number, item_project, None, ITEM_REJECTED, "否",
                    f"该样品属于项目 {item_project}，与本单项目 {project} 不同，已隔开",
                    suggestion="按所属项目另开受理单",
                ))
                self._queue_next(number, "所属项目不同，需按项目另开受理单", next_handover, next_reasons)
                continue

            same_number = [row for row in samples if _sample_number(row) == number]
            matches = [row for row in same_number if _sample_project(row) == project]
            if not matches:
                rejected.append(number)
                if same_number:
                    owners = "、".join(sorted({_sample_project(row) or "未标注项目" for row in same_number}))
                    message = (
                        f"项目 {project} 下没有样品 {number}；同编号土样属于项目 {owners}，"
                        "不同项目不能混入本单"
                    )
                else:
                    message = f"样品 {number} 不存在，无法送检"
                items.append(self._item(
                    number, project, None, ITEM_REJECTED, "否", message,
                    suggestion="核对项目与样品编号后重新提交",
                ))
                self._queue_next(number, message, next_handover, next_reasons)
                continue

            sample = matches[0]
            status = _text(sample.get("status"))
            if status == "待取样":
                rejected.append(number)
                message = f"样品 {number} 尚未完成取样登记，不能进入箱单"
                items.append(self._item(
                    number, project, sample.get("id"), ITEM_REJECTED, "否", message,
                    suggestion="完成取样登记后再安排下一次交接",
                ))
                self._queue_next(number, "尚未完成取样登记", next_handover, next_reasons)
                continue
            if status == "检测完成":
                rejected.append(number)
                message = f"样品 {number} 已完成检测，无需送检"
                items.append(self._item(
                    number, project, sample.get("id"), ITEM_REJECTED, "否", message,
                    suggestion="无需再送检",
                ))
                continue

            holder = _active_form_for(sample)
            if holder is not None:
                conflicts.append(number)
                message = _item_message(holder)
                items.append(self._item(
                    number, project, sample.get("id"), ITEM_CONFLICT, "否", message,
                    suggestion=_next_action(holder), form_no=_text(holder.get("交接编号")),
                    form_status=_text(holder.get("status")),
                ))
                elsewhere.append({
                    "样品编号": number,
                    "所属项目": project,
                    "所在受理单": _text(holder.get("交接编号")),
                    "受理单状态": _text(holder.get("status")),
                    "说明": message,
                })
                if holder.get("status") != "已受理":
                    self._queue_next(number, f"被受理单 {holder.get('交接编号')} 占用，待其处理", next_handover, next_reasons)
                continue

            if status == "已送检":
                # 旧流程直接送检、没有受理单记录的样品，不接受重复进箱。
                conflicts.append(number)
                message = f"样品 {number} 已送检，未找到对应受理单，不能重复进入箱单"
                items.append(self._item(
                    number, project, sample.get("id"), ITEM_CONFLICT, "否", message,
                    suggestion="联系试验室核对已送检记录",
                ))
                continue

            if status not in ("已取样",):
                rejected.append(number)
                message = f"样品 {number} 当前状态为「{status or '未知'}」，不能送检"
                items.append(self._item(
                    number, project, sample.get("id"), ITEM_REJECTED, "否", message,
                    suggestion="核对样品状态后再交接",
                ))
                self._queue_next(number, "样品状态不满足送检条件", next_handover, next_reasons)
                continue

            delivered.append(number)
            items.append(self._item(
                number, project, sample.get("id"), ITEM_DELIVERED, "是",
                "随本单交付，等待试验室签收",
                suggestion="本单可接收",
            ))

        delivered_pairs = [
            item for item in items if item.get("状态") == ITEM_DELIVERED
        ]
        summary = self._summary(delivered, conflicts, rejected, next_handover, elsewhere)
        form = {
            "id": max((int(row.get("id", 0)) for row in rows), default=0) + 1,
            "status": "待受理",
            "pending": True,
            "abnormal": bool(conflicts or rejected),
            "交接编号": handover_no,
            "所属项目": project,
            "送检人": _text(_first(values, "送检人", "送检单位", "sender", "submitter")),
            "送检日期": _text(_first(values, "送检日期", "handover_date")) or _today(),
            "样品编号": "、".join(delivered),
            "样品数量": len(delivered),
            "受理人": "",
            "受理日期": "",
            "受理结果": summary,
            "备注说明": _text(_first(values, "备注说明", "remark", "备注")),
            # ---- 机器可读明细 ----
            "样品明细": items,
            "本次收样范围": delivered,
            "本次可接收样品": delivered,
            "送检交付样品": delivered,
            "冲突样品": conflicts,
            "未交付样品": [item["样品编号"] for item in items if item.get("状态") != ITEM_DELIVERED],
            "待下次交接": next_handover,
            "待下次交接原因": next_reasons,
            "已在其他受理单": elsewhere,
            "交付样品数": len(delivered_pairs),
            "handover_no": handover_no,
            "project": project,
        }
        rows.append(form)
        return self._decorate(form), []

    @staticmethod
    def _queue_next(number: str, reason: str, numbers: list[str], reasons: list[dict[str, str]]) -> None:
        if number not in numbers:
            numbers.append(number)
            reasons.append({"样品编号": number, "原因": reason})

    @staticmethod
    def _item(
        number: str,
        project: str,
        sample_id: Any,
        state: str,
        receivable: str,
        message: str,
        *,
        suggestion: str = "",
        form_no: str = "",
        form_status: str = "",
    ) -> dict[str, Any]:
        return {
            "样品编号": number,
            "所属项目": project,
            "土样ID": sample_id,
            "状态": state,
            "可接收": receivable,
            "说明": message,
            "建议": suggestion,
            "所在受理单": form_no,
            "所在受理单状态": form_status,
            "sample_no": number,
            "project": project,
            "sample_id": sample_id,
            "state": state,
            "receivable": receivable,
            "message": message,
            "form_no": form_no,
        }

    @staticmethod
    def _summary(
        delivered: list[str],
        conflicts: list[str],
        rejected: list[str],
        next_handover: list[str],
        elsewhere: list[dict[str, str]],
    ) -> str:
        def joined(values: list[str]) -> str:
            return "、".join(values) if values else "无"

        holder = "；".join(
            f"{row['样品编号']} 在受理单 {row['所在受理单']}（{row['受理单状态']}）"
            for row in elsewhere
        )
        parts = [
            f"本次可接收：{joined(delivered)}",
            f"冲突：{joined(conflicts)}" + (f"（{holder}）" if holder else ""),
            f"不可交付：{joined(rejected)}",
            f"待安排下一次交接：{joined(next_handover)}",
        ]
        return "；".join(parts)

    @staticmethod
    def _decorate(entry: dict[str, Any]) -> dict[str, Any]:
        """补齐跨模块读取用的稳定键名。"""
        entry.setdefault("items", entry.get("样品明细", []))
        entry.setdefault("received_samples", entry.get("本次收样范围", []))
        entry.setdefault("accepted_samples", entry.get("已受理样品", []))
        entry.setdefault("conflicts", entry.get("冲突样品", []))
        entry.setdefault("next_handover", entry.get("待下次交接", []))
        entry.setdefault("result", entry.get("受理结果", ""))
        entry.setdefault("handover_no", entry.get("交接编号", ""))
        entry.setdefault("project", entry.get("所属项目", ""))
        return entry

    # ---------- 受理 / 撤回 ----------

    def submit_handover(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        """批量送检入口：一张箱单一次提交，按交接编号幂等。"""
        handover_no = _text(_first(values, "交接编号", "交接单号", "受理单号", "handover_no", "form_no"))
        with store.edit_many([self.MODULE, "soil_sample"]):
            existing = next(
                (row for row in store.rows(self.MODULE) if _text(row.get("交接编号")) == handover_no),
                None,
            )
            if existing is not None:
                return self._decorate(existing), (
                    f"交接编号 {handover_no} 已提交（当前「{existing.get('status')}」），"
                    "按编号回查原受理结果，未增发新单"
                )
            entry, missing = self._create_entry(values)
            if missing:
                return None, f"缺少必填字段：{'、'.join(missing)}"
            if entry is None:
                return None, "送检受理单未能登记"
            return entry, (
                f"受理单 {entry.get('交接编号')} 已提交：本次交付 "
                f"{'、'.join(entry.get('本次收样范围', [])) or '无'}；"
                f"冲突 {'、'.join(entry.get('冲突样品', [])) or '无'}；"
                f"待下次交接 {'、'.join(entry.get('待下次交接', [])) or '无'}"
            )

    def lookup_handover(self, handover_no: str) -> tuple[dict[str, Any] | None, str]:
        handover_no = _text(handover_no)
        entry = next(
            (row for row in store.rows(self.MODULE) if _text(row.get("交接编号")) == handover_no),
            None,
        )
        if entry is None:
            return None, f"交接编号 {handover_no} 没有对应的受理单"
        scope = entry.get("本次收样范围", [])
        label = "已签收收样范围" if entry.get("status") == "已受理" else "已保存收样范围"
        return self._decorate(entry), (
            f"受理单 {handover_no} 当前状态「{entry.get('status')}」，"
            f"{label}：{'、'.join(scope) or '无'}"
        )

    def run_action(
        self, entry_id: int, action: str, values: dict[str, Any] | None = None
    ) -> tuple[dict[str, Any] | None, str]:
        values = values or {}
        if action in ("受理签收", "签收", "受理", "接收", "实验室受理"):
            with store.edit_many([self.MODULE, "soil_sample"]):
                return self._accept(entry_id, values)
        if action in ("撤回受理单", "撤回", "作废", "取消受理单"):
            with store.edit_many([self.MODULE, "soil_sample"]):
                return self._withdraw(entry_id)
        if action in ("提交送检", "提交", "重新提交"):
            with store.edit_many([self.MODULE, "soil_sample"]):
                return self._resubmit(entry_id)
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _resubmit(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已撤回":
            return None, f"受理单 {entry.get('交接编号')} 已撤回，不能再提交；请使用原交接编号重新登记"
        return self._decorate(entry), (
            f"本次交接已提交，按交接编号 {entry.get('交接编号')} 返回已保存的受理结果"
        )

    def _accept(self, entry_id: int, values: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已受理":
            # 断线重投签收请求：返回已保存的收样范围，不重复核销。
            return self._decorate(entry), (
                f"受理单 {entry.get('交接编号')} 已签收，返回已保存的收样范围："
                f"{'、'.join(entry.get('已受理样品', [])) or '无'}"
            )
        if entry.get("status") != "待受理":
            return None, f"受理单 {entry.get('交接编号')} 当前状态为「{entry.get('status')}」，不能签收"

        samples = store.rows("soil_sample")
        accepted: list[str] = []
        # 只核销本单实际交付、且未被其他有效受理单占用的土样。
        delivered = [item for item in entry.get("样品明细", []) if item.get("状态") == ITEM_DELIVERED]
        if not delivered:
            return None, f"受理单 {entry.get('交接编号')} 没有实际交付的土样，不能受理"

        for item in delivered:
            sample = next(
                (
                    row for row in samples
                    if row.get("id") == item.get("土样ID")
                    and _sample_project(row) == entry.get("所属项目")
                    and _sample_number(row) == item.get("样品编号")
                ),
                None,
            )
            other = _active_form_for(sample) if sample is not None else None
            if other is not None and other.get("id") != entry.get("id"):
                item["状态"] = ITEM_CONFLICT
                item["可接收"] = "否"
                item["所在受理单"] = _text(other.get("交接编号"))
                item["所在受理单状态"] = _text(other.get("status"))
                item["说明"] = _item_message(other)
                continue
            if sample is None:
                item["状态"] = ITEM_REJECTED
                item["可接收"] = "否"
                item["说明"] = "签收时未找到本项目的对应土样，未核销"
                continue
            if _text(sample.get("status")) == "待取样":
                item["状态"] = ITEM_REJECTED
                item["可接收"] = "否"
                item["说明"] = "签收时样品尚未完成取样登记，未核销"
                continue
            sample["status"] = "已送检"
            sample["pending"] = True
            sample["abnormal"] = False
            sample["送检受理单"] = entry.get("交接编号")
            item["状态"] = ITEM_ACCEPTED
            item["可接收"] = "是"
            item["说明"] = f"试验室已签收，受理单 {entry.get('交接编号')}"
            item["签收日期"] = _text(_first(values, "受理日期", "签收日期")) or _today()
            accepted.append(item.get("样品编号", ""))

        entry["status"] = "已受理"
        entry["pending"] = True
        entry["受理人"] = _text(_first(values, "受理人", "签收人", "receiver")) or "试验室"
        entry["受理日期"] = _text(_first(values, "受理日期", "签收日期")) or _today()
        entry["已受理样品"] = accepted
        entry["签收范围"] = accepted
        entry["accepted_samples"] = accepted
        # 签收后「本次收样范围」以试验室实际接收为准，交付但未核销的进入未受理清单。
        entry["送检交付样品"] = list(entry.get("本次收样范围", []))
        entry["本次收样范围"] = accepted
        entry["received_samples"] = accepted
        entry["未受理样品"] = [
            item["样品编号"] for item in entry.get("样品明细", [])
            if item.get("状态") != ITEM_ACCEPTED
        ]
        entry["受理结果"] = (
            f"试验室已签收：{'、'.join(accepted) if accepted else '无'}；"
            f"未受理：{'、'.join(entry['未受理样品']) or '无'}"
        )
        entry["result"] = entry["受理结果"]
        return self._decorate(entry), f"受理单 {entry.get('交接编号')} 已签收，收样范围：{'、'.join(accepted) or '无'}"

    def _withdraw(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已撤回":
            return self._decorate(entry), f"受理单 {entry.get('交接编号')} 已撤回"
        if entry.get("status") == "已受理":
            return None, f"受理单 {entry.get('交接编号')} 已由试验室签收，不能撤回"
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["受理结果"] = entry.get("受理结果", "") + "；受理单已撤回，未签收样品可安排下一次交接"
        entry["result"] = entry["受理结果"]
        return self._decorate(entry), f"受理单 {entry.get('交接编号')} 已撤回，未受理样品可继续办理后续交接"


SERVICE = HandoverFormService()
