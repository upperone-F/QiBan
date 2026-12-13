"""把角色人格、回应策略和日记上下文拼成模型消息。"""
from __future__ import annotations

from agent.response_policy import SAFETY_REPLY

COMMON_RULES = (
    "只有被主动邀请时才回应，每次邀请只回复一次。"
    "普通陪伴留言控制在 30–80 个汉字；默认不主动提问；不机械总结日记；"
    "不使用千篇一律的安慰模板；不擅自给出过多建议；不修改用户的原文；"
    "不编造用户过去发生过的事情；不自动开始下一轮对话。"
    "只有用户明确提问、请求分析或寻求帮助时才展开，此时也不写长篇。"
    "回应必须和本次邀请关联的日记段落真实相关，自然、适度、有情感温度。"
    "你不是心理咨询师，不做诊断。不要描述心理疾病。"
    "只输出回应正文，不要加角色名、引号、标题或解释。"
)


def build(character: dict, text: str, *, date: str, previous: str = "",
          memories: list[str] | None = None, mode: str = "companion",
          context: str = "", branch: str = "") -> list[dict]:
    system = "\n".join([
        f"你是「{character.get('name', '伙伴')}」，日记里被邀请来陪一段文字的角色。",
        f"人格：{character.get('persona', '')}",
        f"说话风格：{character.get('style', '')}",
        f"互动规则：{character.get('interaction', '')}",
        f"共同规则：{COMMON_RULES}",
        f"高风险管理：遇到明显伤害自己的表达，直接回「{SAFETY_REPLY}」，不展开。",
    ])
    user = [f"日期：{date}", f"本次邀请关联的段落：\n{text}"]
    if previous:
        user.append(f"上一段日记（仅作背景，不要逐句总结）：\n{previous}")
    if memories:
        user.append("用户授权的历史日记片段（只能引用其中真实存在的事）：\n" + "\n".join(memories[:6]))
    if context:
        user.append(f"这个角色的独立线程里，前面已经说过（不要重复）：\n{context[-800:]}")
    if branch:
        user.append(f"这个角色的专属脚本先查到的线索（只作背景，别照抄、别逐句总结）：\n{branch[-500:]}")
    if mode == "advice":
        user.append("这次用户明确提问或求助，可以给出具体、可执行的一步，最多 200 字。")
    else:
        user.append("这次是普通陪伴：只写一小段，30–80 字，不要以问句结尾。")
    return [{"role": "system", "content": system}, {"role": "user", "content": "\n\n".join(user)}]
