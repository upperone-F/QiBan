"""角色工具注册表：共享底座 + 角色专属，统一入口与确定性降级。

分层约定：
  shared  所有角色默认可用（读用户上下文、读写角色自己的数据）
  role    只在角色 JSON 的 tools 里声明后才可用
  输出动作 print / card / learn / llm 属于脚本语法，不进注册表

新增工具只需在 REGISTRY 里加一项，run() 与校验逻辑自动生效。
用户日记只读：没有任何工具能写 entries 或 diary。
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from dataclasses import dataclass
from typing import Awaitable, Callable

import httpx

import storage
from config import MEMORY_DAYS, ROOT_DIR


@dataclass(frozen=True)
class Tool:
    name: str
    scope: str          # shared | role
    mode: str           # read | write
    target: str         # user | character | external | asset | context
    desc: str
    handler: Callable[..., Awaitable[dict]]


@dataclass
class Context:
    date: str
    text: str = ""
    character_id: str = ""
    memory_enabled: bool = False
    recall: bool = False
    city: str = ""
    limit: int = 3


WEEK = "一二三四五六日"


def _text(value) -> str:
    if isinstance(value, dict):
        return str(value.get("text") or value.get("summary") or "")
    return str(value or "")


def _stamp(date: str) -> dict:
    try:
        d = dt.date.fromisoformat(date)
        return {"date": date, "weekday": "星期" + WEEK[d.weekday()]}
    except ValueError:
        return {"date": date, "weekday": ""}


async def _recent_diaries(date: str, days: int) -> list[str]:
    try:
        anchor = dt.date.fromisoformat(date)
    except ValueError:
        return []
    lines: list[str] = []
    for i in range(0, max(1, days)):
        day = (anchor - dt.timedelta(days=i)).isoformat()
        doc = await storage.get_diary(day)
        for block in (doc.get("blocks") or [])[:4]:
            text = re.sub(r"@[^\s@]+", "", str(block.get("content") or "")).strip()
            if text:
                lines.append(f"{day}：{text[:80]}")
        if len(lines) >= 8:
            break
    return lines


def _mood(text: str) -> str:
    from agent.response_policy import decide
    topic = decide(text)["topic"]
    return {"negative": "低落", "progress": "有进展", "bug": "烦躁", "default": "平稳"}[topic]


async def _weather(date: str, city: str) -> dict:
    target = (city or "北京").strip()
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"https://wttr.in/{target}?format=j1")
        data = r.json()
        cur = data["current_condition"][0]
        temp = int(cur.get("temp_C") or 20)
        desc = (cur.get("weatherDesc") or [{}])[0].get("value", "")
        low = data.get("weather", [{}])[0].get("mintempC", "")
        high = data.get("weather", [{}])[0].get("maxtempC", "")
        outfit = (
            "穿件厚外套，别忘了围巾。" if temp <= 8 else
            "一件外套就够了，早晚加件薄的。" if temp <= 17 else
            "短袖加一件薄外套，方便脱。" if temp <= 25 else
            "轻薄透气就好，记得带水。"
        )
        return {
            "ok": True, "city": target, "temp": f"{temp}℃", "range": f"{low}~{high}℃",
            "summary": f"{target}今天{desc or '天气不错'}，{temp}℃（{low}~{high}℃）。",
            "outfit": outfit,
        }
    except Exception:
        return {
            "ok": False, "city": target, "temp": "未知", "range": "",
            "summary": f"暂时没拿到{target}的实时天气。",
            "outfit": "先看一眼窗外再决定吧：早晚温差大就带件外套。",
        }


def _ledger_entries(text: str, date: str, character_id: str) -> list[dict]:
    entries = []
    for match in re.finditer(r"([+-]?)\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)\s*(元|块)?", text):
        raw = match.group(0).strip()
        amount = float(match.group(2))
        if amount >= 10000 or len(match.group(2).split(".")[0]) > 4:
            continue
        window = text[max(0, match.start() - 6): match.end() + 6]
        if match.group(1) == "-" or any(k in window for k in ("支出", "花了", "买", "付", "餐", "打车")):
            kind = "支出"
        elif any(k in window for k in ("收入", "工资", "进账", "收到", "报销")):
            kind = "收入"
        else:
            kind = "支出"
        entries.append({"amount": amount, "kind": kind, "raw": raw, "date": date})
    return entries


def _sticker(text: str, mood: str) -> dict:
    try:
        catalog = json.loads((ROOT_DIR / "server" / "sticker-catalog.json").read_text(encoding="utf-8"))
        items = catalog.get("items") or []
    except Exception:
        items = []
    prefer = {"低落": ("pet", "memo"), "有进展": ("shape", "stamp"), "烦躁": ("kao", "memo")}.get(mood, ("word", "wx"))
    pool = [i for i in items if i.get("c") in prefer] or items
    if not pool:
        return {"c": "memo", "k": "yellow", "n": "黄便签"}
    seed = int(hashlib.md5((text + mood).encode("utf-8")).hexdigest(), 16)
    item = pool[seed % len(pool)]
    return {"c": item.get("c", "memo"), "k": item.get("k", "yellow"), "n": item.get("n", "便签")}


# ---- 工具 handler：统一接收 Context，返回可被 {{别名.字段}} 引用的 dict --------

async def _diary_today(ctx: Context) -> dict:
    doc = await storage.get_diary(ctx.date)
    lines = [re.sub(r"@[^\s@]+", "", str(b.get("content") or "")).strip()
             for b in doc.get("blocks") or []]
    lines = [x for x in lines if x]
    return {"ok": bool(lines), "lines": lines, "text": "；".join(lines) or "今天这一页还是空的。"}


async def _diary_recent(ctx: Context) -> dict:
    if not ctx.memory_enabled:
        return {"ok": False, "lines": [], "text": "用户这次没有开启记忆，不读前几天。"}
    lines = await _recent_diaries(ctx.date, ctx.limit or MEMORY_DAYS)
    return {"ok": bool(lines), "lines": lines, "text": "；".join(lines) or "前几天还没有日记。"}


async def _diary_search(ctx: Context) -> dict:
    """轻量历史检索：扫用户自己的全部日记，只返回片段，绝不改写正文。"""
    if not ctx.memory_enabled or not ctx.recall:
        return {"ok": False, "lines": [], "text": "用户这次没有授权检索历史日记。"}
    query = re.sub(r"@[^\s@]+", "", ctx.text).strip()
    keys = re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}", query)[:6]
    if not keys:
        return {"ok": False, "lines": [], "text": "这一段没有可检索的关键词。"}
    hits: list[tuple[int, str, str]] = []
    for item in await storage.list_diaries():
        day = str(item.get("date") or "")
        if not day or day == ctx.date:
            continue
        doc = await storage.get_diary(day)
        for block in doc.get("blocks") or []:
            text = re.sub(r"@[^\s@]+", "", str(block.get("content") or "")).strip()
            if not text:
                continue
            score = sum(1 for k in keys if k in text)
            if score:
                hits.append((score, day, text[:80]))
    hits.sort(key=lambda x: (x[0], x[1]), reverse=True)
    lines = [f"{day}：{text}" for _score, day, text in hits[:ctx.limit or 5]]
    return {"ok": bool(lines), "lines": lines,
            "text": "；".join(lines) or "没有找到相关的历史日记。"}


async def _mood_tool(ctx: Context) -> dict:
    value = _mood(ctx.text)
    return {"ok": True, "mood": value, "text": f"这段文字的情绪大致是「{value}」。"}


async def _datetime_tool(ctx: Context) -> dict:
    stamp = _stamp(ctx.date)
    return {"ok": True, **stamp, "text": f"{ctx.date} {stamp['weekday']}"}


async def _weather_tool(ctx: Context) -> dict:
    return await _weather(ctx.date, ctx.city)


async def _memory(ctx: Context, *, search: bool) -> dict:
    if not ctx.memory_enabled:
        return {"ok": False, "items": [], "text": "用户这次没有开启记忆。"}
    items = await storage.list_memories(ctx.character_id)
    query = re.sub(r"@[^\s@]+", "", ctx.text).strip()
    if search and query:
        keys = re.findall(r"[\u4e00-\u9fa5A-Za-z0-9]{2,}", query)[:8]
        items = [m for m in items if any(k in str(m.get("text") or "") for k in keys)] or items
    items = items[-ctx.limit:] if ctx.limit else items
    lines = [f"{m.get('created_at', '')[:10]}：{m.get('text', '')}" for m in items]
    return {"ok": bool(items), "items": items, "text": "；".join(lines) or "还没有可查的记忆。"}


async def _memory_list(ctx: Context) -> dict:
    return await _memory(ctx, search=False)


async def _memory_search(ctx: Context) -> dict:
    return await _memory(ctx, search=True)


async def _bookkeeping_add(ctx: Context) -> dict:
    entries = _ledger_entries(ctx.text, ctx.date, ctx.character_id)
    for entry in entries:
        await storage.save_memory({
            "character_id": ctx.character_id, "kind": "ledger", "date": ctx.date,
            "text": f"{entry['kind']} {entry['amount']:.2f} 元（{entry['raw']}）",
            "amount": entry["amount"], "flow": entry["kind"],
        })
    summary = "、".join(f"{e['kind']} {e['amount']:.2f} 元" for e in entries)
    return {"ok": bool(entries), "entries": entries,
            "text": f"已记下 {summary}。" if entries else "这段里没看到明确的金额，先不记账。"}


async def _bookkeeping_balance(ctx: Context) -> dict:
    items = [m for m in await storage.list_memories(ctx.character_id) if m.get("kind") == "ledger"]
    income = sum(float(m.get("amount") or 0) for m in items if m.get("flow") == "收入")
    expense = sum(float(m.get("amount") or 0) for m in items if m.get("flow") == "支出")
    return {"ok": bool(items), "income": income, "expense": expense,
            "balance": income - expense,
            "text": f"目前记了 {len(items)} 笔：收入 {income:.2f} 元，支出 {expense:.2f} 元，结余 {income - expense:.2f} 元。" if items else "账本还是空的。"}


async def _sticker_pick(ctx: Context) -> dict:
    value = _sticker(ctx.text, _mood(ctx.text))
    return {"ok": True, "sticker": value, "text": f"配一枚「{value['n']}」贴纸。"}


async def _timer_due(ctx: Context) -> dict:
    items = [t for t in await storage.list_timers(ctx.character_id)
             if str(t.get("due_date") or "") <= ctx.date and not t.get("done")]
    lines = [f"提醒：{t.get('text', '')}" for t in items]
    return {"ok": bool(items), "items": items, "text": "；".join(lines) if items else "没有到期的提醒。"}


async def _user_profile(ctx: Context) -> dict:
    """用户画像只读给角色，绝不返回到日记正文或手账。"""
    import storage
    p = await storage.get_profile()
    parts = [f"{k}={p[k]}" for k in ("gender", "age", "city", "notes") if p.get(k)]
    text = "主人画像：" + "、".join(parts) if parts else "主人还没有填画像，按一般情况给建议就好。"
    return {"ok": bool(parts), **p, "text": text}


# ---- 特色角色的素材库：全部内置、确定性、不联网、不写用户数据 ----------------

# 文学：内置的唐宋名句小库。每一句都带出处，角色只能从这里挑，不允许自己"想"一句出来。
LIT_LIBRARY = [
    {"line": "莫听穿林打叶声，何妨吟啸且徐行。", "source": "苏轼《定风波》", "tags": ["烦躁", "低落"]},
    {"line": "竹杖芒鞋轻胜马，谁怕？一蓑烟雨任平生。", "source": "苏轼《定风波》", "tags": ["烦躁", "平稳"]},
    {"line": "回首向来萧瑟处，归去，也无风雨也无晴。", "source": "苏轼《定风波》", "tags": ["释然", "平稳"]},
    {"line": "行到水穷处，坐看云起时。", "source": "王维《终南别业》", "tags": ["迷茫", "平稳"]},
    {"line": "采菊东篱下，悠然见南山。", "source": "陶渊明《饮酒·其五》", "tags": ["平稳"]},
    {"line": "久在樊笼里，复得返自然。", "source": "陶渊明《归园田居·其一》", "tags": ["疲惫", "释然"]},
    {"line": "长风破浪会有时，直挂云帆济沧海。", "source": "李白《行路难》", "tags": ["低落", "有进展"]},
    {"line": "山重水复疑无路，柳暗花明又一村。", "source": "陆游《游山西村》", "tags": ["迷茫", "有进展"]},
    {"line": "沉舟侧畔千帆过，病树前头万木春。", "source": "刘禹锡《酬乐天扬州初逢席上见赠》", "tags": ["低落"]},
    {"line": "野火烧不尽，春风吹又生。", "source": "白居易《赋得古原草送别》", "tags": ["低落", "有进展"]},
    {"line": "空山新雨后，天气晚来秋。", "source": "王维《山居秋暝》", "tags": ["平稳"]},
    {"line": "野旷天低树，江清月近人。", "source": "孟浩然《宿建德江》", "tags": ["孤独", "平稳"]},
    {"line": "众里寻他千百度，蓦然回首，那人却在，灯火阑珊处。", "source": "辛弃疾《青玉案·元夕》", "tags": ["期待", "迷茫"]},
    {"line": "无可奈何花落去，似曾相识燕归来。", "source": "晏殊《浣溪沙》", "tags": ["低落", "释然"]},
    {"line": "小舟从此逝，江海寄余生。", "source": "苏轼《临江仙·夜归临皋》", "tags": ["疲惫"]},
    {"line": "但愿人长久，千里共婵娟。", "source": "苏轼《水调歌头》", "tags": ["思念"]},
    {"line": "此情无计可消除，才下眉头，却上心头。", "source": "李清照《一剪梅》", "tags": ["思念", "低落"]},
    {"line": "泪眼问花花不语，乱红飞过秋千去。", "source": "欧阳修《蝶恋花》", "tags": ["低落"]},
    {"line": "欲穷千里目，更上一层楼。", "source": "王之涣《登鹳雀楼》", "tags": ["有进展"]},
    {"line": "会当凌绝顶，一览众山小。", "source": "杜甫《望岳》", "tags": ["有进展", "期待"]},
    {"line": "停车坐爱枫林晚，霜叶红于二月花。", "source": "杜牧《山行》", "tags": ["平稳", "喜悦"]},
    {"line": "人生若只如初见，何事秋风悲画扇。", "source": "纳兰性德《木兰花·拟古决绝词柬友》", "tags": ["思念", "低落"]},
    {"line": "落霞与孤鹜齐飞，秋水共长天一色。", "source": "王勃《滕王阁序》", "tags": ["平稳", "喜悦"]},
    {"line": "感时花溅泪，恨别鸟惊心。", "source": "杜甫《春望》", "tags": ["低落"]},
]

LIT_HINTS = [
    ("思念", ("想你", "想念", "很久没", "见面", "回家", "离开")),
    ("孤独", ("一个人", "没人", "孤单", "独自")),
    ("疲惫", ("累", "困", "撑不住", "熬夜", "没力气", "加班", "下班")),
    ("迷茫", ("迷茫", "不知道", "方向", "意义", "犹豫", "没留下")),
    ("期待", ("期待", "盼望", "希望", "打算", "明天要")),
    ("释然", ("释然", "放下", "想通", "算了", "也好")),
    ("喜悦", ("开心", "高兴", "太好了", "哈哈")),
]

# 科学：只给"从哪个角度看"和一句可检验的追问，不提供任何事实性数据。
SCI_LENSES = [
    {"id": "scale", "n": "尺度", "ask": "把这件事放到更长的时间尺度上看，它还成立吗？"},
    {"id": "mechanism", "n": "机制", "ask": "这件事背后，是哪几个环节在起作用？"},
    {"id": "probability", "n": "概率", "ask": "这类事发生的可能性有多大？我们凭什么这么估？"},
    {"id": "feedback", "n": "反馈", "ask": "这里有没有一个正反馈或负反馈，在放大它或者稳住它？"},
    {"id": "measurement", "n": "测量", "ask": "我们怎么知道是这样？有什么能观察、能记录的证据？"},
    {"id": "energy", "n": "能量", "ask": "这件事在消耗什么、恢复什么？收支怎么算？"},
    {"id": "frame", "n": "参照系", "ask": "换一个参照系看同一件事，结论会变吗？"},
    {"id": "evolution", "n": "演化", "ask": "这种反应为什么会被保留下来？它原本解决什么问题？"},
]

# 占卜：自写的二十四张日签，正逆位只是话头，不预测、不算命。
DIVINATION_DECK = [
    {"n": "晨光", "up": "新的开始", "rev": "还没准备好", "kw": "开始"},
    {"n": "潮汐", "up": "顺其自然", "rev": "硬推会退", "kw": "节奏"},
    {"n": "灯芯", "up": "省着点用", "rev": "别省过头", "kw": "消耗"},
    {"n": "旧页", "up": "答案在以前写过的地方", "rev": "别翻旧账", "kw": "回看"},
    {"n": "石阶", "up": "一步一步", "rev": "跳级会摔", "kw": "次序"},
    {"n": "檐雨", "up": "淋一会儿也没事", "rev": "记得带伞", "kw": "允许"},
    {"n": "风筝", "up": "松手才飞得高", "rev": "线抓太紧", "kw": "放手"},
    {"n": "炉火", "up": "先暖起来再说话", "rev": "别在气头上讲", "kw": "温度"},
    {"n": "渡口", "up": "等船不如找船", "rev": "别急着上船", "kw": "选择"},
    {"n": "纸船", "up": "小事可以轻轻放", "rev": "别把大事折进去", "kw": "轻重"},
    {"n": "麦田", "up": "慢就是快", "rev": "别等风来", "kw": "耐心"},
    {"n": "钟摆", "up": "情绪会自己回来", "rev": "别在低点做决定", "kw": "起伏"},
    {"n": "钥匙", "up": "答案在你手上", "rev": "换把锁试试", "kw": "主动"},
    {"n": "沙漏", "up": "时间在走", "rev": "别数沙子", "kw": "时间"},
    {"n": "邮戳", "up": "有人收到了", "rev": "信还没寄", "kw": "传达"},
    {"n": "井水", "up": "往下看更清", "rev": "别搅浑", "kw": "沉静"},
    {"n": "折扇", "up": "收起来也是本事", "rev": "别硬撑开", "kw": "收放"},
    {"n": "萤火", "up": "小亮也是亮", "rev": "别拿它照路", "kw": "微光"},
    {"n": "远山", "up": "看着远，走着近", "rev": "别只看山", "kw": "远近"},
    {"n": "针脚", "up": "缝好这一针", "rev": "别拆整件", "kw": "当下"},
    {"n": "茶烟", "up": "歇一口再走", "rev": "别凉了", "kw": "停顿"},
    {"n": "门帘", "up": "掀开看看", "rev": "关着也行", "kw": "边界"},
    {"n": "归鸟", "up": "回得去", "rev": "先找个落脚处", "kw": "归处"},
    {"n": "空白", "up": "这一页还没写", "rev": "别急着填满", "kw": "留白"},
]
DIVINATION_NOTE = "仅供玩味，不作预测"

# 情绪：比 mood 更细的一层。只描述，不诊断、不贴标签。
EMOTION_WORDS = {
    "喜悦": ["开心", "高兴", "太好了", "哈哈", "快乐", "满足", "幸福", "兴奋",
             "搞定", "跑通", "解决了", "终于", "不错", "顺利"],
    "平静": ["平静", "安静", "踏实", "放松", "舒服", "缓过来", "松了口气", "安稳"],
    "期待": ["期待", "盼望", "希望", "想试试", "打算", "明天要", "下次"],
    "感激": ["感谢", "幸好", "多亏", "谢谢", "庆幸"],
    "焦虑": ["焦虑", "紧张", "担心", "慌", "压力", "不安", "悬着", "忐忑", "发愁"],
    "疲惫": ["累", "疲惫", "撑不住", "熬夜", "没力气", "倦怠", "耗尽", "精疲力尽", "加班"],
    "委屈": ["委屈", "难过", "想哭", "心酸", "被误解", "憋屈", "难受", "失落",
             "舍不得", "遗憾"],
    "愤怒": ["生气", "烦", "气死", "恼火", "讨厌", "火大", "凭什么", "窝火"],
    "孤独": ["一个人", "孤单", "没人", "寂寞", "独处", "没人说话"],
    "迷茫": ["迷茫", "不知道", "不确定", "方向", "意义", "值得吗", "犹豫", "没底",
             "没留下"],
    "释然": ["释然", "放下", "想通", "无所谓", "也好", "算了", "接受"],
    "自我怀疑": ["怪我", "我不行", "是不是我", "没用", "失败", "做不好", "配不上"],
}
# 单字词容易误伤（"困难"里的"困"、"麻烦"里的"烦"），命中这些组合就跳过
EMOTION_BLOCK = {"麻烦", "烦人", "耐烦", "积累", "累计", "劳累", "烦琐"}
EMOTION_NEGATION = ("不", "没", "没有", "别", "未", "并不", "不太", "算不上", "谈不上")


def _seed(*parts: str) -> int:
    return int(hashlib.md5("|".join(str(p) for p in parts).encode("utf-8")).hexdigest(), 16)


async def _lit_echo(ctx: Context) -> dict:
    """文学角色用：从内置名句库里挑一句合得上的，带出处，绝不自己编。"""
    mood = _mood(ctx.text)
    tags = {mood}
    for tag, words in LIT_HINTS:
        if any(w in ctx.text for w in words):
            tags.add(tag)
    pool = [x for x in LIT_LIBRARY if tags & set(x["tags"])] or LIT_LIBRARY
    pick = pool[_seed(ctx.date, ctx.text, "lit") % len(pool)]
    return {
        "ok": True, "line": pick["line"], "source": pick["source"], "mood": mood,
        "text": f"「{pick['line']}」——{pick['source']}",
    }


async def _sci_lens(ctx: Context) -> dict:
    """科学角色用：只给视角和一句可检验的追问，不给事实性结论。"""
    pick = SCI_LENSES[_seed(ctx.date, ctx.text, "sci") % len(SCI_LENSES)]
    return {
        "ok": True, "id": pick["id"], "lens": pick["n"], "ask": pick["ask"],
        "text": f"今天从「{pick['n']}」这个角度看：{pick['ask']}",
    }


async def _divination_draw(ctx: Context) -> dict:
    """占卜角色用：抽一张自制日签。同一天同一段文字抽到的永远是同一张。"""
    seed = _seed(ctx.date, ctx.text, "sign")
    card = DIVINATION_DECK[seed % len(DIVINATION_DECK)]
    up = (seed // len(DIVINATION_DECK)) % 2 == 0
    side = "正位" if up else "逆位"
    mean = card["up"] if up else card["rev"]
    return {
        "ok": True, "n": card["n"], "side": side, "mean": mean, "kw": card["kw"],
        "card": {"n": card["n"], "side": side, "mean": mean, "kw": card["kw"]},
        "disclaimer": DIVINATION_NOTE,
        "text": f"抽到「{card['n']}」（{side}）：{mean}。{DIVINATION_NOTE}。",
    }


def scan_emotions(text: str) -> list[tuple[int, str, list[str]]]:
    """按细分词库找出情绪、轻重和线索词；认否定、避开歧义单字。

    返回 [(命中词数, 情绪名, 线索词)]，按轻重排序。角色回应和情绪轨迹共用这一套。
    """
    text = str(text or "")
    hits: list[tuple[int, int, str, list[str]]] = []
    for order, (name, words) in enumerate(EMOTION_WORDS.items()):
        found: list[str] = []
        for word in words:
            start = 0
            while True:
                i = text.find(word, start)
                if i < 0:
                    break
                start = i + len(word)
                before = text[max(0, i - 3):i]
                if any(n in before for n in EMOTION_NEGATION):
                    continue
                if any(b in text[max(0, i - 1): i + len(word) + 1] for b in EMOTION_BLOCK):
                    continue
                if word not in found:
                    found.append(word)
        if found:
            hits.append((len(found), order, name, found))
    hits.sort(key=lambda x: (-x[0], x[1]))
    return [(s, n, ws) for s, _o, n, ws in hits]


async def _emotion_scan(ctx: Context) -> dict:
    """情绪分析角色用：按细分词库找出这段里的情绪、轻重和线索词。"""
    hits = scan_emotions(ctx.text)
    if not hits:
        return {"ok": True, "empty": True, "top": "", "second": "", "words": "",
                "items": [], "text": "这段里没有明显的情绪词，更像在陈述一件事。"}
    top = hits[0]
    second = hits[1] if len(hits) > 1 else None
    words = "、".join(dict.fromkeys(w for _s, _n, ws in hits for w in ws))
    mixed = f"，其次是「{second[1]}」，两种情绪是混在一起的" if second else ""
    return {
        "ok": True, "empty": False, "top": top[1], "second": second[1] if second else "",
        "words": words,
        "items": [{"emotion": n, "score": s, "words": ws} for s, n, ws in hits],
        "text": f"这段里最明显的是「{top[1]}」{mixed}；线索词：{words}。",
    }


POEM_IMAGES = ["灯", "雨", "窗", "纸", "茶", "路", "云", "猫", "地铁", "晚风",
               "钥匙", "纸船", "旧信", "阳台", "闹钟", "水杯", "树影", "楼梯",
               "便利店", "被角"]


async def _poem_cue(ctx: Context) -> dict:
    """唱和角色用：给一个今天的意象，让续句有落点。"""
    image = POEM_IMAGES[_seed(ctx.date, ctx.text, "poem") % len(POEM_IMAGES)]
    return {"ok": True, "image": image, "text": f"今天的意象是「{image}」。你写一句，我接一句。"}


# ---- 注册表：新增工具只改这里 ----------------------------------------------

REGISTRY: dict[str, Tool] = {
    "diary.today": Tool("diary.today", "shared", "read", "user", "读今天这一页的用户正文", _diary_today),
    "diary.recent": Tool("diary.recent", "shared", "read", "user", "读最近几天的用户正文", _diary_recent),
    "diary.search": Tool("diary.search", "shared", "read", "user", "按关键词检索历史日记，需 recall 且用户开启记忆", _diary_search),
    "mood": Tool("mood", "shared", "read", "context", "判断当前段落的情绪", _mood_tool),
    "datetime": Tool("datetime", "shared", "read", "context", "当前日期与星期", _datetime_tool),
    "memory.list": Tool("memory.list", "shared", "read", "character", "读角色自己的记忆", _memory_list),
    "memory.search": Tool("memory.search", "shared", "read", "character", "搜角色自己的记忆", _memory_search),
    "timer.due": Tool("timer.due", "shared", "read", "character", "查角色到期提醒", _timer_due),
    "user.profile": Tool("user.profile", "shared", "read", "user", "只读用户画像，用于个性化建议", _user_profile),
    "weather": Tool("weather", "role", "read", "external", "查实时天气与穿搭建议", _weather_tool),
    "bookkeeping.add": Tool("bookkeeping.add", "role", "write", "character", "从段落识别金额并记账", _bookkeeping_add),
    "bookkeeping.balance": Tool("bookkeeping.balance", "role", "read", "character", "查账本结余", _bookkeeping_balance),
    "sticker.pick": Tool("sticker.pick", "role", "read", "asset", "按情绪挑一枚贴纸", _sticker_pick),
    "lit.echo": Tool("lit.echo", "role", "read", "asset", "从内置唐宋名句库挑一句合得上的，带出处", _lit_echo),
    "sci.lens": Tool("sci.lens", "role", "read", "asset", "给一个科学视角和一句可检验的追问，不给事实数据", _sci_lens),
    "divination.draw": Tool("divination.draw", "role", "read", "asset", "抽一张自制日签，仅供玩味不作预测", _divination_draw),
    "emotion.scan": Tool("emotion.scan", "role", "read", "context", "按细分词库扫描这段的情绪与线索词", _emotion_scan),
    "poem.cue": Tool("poem.cue", "role", "read", "asset", "给唱和一个今天的意象", _poem_cue),
}

ALLOWED_TOOLS = set(REGISTRY)
SHARED_TOOLS = {name for name, tool in REGISTRY.items() if tool.scope == "shared"}
ROLE_TOOLS = {name for name, tool in REGISTRY.items() if tool.scope == "role"}


def allowed_for(character: dict | None) -> set[str]:
    """角色可用工具 = 共享底座 + 角色声明的专属工具。"""
    declared = (character or {}).get("tools") or []
    if isinstance(declared, dict):
        own = set(declared.get("own") or [])
    elif isinstance(declared, (list, tuple, set)):
        own = set(declared)
    else:
        own = set()
    return set(SHARED_TOOLS) | (own & ROLE_TOOLS)


async def run(name: str, *, date: str, text: str = "", character_id: str = "",
              memory_enabled: bool = False, recall: bool = False, city: str = "",
              limit: int = 3) -> dict:
    """统一工具入口。任何工具异常都降级为确定性文案，不打断角色回应。"""
    tool = REGISTRY.get(name)
    if not tool:
        return {"ok": False, "text": f"工具 {name} 不存在。"}
    ctx = Context(
        date=date, text=text, character_id=character_id,
        memory_enabled=memory_enabled, recall=recall, city=city, limit=limit,
    )
    try:
        result = await tool.handler(ctx)
        return result if isinstance(result, dict) else {"ok": False, "text": ""}
    except Exception as exc:
        return {"ok": False, "text": f"工具 {name} 暂时不可用。", "degraded": str(exc)}
