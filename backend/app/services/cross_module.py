"""跨模块数据链路服务：提供文物修复保护档案系统各业务模块之间的关联查询与分析能力。

覆盖5条主链路：
- 主修复链路: artifact_register → damage_assess → material_analysis → restore_plan → restore_process → restore_accept
- 预防性保护链路: env_monitor → pest_control → artifact_register
- 展览管理链路: exhibit_plan → loan_out → transport_record → insurance_policy
- 数字化研究链路: digitize_project → artifact_register → research_pub
- 综合管理链路: skill_training + equipment_calib + standard_reg + annual_report
"""
from __future__ import annotations

from typing import Any

from app.store import store


def _rows(module: str) -> list[dict[str, Any]]:
    return list(store.rows(module))


def _count(module: str, status: str | None = None) -> int:
    rows = _rows(module)
    if status is not None:
        return sum(1 for r in rows if r.get("status") == status)
    return len(rows)


def _count_abnormal(module: str) -> int:
    rows = _rows(module)
    return sum(1 for r in rows if r.get("abnormal"))


# ── 主修复链路 ─────────────────────────────────────────────────────


def artifact_restore_chain(artifact_id: str | None = None) -> dict[str, Any]:
    """查询某件文物的完整修复链路：登记 → 病害评估 → 材料分析 → 修复方案 → 修复实施 → 修复验收。"""
    artifacts = _rows("artifact_register")
    if artifact_id:
        artifacts = [a for a in artifacts if str(a.get("id")) == artifact_id
                     or str(a.get("藏品编号")) == artifact_id]

    result: dict[str, Any] = {"artifact_count": len(artifacts), "chains": []}

    for artifact in artifacts[:20]:  # 最多返回20个文物的链
        art_name = artifact.get("藏品名称", "")
        art_id = artifact.get("藏品编号", str(artifact.get("id", "")))
        chain: dict[str, Any] = {
            "artifact": {"id": artifact["id"], "藏品编号": art_id, "藏品名称": art_name,
                         "status": artifact.get("status")},
            "damage_assess": [],
            "material_analysis": [],
            "restore_plan": [],
            "restore_process": [],
            "restore_accept": [],
        }

        # 病害评估（通过 关联藏品 或 藏品编号 匹配）
        for row in _rows("damage_assess"):
            ref = row.get("关联藏品", "")
            if art_name in ref or art_id in ref:
                chain["damage_assess"].append({
                    "id": row["id"], "病害类型": row.get("病害类型"),
                    "病害程度": row.get("病害程度"), "status": row.get("status"),
                })

        # 材料分析（通过 分析样品 字段匹配文物名称或编号）
        for row in _rows("material_analysis"):
            sample = row.get("分析样品", "")
            if art_name in sample or art_id in sample:
                chain["material_analysis"].append({
                    "id": row["id"], "分析方法": row.get("分析方法"),
                    "成分结果": row.get("成分结果"), "status": row.get("status"),
                })

        # 修复方案
        for row in _rows("restore_plan"):
            ref = row.get("关联藏品", "")
            if art_name in ref or art_id in ref:
                chain["restore_plan"].append({
                    "id": row["id"], "修复目标": row.get("修复目标"),
                    "修复工艺": row.get("修复工艺"), "status": row.get("status"),
                })

        # 修复实施
        for row in _rows("restore_process"):
            ref = row.get("关联方案", "")
            for plan in chain["restore_plan"]:
                if str(row.get("id")) in ref or str(plan.get("id")) in ref:
                    chain["restore_process"].append({
                        "id": row["id"], "操作步骤": row.get("操作步骤"),
                        "操作效果": row.get("操作效果"), "status": row.get("status"),
                    })
                    break
            if not any(str(p.get("id")) in ref for p in chain["restore_plan"]) and (art_name in ref or art_id in ref):
                chain["restore_process"].append({
                    "id": row["id"], "操作步骤": row.get("操作步骤"),
                    "操作效果": row.get("操作效果"), "status": row.get("status"),
                })

        # 修复验收
        for row in _rows("restore_accept"):
            ref = row.get("关联方案", "")
            for plan in chain["restore_plan"]:
                if str(row.get("id")) in ref or str(plan.get("id")) in ref:
                    chain["restore_accept"].append({
                        "id": row["id"], "验收项目": row.get("验收项目"),
                        "验收结果": row.get("验收结果"), "status": row.get("status"),
                    })
                    break

        chain["summary"] = {
            "has_damage": len(chain["damage_assess"]) > 0,
            "has_analysis": len(chain["material_analysis"]) > 0,
            "has_plan": len(chain["restore_plan"]) > 0,
            "has_process": len(chain["restore_process"]) > 0,
            "has_accept": len(chain["restore_accept"]) > 0,
            "stage_count": sum(1 for k in ["damage_assess", "material_analysis", "restore_plan",
                                           "restore_process", "restore_accept"] if len(chain[k]) > 0),
        }
        result["chains"].append(chain)

    result["total_chains"] = len(result["chains"])
    return result


