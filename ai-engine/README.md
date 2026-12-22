# ai-engine · FastAPI 统一业务层

浏览器只调用这里的 `/api`；Tongye Node 后端和模型接口都只在服务端访问。

## 启动

```bash
python3 -m pip install -r requirements.txt
cp .env.example .env
python3 -m uvicorn main:app --reload --port 8000
```

**只需填一个 key**：在 `.env` 里写 `LLM_API_KEY=你的key`，重启 FastAPI 和 Node 两个进程，角色回应和手账排版都会走真模型。默认就是 DeepSeek（地址 `https://api.deepseek.com/v1`、模型 `deepseek-chat`），都不用填；要换别家兼容接口（通义 / 本地模型等）或给两个功能指定不同模型时，才填 `.env.example` 里的可选项，并且要写进 `.env` 才生效。Node 后端读同一份 `.env`，不会错位。没填 key 时角色用 `characters/*.json` 的语气库降级、手账走本地演示排版，链路仍可完整演示。`TONGYE_TOKEN` 默认空，与 `JOURNAL_TOKEN=` 启动的 Node 后端一致。

## 接口

| 接口 | 用途 |
|---|---|
| `GET /api/health` | 探测模型与 Tongye 后端配置 |
| `GET /api/config` | 接入状态：各功能走模型还是演示、用的什么模型（不含 key） |
| `GET /api/characters` | 角色列表（角色配置、脚本、能力标签） |
| `POST /api/characters` / `PUT` / `DELETE` | 自建角色（脚本动作白名单校验） |
| `POST /api/characters/:id/summon` | 召唤角色，按脚本出场并可产出卡片 |
| `GET /api/characters/:id/memories` / `POST` / `PUT` / `DELETE` | 角色记忆（learn / 账本）的增删改查 |
| `GET /api/characters/:id/timers` / `POST` / `DELETE` | 角色定时提醒 |
| `GET /api/subscriptions` / `POST /api/subscriptions/:id` | 订阅列表与开关 |
| `GET /api/profile` / `PUT /api/profile` | 用户画像（性别/年龄/城市/偏好），只读给角色个性化 |
| `GET /api/threads/:date` | 当天角色线程，按角色分组、互不串味 |
| `POST /api/threads/:date/:id` | 在角色线程里显式追问，不写进日记 |
| `GET /api/diaries` | 历史日记列表 |
| `GET /api/diaries/:date` | 日记正文 + 关联留言 |
| `PUT /api/diaries/:date` | 保存日记（只收 `user` 块） |
| `DELETE /api/diaries/:date` | 清空当天日记和留言 |
| `POST /api/mentions` | @ 角色一次邀请，生成一条留言 |
| `DELETE /api/replies/:id` | 删除留言，不动正文 |
| `POST /api/replies/:id/regenerate` | 重新生成一条留言 |
| `GET /api/scrapbooks` | 手账列表（侧边栏分组用） |
| `GET /api/scrapbook/:date/exists` | 这天有没有手账（日记页据此给「查看手账」入口） |
| `POST /api/scrapbook/:date` | 编排这一天的手账页（可传 `layout` / `style` / `hint`），保留用户自己贴的贴纸 |
| `GET /api/scrapbook/:date/page` | 读取手账页 + 用户在产品内的排版修改和摆过的贴纸 |
| `PUT /api/scrapbook/:date/page` | 保存手账的标题、风格、版式、旁注和贴纸 `mystk`（不改日记原话） |

`POST /api/mentions` 请求体：

```json
{
  "diary_date": "2026-12-01",
  "block_id": "u-001",
  "character_id": "xiaoman",
  "character_ids": ["xiaoman", "axu"],
  "request_id": "invite-001",
  "block_text": "前端还没保存时的兜底原文",
  "memory": false,
  "previous": ""
}
```

服务端按 `block_id` 读已保存的原文，`request_id` 相同只返回已有留言。`character_ids` 可一次邀请多位角色，按角色各自生成回应；每位角色一个独立线程。`memory` 为 `true` 才允许工具读取用户授权的历史片段。

## 存储

复用 Tongye 原生 KV，不另建数据库：

