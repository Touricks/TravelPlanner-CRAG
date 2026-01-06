"""
Validator Node - 特征验证节点
==============================
检查用户特征完整性，采用两级字段分类策略
"""

from typing import Any

from seekdb_agent.state import CRAGState, UserFeatures


def _is_field_missing(user_features: UserFeatures | dict[str, Any], field: str) -> bool:
    """
    检查字段是否缺失

    Args:
        user_features: 用户特征字典
        field: 字段名

    Returns:
        bool: True表示字段缺失，False表示字段存在

    逻辑：
        - 列表字段（interests, must_visit, dietary_options）：
          检查是否为 None 或空列表
        - 整数字段（travel_days, pois_per_day）：检查是否为 None 或 0
        - 字符串字段（其他）：检查是否为 None 或空字符串
    """
    # 转为字典以便访问
    features_dict = dict(user_features) if user_features else {}

    value = features_dict.get(field)

    # 列表字段：检查是否为空列表或 None
    if field in ["interests", "must_visit", "dietary_options"]:
        return not value or (isinstance(value, list) and len(value) == 0)

    # 整数字段：检查是否为 None 或 0
    elif field in ["travel_days", "pois_per_day"]:
        return value is None or value == 0

    # 字符串字段：检查是否为 None 或空字符串
    else:
        return not value or value == ""


def validator_node(state: CRAGState) -> dict[str, Any]:
    """
    Validator节点：验证用户特征完整性（两级字段分类）

    字段分类策略：
        1. 核心必填字段（6个）：缺失会导致 feature_complete = False
           - destination（目的地）
           - travel_days（旅行天数）
           - interests（兴趣列表）
           - budget_meal（餐饮预算）
           - transportation（交通偏好）
           - pois_per_day（每天游览景点数量）

        2. 可选推荐字段（2个）：缺失会加入 missing_features，但不阻塞流程
           - must_visit（必去景点）
           - dietary_options（饮食偏好）

    输入（从state读取）：
        - user_features: 提取的用户特征

    输出（更新到state）：
        - feature_complete: bool（只看核心必填字段）
        - missing_features: list[str]（包含所有缺失字段：核心+可选）

    工作流逻辑：
        - 如果 feature_complete = True 且 missing_features 为空：
          → 直接进入搜索
        - 如果 feature_complete = True 但 missing_features 有可选字段：
          → 可以选择温和提示一次，或直接搜索
        - 如果 feature_complete = False：
          → 必须进入 AskUser，等待补充核心字段
    """
    user_features = state.get("user_features", {})

    # 核心必填字段（6个）- 缺失会阻塞
    core_required_fields = [
        "destination",
        "travel_days",
        "interests",
        "budget_meal",
        "transportation",
        "pois_per_day",
    ]

    # 可选推荐字段（2个）- 缺失不阻塞，但会提示
    optional_recommended_fields = [
        "must_visit",
        "dietary_options",
    ]

    missing = []
    core_missing = []

    # 检查核心必填字段
    for field in core_required_fields:
        if _is_field_missing(user_features, field):
            core_missing.append(field)
            missing.append(field)

    # 检查可选推荐字段
    for field in optional_recommended_fields:
        if _is_field_missing(user_features, field):
            missing.append(field)  # 加入 missing，但不影响 feature_complete

    # 返回验证结果
    return {
        "feature_complete": len(core_missing) == 0,  # 只看核心字段
        "missing_features": missing,  # 包含所有缺失字段（核心+可选）
    }