def restore_pipeline_status() -> dict[str, Any]:
    """修复管线全景：从登记到验收的整体统计。"""
    return {
        "artifact_register": _count("artifact_register"),
        "artifact_repairing": _count("artifact_register", "修复中"),
        "artifact_loaned": _count("artifact_register", "借出"),
        "damage_assess": _count("damage_assess"),
        "damage_pending": _count("damage_assess", "待评估"),
        "damage_done": _count("damage_assess", "已评估"),
        "material_analysis": _count("material_analysis"),
        "analysis_done": _count("material_analysis", "已完成"),
        "restore_plan": _count("restore_plan"),
        "plan_running": _count("restore_plan", "执行中"),
        "plan_done": _count("restore_plan", "已完结"),
        "restore_process": _count("restore_process"),
        "process_done": _count("restore_process", "已完成"),
        "restore_accept": _count("restore_accept"),
        "accept_pass": _count("restore_accept", "通过"),
        "accept_fix": _count("restore_accept", "需整改"),
    }


# ── 预防性保护链路 ───────────────────────────────────────────────


def preventive_protection_chain(area: str | None = None) -> dict[str, Any]:
    """预防性保护链路：环境监控 → 虫霉防治 → 对受影响文物的预警。"""
    result: dict[str, Any] = {
        "env_monitor": [],
        "pest_control": [],
        "affected_artifacts": [],
        "alerts": [],
    }

    env_rows = _rows("env_monitor")
    if area:
        env_rows = [r for r in env_rows if area in str(r.get("监测区域", ""))]
    for r in env_rows:
        result["env_monitor"].append({
            "id": r["id"], "监测区域": r.get("监测区域"),
            "温度": r.get("温度"), "湿度": r.get("湿度"),
            "光照": r.get("光照"), "status": r.get("status"),
            "abnormal": r.get("abnormal"),
        })

    pest_rows = _rows("pest_control")
    if area:
        pest_rows = [r for r in pest_rows if area in str(r.get("监测区域", ""))]
    for r in pest_rows:
        result["pest_control"].append({
            "id": r["id"], "监测区域": r.get("监测区域"),
            "虫害种类": r.get("虫害种类"), "status": r.get("status"),
            "abnormal": r.get("abnormal"),
        })

    # 分析预警：环境超标或虫霉异常的记录
    env_danger = [r for r in env_rows if r.get("status") == "超出标准"]
    pest_danger = [r for r in pest_rows if r.get("status") == "发现异常"]
    if env_danger:
        result["alerts"].append({
            "type": "环境超标",
            "count": len(env_danger),
            "regions": sorted(set(r.get("监测区域", "") for r in env_danger)),
            "advice": "建议立即调控温湿度，检查对应库房文物状态",
        })
    if pest_danger:
        result["alerts"].append({
            "type": "虫霉异常",
            "count": len(pest_danger),
            "regions": sorted(set(r.get("监测区域", "") for r in pest_danger)),
            "advice": "建议立即隔离处理，对邻近文物进行检查",
        })

    result["summary"] = {
        "env_total": len(env_rows),
        "env_abnormal": sum(1 for r in env_rows if r.get("abnormal")),
        "pest_total": len(pest_rows),
        "pest_abnormal": sum(1 for r in pest_rows if r.get("abnormal")),
        "alert_count": len(result["alerts"]),
    }
    return result


# ── 展览管理链路 ───────────────────────────────────────────────────