- `entries/<日期>`：用户正文块，AI 留言不写进来
- `companion_replies/<回复 ID>`：`reply_to_block_id` 指向触发它的用户段落
- `mention_requests/<request_id>`：邀请去重
- `character_memories` / `character_timers` / `thread_messages`：角色记忆、提醒与独立线程（不进日记正文）
- `characters_custom` / `subscriptions`：自建角色与订阅
- `user_profile/me`：用户画像，角色只读，不进日记正文或手账
- `diary/<日期>`：做成手账时镜像的用户正文，供 `journal/build` 读取
- `day/<月.日>`：Tongye 生成的手账底稿，由 Vue 手账页直接渲染
- `scrapbook_edits/<日期>`：用户在产品内改的标题、风格、版式、旁注和摆过的贴纸（`mystk`），与底稿分开存；带 `u:1` 的是用户自己贴/拖过的，重排时保留
- `scrapbook_index/<日期>`：侧边栏手账列表的轻量索引

## 规则

- 安全表达（自伤等）在后端直接返回求助指引，不调用模型。
- 普通陪伴 30–80 字、默认不提问、不总结日记、不编造历史；明确提问时才进入建议模式。
- 模型调用失败返回角色自己的降级短句，不丢用户正文。
- 角色脚本支持 `await / print / card / learn / llm / respond`；`await` 只能调用注册表中的工具，且必须在角色授权范围内，外部数据失败也有确定性降级。`respond` 把前面 `await` 到的线索作为 `branch` 交给统一回应链，让不同角色走不同工具分支，但安全拦截、问句清洗、模型降级仍是一套逻辑。
- 每个角色每次只出一条回应，正文一律由模型写：`print / card` 只把内容并进线索，不再单独出留言；脚本没写 `respond / llm` 时，线索交给统一回应链写。工具查到的金额、天气、牌面、引用等事实会在提示词里注明「原样采用，不要改写或编造」。
- 三位陪伴角色结构性分流：小满 `await mood` 做纯陪伴、阿序 `await diary.today` 全天梳理、小柚 `await mood + sticker.pick` 挑贴纸，差异来自脚本路径而非只靠提示词。
- 工具层分三层：`shared`（所有角色默认可用：读日记、情绪、日期、角色记忆、提醒、历史检索、只读用户画像）、`role`（角色 JSON 的 `tools` 里声明专属工具，如天气、账本、贴纸、名句、视角、日签、情绪切片、意象）、输出动作（`print / card / learn / llm / respond` 属于脚本语法，不是工具）。新增工具只改 `agent/tools.py` 的 `REGISTRY` 一处。
- `await` 可以带 `from`：把前面某一步查到的内容（如 `diary.today` 的整页正文）当作这一步的输入。这样情绪分析、选句、历史检索在「召唤」时分析的是日记本身，而不是那句召唤语。
- 特色角色的边界写死在工具里，不靠提示词自觉：`lit.echo` 只能从内置名句库取句并带出处；`sci.lens` 只给视角和追问、不含任何数字；`divination.draw` 同一天同一段永远抽同一张，且卡片固定带「仅供玩味，不作预测」；`emotion.scan` 认否定（"没那么焦虑"不算焦虑）并只报原文里出现过的线索词。
- 角色共 18 位：对位 Zigi 的 7 位官方 buddy（小班/贝果/天气女孩/彼得/布鲁诺/弘一/劳拉）、原创 5 位（小满/阿序/小柚/老歌 DJ/英文家教）、特色 6 位（墨白-文学、格物-科学、阿签-占卜、知微-情绪分析、拾遗-记忆回溯、唱和-文字游戏）。每位 `intro` 为第一人称自述，另带 `summonText`（召唤文案）和 `sample`（演示片段），便于课程演示。
- 用户日记只读：注册表里没有任何能写 `entries` / `diary` 的工具，角色只能改自己的记忆和提醒。
- 记忆有两个独立开关：用户每次邀请的 `memory`（不开则角色读不到任何历史），角色 JSON 的 `recall`（只有回溯型角色如彼得开启，才做全历史日记检索）。`diary.recent` 也受 `memory` 约束；`diary.today` 始终可读当天正文。
- `learn` 的记忆、账本和线程追问与生活日记正文分离，手账只会拿到用户原话。

测试：`python3 -m pytest -q`。
