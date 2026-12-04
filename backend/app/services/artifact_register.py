"""文物登记领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。"""
from __future__ import annotations

from app.services.base import BaseModuleService


class ArtifactRegisterService(BaseModuleService):
    MODULE = "artifact_register"
    ENTITY = "藏品档案"
    OPERATION_TERM = "确认登记"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "藏品编号", "藏品名称", "年代", "质地", "尺寸", "级别", "收藏单位",
        "当前责任人", "再借资格", "责任凭据", "备注说明",
    ]
    REQUIRED_FIELDS = ["藏品编号", "藏品名称", "年代"]
    STATUS_ORDER = ["待登记", "已登记", "借出", "修复中", "注销"]
    ACTION_RULES = {"确认登记": "已登记", "借出登记": "借出", "送修标记": "修复中", "注销档案": "注销"}
    NEGATIVE_ACTIONS = []