def exhibition_chain(exhibit_name: str | None = None) -> dict[str, Any]:
    """展览管理链路：展览筹划 → 外借 → 运输 → 保险。"""
    result: dict[str, Any] = {
        "exhibits": [],
        "chains": [],
    }

    plans = _rows("exhibit_plan")
    if exhibit_name:
        plans = [p for p in plans if exhibit_name in str(p.get("展览名称", ""))]

    for plan in plans[:20]:
        plan_name = plan.get("展览名称", "")
        chain_data: dict[str, Any] = {
            "exhibit": {"id": plan["id"], "展览名称": plan_name,
                        "展览主题": plan.get("展览主题"), "status": plan.get("status")},
            "loans": [],
            "transports": [],
            "insurances": [],
        }
        plan_id = plan["id"]

        # 外借（通过借展项目 或 名称匹配）
        for row in _rows("loan_out"):
            ref = row.get("借展项目", "")
            if plan_name in ref or str(plan_id) in ref:
                chain_data["loans"].append({
                    "id": row["id"], "藏品编号": row.get("藏品编号"),
                    "借用单位": row.get("借用单位"), "status": row.get("status"),
                })

        # 运输（通过运输任务 或 文物清单匹配）
        for row in _rows("transport_record"):
            task = row.get("运输任务", "")
            items_list = row.get("文物清单", "")
            if plan_name in task or plan_name in items_list:
                chain_data["transports"].append({
                    "id": row["id"], "运输方式": row.get("运输方式"),
                    "承运单位": row.get("承运单位"), "status": row.get("status"),
                })

        # 保险（通过关联文物 匹配外借藏品编号）
        for row in _rows("insurance_policy"):
            ref = row.get("关联文物", "")
            for loan in chain_data["loans"]:
                if loan["藏品编号"] in ref:
                    chain_data["insurances"].append({
                        "id": row["id"], "保险公司": row.get("保险公司"),
                        "保险金额": row.get("保险金额"), "status": row.get("status"),
                    })
                    break
            if not any(loan["藏品编号"] in ref for loan in chain_data["loans"]) and plan_name in ref:
                chain_data["insurances"].append({
                    "id": row["id"], "保险公司": row.get("保险公司"),
                    "保险金额": row.get("保险金额"), "status": row.get("status"),
                })

        chain_data["summary"] = {
            "loan_count": len(chain_data["loans"]),
            "transport_count": len(chain_data["transports"]),
            "insurance_count": len(chain_data["insurances"]),
            "total_linked": len(chain_data["loans"]) + len(chain_data["transports"]) + len(chain_data["insurances"]),
        }
        result["chains"].append(chain_data)

    result["total_exhibits"] = len(plans)
    result["total_chains"] = len(result["chains"])
    return result


# ── 数字化研究链路 ───────────────────────────────────────────────


def digitization_research_chain(artifact_id: str | None = None) -> dict[str, Any]:
    """数字化研究链路：数字化项目 → 文物 → 学术成果。"""
    result: dict[str, Any] = {
        "digitize_count": 0,
        "research_count": 0,
        "chains": [],
    }

    digi_rows = _rows("digitize_project")
    if artifact_id:
        digi_rows = [d for d in digi_rows if artifact_id in str(d.get("关联藏品", ""))]

    result["digitize_count"] = len(digi_rows)

    art_by_name: dict[str, dict[str, Any]] = {}
    for a in _rows("artifact_register"):
        key = a.get("藏品名称", "") or a.get("藏品编号", "")
        if key:
            art_by_name.setdefault(key, a)

    research_by_art: dict[str, list[dict[str, Any]]] = {}
    for r in _rows("research_pub"):
        ref = r.get("关联文物", "")
        for key in art_by_name:
            if key in ref:
                research_by_art.setdefault(key, []).append({
                    "id": r["id"], "成果标题": r.get("成果标题"),
                    "研究领域": r.get("研究领域"), "发表刊物": r.get("发表刊物"),
                    "status": r.get("status"),
                })
                break

    for digi in digi_rows[:20]:
        ref = digi.get("关联藏品", "")
        artifact = None
        for key, art in art_by_name.items():
            if key in ref:
                artifact = art
                break

        chain_data: dict[str, Any] = {
            "digitize": {"id": digi["id"], "采集方式": digi.get("采集方式"),
                         "数据格式": digi.get("数据格式"), "status": digi.get("status")},
            "artifact": {"id": artifact["id"] if artifact else "?", "藏品名称": artifact.get("藏品名称", ref) if artifact else ref,
                         "藏品编号": artifact.get("藏品编号", "?") if artifact else "?"} if artifact else None,
            "research": [],
        }

        # 查找关联学术成果
        if artifact:
            art_name = artifact.get("藏品名称", "")
            art_code = artifact.get("藏品编号", "")
            for r in _rows("research_pub"):
                r_ref = r.get("关联文物", "")
                if art_name in r_ref or art_code in r_ref:
                    chain_data["research"].append({
                        "id": r["id"], "成果标题": r.get("成果标题"),
                        "研究领域": r.get("研究领域"), "status": r.get("status"),
                    })

        chain_data["has_research"] = len(chain_data["research"]) > 0
        result["chains"].append(chain_data)

    result["research_count"] = len(_rows("research_pub"))
    result["total_chains"] = len(result["chains"])
    return result


