"""外借管理领域服务。

归还状态流转按两段交接凭据接续，不再用一个「确认归还」动作直接结清：

    申请中 → 已批准 → 已借出/逾期未还 → 馆外交还 → 库房收件
                                              ↘ 异常处置中 →（移交经办人后）
    库房收件 / 异常处置中 → 归还结清（仅由「归还结清」动作触发，且只触发一次）

规则要点：
- 批准借出前校验藏品档案「再借资格」，异常未移交、未结清的藏品不可再次外借；
- 「归还结清」必须双凭据齐套；开箱异常未指定具体经办人时拒绝结清；
- 已结清的借展档案再次触发结清直接拒绝，同一笔收件重投办不出第二份结清；
- 藏品档案的当前责任人、再借资格、责任凭据随结清动作接续。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.store import store
from app.services.return_handover import ReturnHandoverService

ARTIFACT_MODULE = "artifact_register"
HANDOVER_MODULE = "return_handover"
RETURN_OPEN_STATUSES = ("已借出", "逾期未还", "馆外交还", "库房收件", "异常处置中")


class LoanOutService(BaseModuleService):
    MODULE = "loan_out"
    ENTITY = "借展档案"
    OPERATION_TERM = "提交申请"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "藏品编号", "借用单位", "借展项目", "借出日期", "应还日期", "经办人",
        "归还状态", "归还号", "凭据时序", "到达冲突", "备注说明",
    ]
    REQUIRED_FIELDS = ["藏品编号", "借用单位", "借展项目"]
    STATUS_ORDER = [
        "申请中", "已批准", "已借出", "逾期未还",
        "馆外交还", "库房收件", "异常处置中", "归还结清",
    ]
    ACTION_RULES = {
        "提交申请": "已批准",
        "批准借出": "已借出",
        "催还通知": "逾期未还",
        "归还结清": "归还结清",
    }
    # 各动作允许的来源状态；归还阶段的状态由归还交接凭据自动接续，不在这里手动跳转
    ACTION_SOURCE = {
        "提交申请": ("申请中",),
        "批准借出": ("已批准",),
        "催还通知": ("已借出", "馆外交还"),
        "归还结清": ("库房收件", "异常处置中"),
    }
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit_many(self.MODULE, ARTIFACT_MODULE) as snapshot:
            missing = [
                field for field in self.REQUIRED_FIELDS
                if not str(values.get(field) or "").strip()
            ]
            if missing:
                return None, missing
            artifact = next(
                (row for row in snapshot[ARTIFACT_MODULE]
                 if str(row.get("藏品编号")) == str(values.get("藏品编号")).strip()),
                None,
            )
            if artifact is None:
                raise LoanFlowError(
                    f"藏品{values.get('藏品编号')}未在文物登记建档，不能发起外借"
                )
            if artifact.get("再借资格") != "可再借":
                raise LoanFlowError(
                    f"藏品{values.get('藏品编号')}当前不可再借：{artifact.get('责任凭据') or '归还流程未结清'}"
                )
            open_loan = next(
                (row for row in snapshot[self.MODULE]
                 if str(row.get("藏品编号")) == str(values.get("藏品编号")).strip()
                 and row.get("status") in RETURN_OPEN_STATUSES),
                None,
            )
            if open_loan is not None:
                raise LoanFlowError(
                    f"藏品{values.get('藏品编号')}存在未结清的借展档案#{open_loan['id']}，"
                    "同件藏品不得多方重复签收外借"
                )
            rows = snapshot[self.MODULE]
            entry = {"id": max((int(row.get("id", 0)) for row in rows), default=0) + 1}
            entry.update({field: values.get(field) for field in self.LIST_FIELDS})
            entry.update({
                "status": self.STATUS_ORDER[0], "pending": True, "abnormal": False,
                "归还号": "", "凭据时序": "", "到达冲突": "无",
                "归还状态": entry.get("归还状态") or "未归还",
            })
            rows.append(entry)
            return entry, []

    def run_action(self, entry_id: int, action: str, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        with store.edit_many(self.MODULE, ARTIFACT_MODULE, HANDOVER_MODULE) as snapshot:
            return self._run_action(entry_id, action, snapshot)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        snapshot: dict[str, list[dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, str]:
        entry = next(
            (row for row in snapshot[self.MODULE] if row["id"] == entry_id), None
        )
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        target = self.ACTION_RULES.get(action)
        if target is None:
            return None, f"动作「{action}」不属于{self.MODULE}可执行范围"
        allowed = self.ACTION_SOURCE.get(action, ())
        if entry.get("status") not in allowed:
            return None, (
                f"「{action}」要求当前状态为{'、'.join(allowed)}，"
                f"当前为「{entry.get('status')}」"
            )

        if action == "批准借出":
            return self._approve(entry, snapshot)
        if action == "归还结清":
            return self._settle(entry, snapshot)

        entry["status"] = target
        entry["pending"] = target != self.STATUS_ORDER[-1]
        entry["abnormal"] = action in self.NEGATIVE_ACTIONS
        if action == "催还通知":
            entry["归还状态"] = "逾期"
            entry["abnormal"] = True
        return entry, f"{self.ENTITY}已{action}"

    def _approve(
        self,
        entry: dict[str, Any],
        snapshot: dict[str, list[dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, str]:
        artifact = next(
            (row for row in snapshot[ARTIFACT_MODULE]
             if str(row.get("藏品编号")) == str(entry.get("藏品编号"))),
            None,
        )
        if artifact is None:
            return None, f"藏品{entry.get('藏品编号')}缺少藏品档案"
        if artifact.get("再借资格") != "可再借":
            return None, (
                f"藏品{entry.get('藏品编号')}当前再借资格为「{artifact.get('再借资格')}」，"
                f"依据：{artifact.get('责任凭据')}"
            )
        entry["status"] = "已借出"
        entry["pending"] = True
        entry["归还状态"] = "外借在途"
        artifact["status"] = "借出"
        artifact["再借资格"] = "不可再借"
        artifact["当前责任人"] = f"{entry.get('借用单位')}（借展方，凭借展档案#{entry['id']}）"
        artifact["责任凭据"] = (
            f"借展档案#{entry['id']}批准借出，保管责任移交借展方，归还前不可再借"
        )
        return entry, f"{self.ENTITY}已批准借出，藏品档案已接续借展方责任"

    def _settle(
        self,
        entry: dict[str, Any],
        snapshot: dict[str, list[dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, str]:
        """归还结清：双凭据齐套且异常均有经办人，方可办结且只办一次。"""
        handovers = snapshot[HANDOVER_MODULE]
        loan_id = entry["id"]
        external = ReturnHandoverService._find_receipt(handovers, loan_id, "馆外交还")
        warehouse = ReturnHandoverService._find_receipt(handovers, loan_id, "库房收件")
        if external is None or warehouse is None:
            missing = "馆外交还签章" if external is None else "库房收件回执"
            return None, (
                f"借展档案#{loan_id}缺少{missing}，库房收到箱子不等于外借办完，"
                "双凭据齐套后才能归还结清"
            )
        if warehouse.get("abnormal") and not str(warehouse.get("异常经办人") or "").strip():
            return None, (
                f"库房回执{warehouse.get('归还号')}开箱异常尚未交给具体经办人，"
                "该藏品不可结清、不可再次外借"
            )

        artifact = next(
            (row for row in snapshot[ARTIFACT_MODULE]
             if str(row.get("藏品编号")) == str(entry.get("藏品编号"))),
            None,
        )
        if artifact is None:
            return None, f"藏品{entry.get('藏品编号')}缺少藏品档案"

        entry["status"] = "归还结清"
        entry["pending"] = False
        entry["归还状态"] = "已结清"
        if not entry.get("归还号"):
            entry["归还号"] = external["归还号"]
        # 结清后两份凭据均归档为待办清零
        for receipt in (external, warehouse):
            receipt["pending"] = False

        if warehouse.get("abnormal"):
            handler = str(warehouse.get("异常经办人") or "").strip()
            artifact["status"] = "修复中"
            artifact["当前责任人"] = f"{handler}（送检经办人，凭{warehouse.get('归还号')}）"
            # 异常处置未完结：结清的是外借，再借资格仍冻结，待修复验收后恢复
            artifact["再借资格"] = "不可再借"
            artifact["责任凭据"] = (
                f"借展档案#{loan_id}已归还结清；开箱异常「{warehouse.get('开箱异常')}」"
                f"由{handler}接续送检，馆外交还{external.get('归还号')}/"
                f"库房收件{warehouse.get('归还号')}双凭据在案，处置完结前不可再借"
            )
            message = "外借已凭双凭据结清，开箱异常转入送检，藏品再借资格维持冻结"
        else:
            keeper = str(warehouse.get("实际签收人") or "")
            artifact["status"] = "已登记"
            artifact["当前责任人"] = f"{keeper}（库房回收入库，凭{warehouse.get('归还号')}）"
            artifact["再借资格"] = "可再借"
            artifact["责任凭据"] = (
                f"借展档案#{loan_id}已归还结清；馆外交还{external.get('归还号')}/"
                f"库房收件{warehouse.get('归还号')}双凭据齐套，开箱核验完好，"
                "当前保管责任回到库房，可再次外借"
            )
            message = "双凭据齐套且开箱正常，外借已结清，藏品回收入库并恢复再借资格"
        return entry, message


class LoanFlowError(Exception):
    """外借流转校验失败：事务内抛出即整体回滚。"""
