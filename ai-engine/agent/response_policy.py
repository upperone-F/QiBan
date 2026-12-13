"""角色回应策略：安全拦截、类型判断、输出清洗。规则在后端执行，不只依赖提示词。"""
from __future__ import annotations

import re

SAFETY_KEYWORDS = [
    "自杀", "自残", "自伤", "轻生", "不想活", "活不下去", "结束生命",
    "伤害自己", "跳楼", "割腕", "吃安眠药", "消失算了",
]
SAFETY_REPLY = (
    "我听见你现在真的很不好受，这不是小事。如果你已经想到伤害自己，"
    "请现在就联系身边信任的人，或拨打 24 小时心理援助热线 400-161-9995 / 010-82951332。"
    "我会安静地陪着你，不用急着把今天写完。"
)

ADVICE_MARKERS = ["？", "?", "吗", "怎么", "怎么办", "为什么", "如何", "建议",
                  "帮我", "能不能", "该不该", "可不可以", "有什么办法", "教我"]
NEGATIVE_MARKERS = ["烦", "累", "焦虑", "压力", "沮丧", "难受", "不顺利", "报错",
                    "bug", "Bug", "BUG", "失败", "卡住", "崩溃", "打转", "委屈", "生气"]
PROGRESS_MARKERS = ["终于", "跑通", "解决", "找到", "搞定", "修好", "成功", "松了口气"]


def decide(text: str) -> dict:
    """返回 {type, safety, topic}。安全表达永远不进模型。"""
    value = str(text or "")
    if any(k in value for k in SAFETY_KEYWORDS):
        return {"type": "safety", "safety": True, "topic": "negative"}
    advice = any(k in value for k in ADVICE_MARKERS)
    if any(k in value for k in PROGRESS_MARKERS):
        topic = "progress"
    elif any(k in value for k in ["报错", "bug", "Bug", "BUG", "错误", "异常", "代码"]):
        topic = "bug"
    elif any(k in value for k in NEGATIVE_MARKERS):
        topic = "negative"
    else:
        topic = "default"
    return {"type": "advice" if advice else "companion", "safety": False, "topic": topic}


def clean(raw: str, mode: str = "companion") -> str:
    """去掉引号/角色名/机械追问；陪伴模式不允许留下问句。"""
    s = str(raw or "").strip()
    s = re.sub(r"^[\s\"'「『>]+", "", s)
    s = re.sub(r"^(小满|阿序|小柚)\s*[：:]\s*", "", s)
    s = re.sub(r"[\s\"'」』]+$", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    if mode != "companion":
        return s[:300]
    parts = [p for p in re.split(r"(?<=[。！？!?])", s) if p.strip()]
    kept = [p for p in parts if not re.search(r"[？?]", p)]
    result = "".join(kept).strip()
    if not result:
        result = "".join(parts).strip()
    return result[:180]