# ── 综合管理链路 ──────────────────────────────────────────────────


def management_aggregate(year: str | None = None) -> dict[str, Any]:
    """综合管理看板：培训、设备校准、标准、年报的聚合统计。"""
    training = _rows("skill_training")
    equipments = _rows("equipment_calib")
    standards = _rows("standard_reg")
    reports = _rows("annual_report")
    if year:
        reports = [r for r in reports if year in str(r.get("报告年份", ""))]

    result: dict[str, Any] = {
        "skill_training": {
            "total": len(training),
            "in_progress": sum(1 for r in training if r.get("status") == "培训中"),
            "completed": sum(1 for r in training if r.get("status") == "已完成"),
            "passed": sum(1 for r in training if r.get("status") == "考核通过"),
            "need_retrain": sum(1 for r in training if r.get("status") == "需补训"),
            "abnormal": _count_abnormal("skill_training"),
            "recent": [{"id": t["id"], "培训主题": t.get("培训主题"), "培训日期": t.get("培训日期"),
                        "考核结果": t.get("考核结果")} for t in training[-3:]],
        },
        "equipment_calib": {
            "total": len(equipments),
            "qualified": sum(1 for r in equipments if r.get("status") == "合格"),
            "unqualified": sum(1 for r in equipments if r.get("status") == "不合格"),
            "pending": sum(1 for r in equipments if r.get("status") == "待校准"),
            "abnormal": _count_abnormal("equipment_calib"),
            "recent": [{"id": e["id"], "设备名称": e.get("设备名称"), "校准结果": e.get("校准结果"),
                        "校准日期": e.get("校准日期")} for e in equipments[-3:]],
        },
        "standard_reg": {
            "total": len(standards),
            "current": sum(1 for r in standards if r.get("status") == "现行"),
            "upcoming": sum(1 for r in standards if r.get("status") == "即将实施"),
            "repealed": sum(1 for r in standards if r.get("status") == "已废止"),
            "abnormal": _count_abnormal("standard_reg"),
        },
        "annual_report": {
            "total": len(reports),
            "published": sum(1 for r in reports if r.get("status") == "已发布"),
            "draft": sum(1 for r in reports if r.get("status") == "编制中"),
            "archived": sum(1 for r in reports if r.get("status") == "已存档"),
            "abnormal": _count_abnormal("annual_report"),
            "recent": [{"id": rpt["id"], "报告年份": rpt.get("报告年份"), "保护项目": rpt.get("保护项目"),
                        "取得成果": rpt.get("取得成果")} for rpt in reports[-3:]],
        },
    }

    result["summary"] = {
        "total_training": result["skill_training"]["total"],
        "total_equipment": result["equipment_calib"]["total"],
        "total_standards": result["standard_reg"]["total"],
        "total_reports": result["annual_report"]["total"],
        "total_abnormal": (result["skill_training"]["abnormal"] + result["equipment_calib"]["abnormal"]
                           + result["standard_reg"]["abnormal"] + result["annual_report"]["abnormal"]),
    }
    return result


# ── 全系统健康检查 ────────────────────────────────────────────────


def system_health_panel() -> dict[str, Any]:
    """全系统健康面板：所有模块的状态聚合。"""
    module_names = store.module_names()
    panel: dict[str, Any] = {"modules": {}, "summary": {}}
    for name in module_names:
        rows = _rows(name)
        by_status = {}
        for r in rows:
            s = r.get("status", "未知")
            by_status[s] = by_status.get(s, 0) + 1
        panel["modules"][name] = {
            "total": len(rows),
            "pending": sum(1 for r in rows if r.get("pending")),
            "abnormal": sum(1 for r in rows if r.get("abnormal")),
            "by_status": by_status,
        }
    panel["summary"] = {
        "total_modules": len(module_names),
        "total_records": sum(v["total"] for v in panel["modules"].values()),
        "total_pending": sum(v["pending"] for v in panel["modules"].values()),
        "total_abnormal": sum(v["abnormal"] for v in panel["modules"].values()),
    }
    return panel


# ── 归还交接链路（馆外交还签章 / 库房收件回执 → 藏品责任接续）──────


