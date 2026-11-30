"""送检受理单的领域行为测试（标准库 unittest，无需额外依赖）。

运行：cd backend && WORKBENCH_DB=/tmp/handover-test.sqlite3 .venv/bin/python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path


def _prepare_database() -> None:
    handle = tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False)
    handle.close()
    Path(handle.name).unlink(missing_ok=True)
    os.environ["WORKBENCH_DB"] = handle.name


_prepare_database()

from app.services import service_for  # noqa: E402
from app.store import store  # noqa: E402


class HandoverFlowTest(unittest.TestCase):
    def setUp(self) -> None:
        with store.edit_many(["handover_form", "soil_sample", "lab_test"]) as records:
            for rows in records.values():
                rows.clear()
        self.samples = service_for("soil_sample")
        self.forms = service_for("handover_form")
        self.lab = service_for("lab_test")

    def add_sample(self, project: str, number: str, *, status: str = "已取样") -> int:
        entry, missing = self.samples.create_entry(
            {"样品编号": number, "所属项目": project, "取样钻孔": "ZK-1", "取样深度": "3.0"}
        )
        self.assertEqual(missing, [])
        assert entry is not None
        if status in ("已取样", "已送检"):
            self.samples.run_action(entry["id"], "登记样品")
        if status == "已送检":
            self.samples.run_action(entry["id"], "送检登记")
        return int(entry["id"])

    def submit(self, handover_no: str, project: str, samples: str):
        entry, message = self.forms.submit_handover(
            {"交接编号": handover_no, "所属项目": project, "送检人": "张三", "样品编号": samples}
        )
        self.assertIsNotNone(entry, message)
        return entry, message

    # ---- 箱单只收本项目、已取样样品 ----

    def test_mixed_project_same_number_is_separated(self):
        self.add_sample("甲", "A")
        self.add_sample("甲", "B")
        self.add_sample("甲", "C")
        self.add_sample("乙", "C")

        form, _ = self.submit("H-1", "甲", "A,B,C")
        self.assertEqual(form["本次收样范围"], ["A", "B", "C"])
        self.assertEqual(form["样品数量"], 3)
        # 乙项目的同名 C 未被甲项目的箱单吞掉。
        self.assertEqual(form["冲突样品"], [])
        statuses = {
            (row["所属项目"], row["样品编号"]): row["status"]
            for row in store.rows("soil_sample")
            if row.get("所属项目")
        }
        self.assertEqual(statuses[("乙", "C")], "已取样")

        # 乙项目单独开单时只会拿到自己的 C。
        other, _ = self.submit("H-2", "乙", "C")
        self.assertEqual(other["本次收样范围"], ["C"])
        accepted = store.find("soil_sample", self._sample_id("乙", "C"))
        assert accepted is not None
        self.samples.run_action(accepted["id"], "确认结果")

    def test_other_project_number_cannot_enter_form(self):
        self.add_sample("甲", "A")
        self.add_sample("乙", "C")
        form, _ = self.submit("H-3", "甲", "C,乙:C")
        self.assertEqual(form["本次收样范围"], [])
        self.assertIn("C", form["未交付样品"])
        self.assertIn("C", form["待下次交接"])

    def test_unsampled_sample_cannot_enter_form(self):
        self.add_sample("甲", "A", status="待取样")
        form, _ = self.submit("H-4", "甲", "A")
        self.assertEqual(form["本次收样范围"], [])
        self.assertIn("A", form["未交付样品"])
        reason = form["待下次交接原因"][0]
        self.assertIn("尚未完成取样登记", reason["原因"])

    # ---- 同一土样不得同时处于两张有效单 ----

    def test_conflict_reports_form_and_next_handover(self):
        self.add_sample("甲", "A")
        self.add_sample("甲", "B")
        first, _ = self.submit("H-OLD", "甲", "A")
        self.forms.run_action(first["id"], "受理签收", {"受理人": "李四"})

        second, _ = self.submit("H-NEW", "甲", "A,B")
        self.assertEqual(second["本次收样范围"], ["B"])
        self.assertEqual(second["冲突样品"], ["A"])
        self.assertEqual(second["已在其他受理单"][0]["所在受理单"], "H-OLD")
        self.assertTrue(second["已在其他受理单"][0]["受理单状态"] == "已受理")
        # A 已签收，不再需要下一次交接；B 可在本单接收。
        self.assertEqual(second["待下次交接"], [])

    def test_retry_does_not_issue_second_form(self):
        self.add_sample("甲", "A")
        first, _ = self.submit("H-1", "甲", "A")
        again, message = self.submit("H-1", "甲", "A")
        self.assertEqual(first["id"], again["id"])
        self.assertIn("未增发新单", message)
        self.assertEqual(len(store.rows("handover_form")), 1)

    def test_retry_after_disconnect_returns_saved_scope(self):
        self.add_sample("甲", "A")
        self.add_sample("甲", "B")
        form, _ = self.submit("H-1", "甲", "A,B")
        self.forms.run_action(form["id"], "受理签收")
        found, message = self.forms.lookup_handover("H-1")
        self.assertIsNotNone(found)
        self.assertEqual(found["status"], "已受理")
        self.assertEqual(found["本次收样范围"], ["A", "B"])
        self.assertIn("A、B", message)

    def test_accept_twice_keeps_scope(self):
        self.add_sample("甲", "A")
        form, _ = self.submit("H-1", "甲", "A")
        _, first = self.forms.run_action(form["id"], "受理签收")
        again, second = self.forms.run_action(form["id"], "受理签收")
        self.assertIsNotNone(again)
        self.assertEqual(again["已受理样品"], ["A"])
        self.assertIn("已保存的收样范围", second)

    # ---- 试验室只接收实际交付的土样 ----

    def test_lab_rejects_unsigned_then_accepts_after_sign(self):
        self.add_sample("甲", "A")
        self.add_sample("甲", "B")
        test, _ = self.lab.create_entry(
            {"试验编号": "T-1", "样品编号": "B", "所属项目": "甲", "试验项目": "含水率"}
        )
        assert test is not None
        entry, message = self.lab.run_action(test["id"], "开始试验")
        self.assertIsNone(entry)
        self.assertIn("尚未由送检受理单签收", message)

        form, _ = self.submit("H-1", "甲", "A,B")
        self.forms.run_action(form["id"], "受理签收")
        entry, _ = self.lab.run_action(test["id"], "开始试验")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["status"], "试验中")

    def test_cross_project_same_number_not_unlocked(self):
        self.add_sample("甲", "C")
        self.add_sample("乙", "C")
        form, _ = self.submit("H-1", "甲", "C")
        self.forms.run_action(form["id"], "受理签收")
        test, _ = self.lab.create_entry(
            {"试验编号": "T-2", "样品编号": "C", "所属项目": "乙", "试验项目": "含水率"}
        )
        assert test is not None
        entry, message = self.lab.run_action(test["id"], "开始试验")
        self.assertIsNone(entry)
        self.assertIn("尚未由送检受理单签收", message)

    def test_unaccepted_sample_can_still_be_handed_over_later(self):
        self.add_sample("甲", "A")
        first, _ = self.submit("H-1", "甲", "A")
        # 未签收即撤回，A 回到可送状态并可进入下一张单。
        self.forms.run_action(first["id"], "撤回受理单")
        second, _ = self.submit("H-2", "甲", "A")
        self.assertEqual(second["本次收样范围"], ["A"])
        self.assertEqual(second["冲突样品"], [])

    def test_pending_form_blocks_same_sample(self):
        self.add_sample("甲", "A")
        self.submit("H-1", "甲", "A")
        second, _ = self.submit("H-2", "甲", "A")
        self.assertEqual(second["本次收样范围"], [])
        self.assertEqual(second["已在其他受理单"][0]["所在受理单"], "H-1")
        self.assertEqual(second["待下次交接"], ["A"])

    def _sample_id(self, project: str, number: str) -> int:
        row = next(
            row for row in store.rows("soil_sample")
            if row.get("所属项目") == project and row.get("样品编号") == number
        )
        return int(row["id"])


if __name__ == "__main__":
    unittest.main()
