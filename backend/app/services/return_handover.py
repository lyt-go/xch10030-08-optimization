"""归还交接凭据领域服务。

一笔外借的归还拆成两份相互独立、各自留痕的交接凭据：
- 馆外交还：借展方把藏品交给押运人后提交的交还签章，记录实际签收人和实际签收时点；
- 库房收件：库房收到箱子后的收件回执，开箱异常须指定具体经办人，否则藏品不可再借。

两份回执的录入先后不影响判定，状态接续一律以「实际签收时点」为准；
同一外借档案的同一类凭据重复提交（重投）幂等拒绝，不会办出第二份归还结清。
凭据写入时在同一跨模块事务内联动 loan_out 与 artifact_register，
藏品档案的当前责任人、再借资格、责任凭据随每一步接续，可凭据说明。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

HANDOVER_TYPES = ("馆外交还", "库房收件")
HANDOVER_STATUS_INIT = {"馆外交还": "已签章", "库房收件": "已收件"}
# 外借档案进入归还阶段后才允许登记归还凭据；已结清的笔一律拒收
RETURNABLE_STATUSES = ("已借出", "逾期未还", "馆外交还", "库房收件", "异常处置中")
RETURN_LOAN_MODULE = "loan_out"
ARTIFACT_MODULE = "artifact_register"


class ReturnHandoverService:
    MODULE = "return_handover"
    ENTITY = "归还交接凭据"
    OPERATION_TERM = "登记凭据"
    LIST_FIELDS = [
        "归还号", "外借档案", "藏品编号", "凭据类型", "实际签收人",
        "实际签收时点", "录入序号", "签章编号", "开箱异常", "异常经办人", "备注说明",
    ]
    REQUIRED_FIELDS = ["外借档案", "藏品编号", "凭据类型", "实际签收人", "实际签收时点", "签章编号"]
    STATUS_ORDER = ["已签章", "已收件", "异常待移交", "异常移交"]
    ACTION_RULES = {"移交经办人": "异常移交"}

    # ── 查询（复用通用列表接口的形态） ─────────────────────────────────

    def list_entries(
        self,
        *,
        filters: dict[str, str] | None = None,
        keyword: str | None = None,
        status: str | None = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[dict[str, Any]], int]:
        rows = list(store.rows(self.MODULE))
        for field, expected in (filters or {}).items():
            if field in self.LIST_FIELDS:
                rows = [
                    row for row in rows
                    if expected.casefold() in str(row.get(field, "")).casefold()
                ]
        if keyword:
            rows = [
                row for row in rows
                if keyword.casefold() in str(row.get("归还号", "")).casefold()
            ]
        if status:
            rows = [row for row in rows if row.get("status") == status]
        # 默认按录入先后排列，同时保留实际签收时点供时序判定
        rows.sort(key=lambda row: int(row.get("录入序号", 0)))
        total = len(rows)
        start = (page - 1) * size
        return rows[start:start + size], total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return store.find(self.MODULE, entry_id)

    # ── 凭据登记（馆外交还 / 库房收件各自一笔） ───────────────────────

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        with store.edit_many(self.MODULE, RETURN_LOAN_MODULE, ARTIFACT_MODULE) as snapshot:
            return self._create_entry(values, snapshot)

    def _create_entry(
        self,
        values: dict[str, Any],
        snapshot: dict[str, list[dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, list[str]]:
        missing = [
            field for field in self.REQUIRED_FIELDS
            if not str(values.get(field) or "").strip()
        ]
        if missing:
            return None, missing

        handover_type = str(values["凭据类型"]).strip()
        if handover_type not in HANDOVER_TYPES:
            return None, ["凭据类型"]
        loan_id = self._parse_loan_id(values.get("外借档案"))
        if loan_id is None:
            return None, ["外借档案"]

        handovers = snapshot[self.MODULE]
        loans = snapshot[RETURN_LOAN_MODULE]
        artifacts = snapshot[ARTIFACT_MODULE]

        loan = next((row for row in loans if row["id"] == loan_id), None)
        if loan is None:
            return None, ["外借档案"]
        if loan.get("status") == "归还结清":
            raise ReturnFlowError(
                f"借展档案#{loan_id}已凭归还号{loan.get('归还号') or ''}结清，"
                "重投不再办出新凭据或第二份归还结清"
            )
        if loan.get("status") not in RETURNABLE_STATUSES:
            raise ReturnFlowError(
                f"借展档案#{loan_id}当前状态为「{loan.get('status')}」，"
                "须批准借出后方可登记归还交接凭据"
            )

        # 同一笔外借的同一类凭据只允许一份：重投直接拒绝，防止多方重复签收
        if any(
            int(row.get("外借档案", 0)) == loan_id and row.get("凭据类型") == handover_type
            for row in handovers
        ):
            label = "馆外交还签章" if handover_type == "馆外交还" else "库房收件回执"
            raise ReturnFlowError(
                f"借展档案#{loan_id}的{label}已存在，同一笔收件重投不能重复签收"
            )

        artifact = next(
            (row for row in artifacts if str(row.get("藏品编号")) == str(loan.get("藏品编号"))),
            None,
        )
        if artifact is None:
            raise ReturnFlowError(
                f"藏品{loan.get('藏品编号')}缺少藏品档案，无法接续当前保管责任"
            )

        external = self._find_receipt(handovers, loan_id, "馆外交还")
        warehouse = self._find_receipt(handovers, loan_id, "库房收件")
        signed_at = str(values["实际签收时点"]).strip()
        self._check_time_order(handover_type, signed_at, external, warehouse)

        seq = max((int(row.get("录入序号", 0)) for row in handovers), default=0) + 1
        entry: dict[str, Any] = {
            "id": max((int(row.get("id", 0)) for row in handovers), default=0) + 1,
            "归还号": self._next_return_no(handovers),
            "外借档案": loan_id,
            "录入序号": seq,
        }
        for field in self.LIST_FIELDS:
            if field not in entry:
                entry[field] = str(values.get(field) or "").strip()
        entry["外借档案"] = loan_id
        entry["录入序号"] = seq

        if handover_type == "馆外交还":
            entry["status"] = "已签章"
            entry["pending"] = True  # 交还签章后还要等库房收件，外借尚未办完
            entry["abnormal"] = False
            handovers.append(entry)
            self._apply_external(loan, artifact, entry, warehouse)
        else:
            abnormal_desc = str(values.get("开箱异常") or "").strip()
            handler = str(values.get("异常经办人") or "").strip()
            if abnormal_desc and not handler:
                # 开箱异常未交给具体经办人：凭据与借展档案挂起，藏品不可再借
                entry["status"] = "异常待移交"
                entry["pending"] = True
                entry["abnormal"] = True
            else:
                entry["status"] = "已收件"
                entry["pending"] = False
                entry["abnormal"] = False
            handovers.append(entry)
            self._apply_warehouse(loan, artifact, entry, external, abnormal_desc, handler)

        self._refresh_timeline(loan, handovers, loan_id)
        return entry, []

    def _apply_external(
        self,
        loan: dict[str, Any],
        artifact: dict[str, Any],
        entry: dict[str, Any],
        warehouse: dict[str, Any] | None,
    ) -> None:
        """馆外交还签章：责任先转到押运环节，藏品仍属外借在途，不可再借。

        若库房收件回执已先到（乱序补录签章），按实际签收时点库房才是最新事件，
        责任人保持在库房，只补登馆外交还凭据与签章，不把责任回退给押运人。
        """
        if loan.get("status") in ("已借出", "逾期未还"):
            loan["status"] = "馆外交还"
        loan["pending"] = True
        loan["归还状态"] = "馆外已交还"
        loan["归还号"] = entry["归还号"]
        seal = (
            f"馆外交还签章{entry['归还号']}（签章编号{entry['签章编号']}），"
            f"{entry['实际签收人']}于{entry['实际签收时点']}签收"
        )
        if warehouse is not None:
            # 库房回执先到：责任接续以实际签收时点为准，维持库房/经办人责任
            artifact["责任凭据"] = (
                f"{seal}；库房收件回执{warehouse.get('归还号')}已先到，"
                f"现场时序以实际签收时点判定，当前责任维持{artifact.get('当前责任人')}"
            )
        else:
            artifact["当前责任人"] = f"{entry['实际签收人']}（押运在途，凭{entry['归还号']}）"
            artifact["再借资格"] = "不可再借"
            artifact["责任凭据"] = f"{seal}，待库房收件"

    def _apply_warehouse(
        self,
        loan: dict[str, Any],
        artifact: dict[str, Any],
        entry: dict[str, Any],
        external: dict[str, Any] | None,
        abnormal_desc: str,
        handler: str,
    ) -> None:
        """库房收件回执：箱子已收；有异常且无经办人则挂起，不允许再借。"""
        evidence = (
            f"库房收件回执{entry['归还号']}（签章编号{entry['签章编号']}），"
            f"{entry['实际签收人']}于{entry['实际签收时点']}签收箱体"
        )
        if abnormal_desc:
            loan["status"] = "异常处置中"
            loan["abnormal"] = True
            loan["pending"] = True
            loan["归还状态"] = "开箱异常待移交" if not handler else "开箱异常处置中"
            if not handler:
                artifact["当前责任人"] = (
                    f"{entry['实际签收人']}（库房已收箱，异常待移交，凭{entry['归还号']}）"
                )
                artifact["再借资格"] = "不可再借"
                artifact["责任凭据"] = (
                    f"{evidence}；开箱报告异常「{abnormal_desc}」，尚未指定经办人，"
                    "藏品不得再次外借"
                )
            else:
                artifact["当前责任人"] = f"{handler}（异常送检经办人，凭{entry['归还号']}）"
                artifact["再借资格"] = "不可再借"
                artifact["责任凭据"] = (
                    f"{evidence}；开箱异常「{abnormal_desc}」已移交{handler}，"
                    "处置结清前不可再借"
                )
        else:
            loan["status"] = "库房收件"
            loan["abnormal"] = False
            loan["pending"] = True  # 箱子收到不等于外借办完，仍需归还结清
            loan["归还状态"] = "库房已收件"
            store_house = entry["实际签收人"]
            artifact["当前责任人"] = f"{store_house}（库房在库待结清，凭{entry['归还号']}）"
            artifact["再借资格"] = "不可再借"
            suffix = "；馆外交还签章未到，待齐套" if external is None else "；双凭据齐套待结清"
            artifact["责任凭据"] = f"{evidence}，开箱核验正常{suffix}"

    # ── 异常移交：开箱异常交给具体经办人 ─────────────────────────────

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        with store.edit_many(self.MODULE, RETURN_LOAN_MODULE, ARTIFACT_MODULE) as snapshot:
            return self._run_action(entry_id, action, remark, snapshot)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None,
        snapshot: dict[str, list[dict[str, Any]]],
    ) -> tuple[dict[str, Any] | None, str]:
        if action != "移交经办人":
            return None, f"动作「{action}」不属于{self.ENTITY}可执行范围"
        handovers = snapshot[self.MODULE]
        entry = next((row for row in handovers if row["id"] == entry_id), None)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("凭据类型") != "库房收件":
            return None, "仅库房收件回执可办理开箱异常移交"
        if not entry.get("abnormal"):
            return None, "该回执开箱核验正常，无需移交经办人"
        if entry.get("status") == "异常移交":
            return None, f"回执{entry['归还号']}已移交经办人，不能重复移交"
        handler = (remark or "").strip() or str(entry.get("异常经办人") or "").strip()
        if not handler:
            return None, "开箱异常必须指定具体经办人，未移交前藏品不可再借、外借不可结清"

        entry["异常经办人"] = handler
        entry["status"] = "异常移交"
        entry["pending"] = False
        loan_id = int(entry["外借档案"])
        loan = next(row for row in snapshot[RETURN_LOAN_MODULE] if row["id"] == loan_id)
        artifact = next(
            row for row in snapshot[ARTIFACT_MODULE]
            if str(row.get("藏品编号")) == str(loan.get("藏品编号"))
        )
        loan["归还状态"] = "开箱异常处置中"
        artifact["当前责任人"] = f"{handler}（异常送检经办人，凭{entry['归还号']}）"
        artifact["再借资格"] = "不可再借"
        artifact["责任凭据"] = (
            f"库房收件回执{entry['归还号']}开箱异常已移交{handler}，"
            "凭归还交接凭据接续当前保管与送检，处置完成并结清后才可再借"
        )
        self._refresh_timeline(loan, handovers, loan_id)
        return entry, f"开箱异常已移交经办人{handler}"

    # ── 共享辅助 ─────────────────────────────────────────────────────

    @staticmethod
    def _find_receipt(
        handovers: list[dict[str, Any]], loan_id: int, handover_type: str
    ) -> dict[str, Any] | None:
        return next(
            (
                row for row in handovers
                if int(row.get("外借档案", 0)) == loan_id and row.get("凭据类型") == handover_type
            ),
            None,
        )

    @staticmethod
    def _parse_loan_id(value: Any) -> int | None:
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _next_return_no(handovers: list[dict[str, Any]]) -> str:
        year = datetime.now().year
        prefix = f"HH-{year}-"
        seq = max(
            (
                int(str(row.get("归还号", "")).removeprefix(prefix))
                for row in handovers
                if str(row.get("归还号", "")).startswith(prefix)
                and str(row.get("归还号", "")).removeprefix(prefix).isdigit()
            ),
            default=0,
        ) + 1
        return f"{prefix}{seq:03d}"

    @staticmethod
    def _check_time_order(
        handover_type: str,
        signed_at: str,
        external: dict[str, Any] | None,
        warehouse: dict[str, Any] | None,
    ) -> None:
        """现场时序冲突校验：实际签收时点不允许出现库房先于馆外签收的矛盾。"""
        if handover_type == "库房收件" and external is not None:
            if signed_at < str(external.get("实际签收时点", "")):
                raise ReturnFlowError(
                    "库房收件时点早于馆外交还签收时点，与现场交接顺序冲突，请核对实际签收时点"
                )
        if handover_type == "馆外交还" and warehouse is not None:
            if signed_at > str(warehouse.get("实际签收时点", "")):
                raise ReturnFlowError(
                    "馆外交还签收时点晚于库房收件时点，与现场交接顺序冲突，请核对实际签收时点"
                )

    @staticmethod
    def _refresh_timeline(
        loan: dict[str, Any],
        handovers: list[dict[str, Any]],
        loan_id: int,
    ) -> None:
        """按实际签收时点（而非录入先后）维护凭据时序与到达冲突标记。"""
        receipts = sorted(
            (row for row in handovers if int(row.get("外借档案", 0)) == loan_id),
            key=lambda row: str(row.get("实际签收时点", "")),
        )
        timeline = " → ".join(
            f"{row.get('凭据类型')}{row.get('实际签收时点')}" for row in receipts
        )
        loan["凭据时序"] = timeline
        entry_order = [row.get("凭据类型") for row in sorted(
            (row for row in handovers if int(row.get("外借档案", 0)) == loan_id),
            key=lambda row: int(row.get("录入序号", 0)),
        )]
        event_order = [row.get("凭据类型") for row in receipts]
        if len(receipts) == 2 and entry_order != event_order:
            loan["到达冲突"] = (
                f"录入顺序{'→'.join(entry_order)}与现场签收顺序{'→'.join(event_order)}不一致，"
                "已按实际签收时点接续责任"
            )
        else:
            loan["到达冲突"] = "无"

    def domain_snapshot(self) -> dict[str, Any]:
        rows = store.rows(self.MODULE)
        by_status = {
            status: sum(1 for row in rows if row.get("status") == status)
            for status in self.STATUS_ORDER
        }
        return {
            "module": self.MODULE,
            "entity": self.ENTITY,
            "artifact": "归还交接凭据记录",
            "count": len(rows),
            "by_status": by_status,
            "abnormal": sum(1 for row in rows if row.get("abnormal")),
        }


class ReturnFlowError(Exception):
    """归还流转校验失败：事务内抛出即整体回滚，不写入任何模块。"""