def return_handover_trace(keyword: str | None = None) -> dict[str, Any]:
    """按归还号、借展档案 id 或藏品编号查询一笔外借的完整归还凭据链。

    两份回执同时给出「录入序号」和「实际签收时点」，
    到达顺序与现场顺序冲突时以实际签收时点重建时序，保证乱序录入查询结果一致。
    """
    handovers = _rows("return_handover")
    loans = _rows("loan_out")
    artifacts = _rows("artifact_register")

    receipts = handovers
    if keyword:
        key = keyword.strip()
        receipts = [
            row for row in handovers
            if key in str(row.get("归还号", ""))
            or key == str(row.get("外借档案", ""))
            or key in str(row.get("藏品编号", ""))
            or key in str(row.get("签章编号", ""))
        ]

    loan_ids = sorted({int(row.get("外借档案", 0)) for row in receipts})
    traces: list[dict[str, Any]] = []
    for loan_id in loan_ids:
        loan = next((row for row in loans if row.get("id") == loan_id), None)
        if loan is None:
            continue
        artifact = next(
            (row for row in artifacts
             if str(row.get("藏品编号")) == str(loan.get("藏品编号"))),
            None,
        )
        loan_receipts = [
            row for row in handovers if int(row.get("外借档案", 0)) == loan_id
        ]
        # 录入顺序（申报到达先后）与现场签收顺序分别保留
        entry_order = sorted(loan_receipts, key=lambda row: int(row.get("录入序号", 0)))
        event_order = sorted(
            loan_receipts, key=lambda row: str(row.get("实际签收时点", ""))
        )
        external = next((row for row in loan_receipts if row.get("凭据类型") == "馆外交还"), None)
        warehouse = next((row for row in loan_receipts if row.get("凭据类型") == "库房收件"), None)
        traces.append({
            "loan": {
                "id": loan_id,
                "藏品编号": loan.get("藏品编号"),
                "借用单位": loan.get("借用单位"),
                "借展项目": loan.get("借展项目"),
                "status": loan.get("status"),
                "归还状态": loan.get("归还状态"),
                "归还号": loan.get("归还号"),
                "凭据时序": loan.get("凭据时序"),
                "到达冲突": loan.get("到达冲突"),
            },
            "artifact": None if artifact is None else {
                "藏品编号": artifact.get("藏品编号"),
                "藏品名称": artifact.get("藏品名称"),
                "status": artifact.get("status"),
                "当前责任人": artifact.get("当前责任人"),
                "再借资格": artifact.get("再借资格"),
                "责任凭据": artifact.get("责任凭据"),
            },
            "receipts": [
                {
                    "id": row.get("id"),
                    "归还号": row.get("归还号"),
                    "凭据类型": row.get("凭据类型"),
                    "实际签收人": row.get("实际签收人"),
                    "实际签收时点": row.get("实际签收时点"),
                    "录入序号": row.get("录入序号"),
                    "签章编号": row.get("签章编号"),
                    "开箱异常": row.get("开箱异常"),
                    "异常经办人": row.get("异常经办人"),
                    "status": row.get("status"),
                    "abnormal": row.get("abnormal"),
                    "备注说明": row.get("备注说明"),
                }
                for row in entry_order
            ],
            "entry_order": [row.get("归还号") for row in entry_order],
            "event_order": [row.get("归还号") for row in event_order],
            "order_conflict": [row.get("归还号") for row in entry_order]
            != [row.get("归还号") for row in event_order],
            "external_seal": None if external is None else {
                "归还号": external.get("归还号"),
                "签章编号": external.get("签章编号"),
                "实际签收人": external.get("实际签收人"),
                "实际签收时点": external.get("实际签收时点"),
            },
            "warehouse_receipt": None if warehouse is None else {
                "归还号": warehouse.get("归还号"),
                "签章编号": warehouse.get("签章编号"),
                "实际签收人": warehouse.get("实际签收人"),
                "实际签收时点": warehouse.get("实际签收时点"),
                "开箱异常": warehouse.get("开箱异常"),
                "异常经办人": warehouse.get("异常经办人"),
            },
        })

    return {
        "keyword": keyword or "",
        "total": len(traces),
        "traces": traces,
    }


# ── 统计数据队列（各模块可读取其他模块的业务对象）─────────────────

def cross_snapshot() -> dict[str, Any]:
    """供前端仪表板使用的全局跨模块快照。"""
    sn: dict[str, Any] = {}
    for name in store.module_names():
        rows = _rows(name)
        by_status = {}
        for r in rows:
            s = r.get("status", "")
            by_status[s] = by_status.get(s, 0) + 1
        sn[name] = {"total": len(rows), "by_status": by_status,
                     "abnormal": sum(1 for r in rows if r.get("abnormal"))}
    return sn