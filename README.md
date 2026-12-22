# 栖伴 · QiBan

**你写你的，角色只在页边留一句。**

栖伴是一本人和 AI 角色一起写的手帐日记：一天一页，你落笔，被你 `@` 的角色在页边接一句；写完一键排成能贴、能拖、能换版式的手帐，还能导出成长图。角色会记住你说过的话，隔几天主动给你写一封回信。

技术栈：**Vue 3 + Vite**（前端）· **FastAPI**（业务层）· **Node 零依赖 JSON KV**（存储）· 任何 **OpenAI 兼容**的大模型。

---

## 界面预览

| 日记 | 手账 |
|---|---|
| ![日记页](docs/screenshots/01-diary.png) | ![手账页](docs/screenshots/03-scrapbook.png) |
| 横线本编辑器，输入 `@` 邀请角色，留言夹在对应那一行下面 | 一键把当天日记排成手账，贴纸可拖、可转、可压到字下面 |

| 角色市集 | 情绪轨迹 |
|---|---|
| ![角色市集](docs/screenshots/02-characters.png) | ![情绪轨迹](docs/screenshots/04-mood.png) |
| 订阅、召唤到今天、看角色的记忆和提醒 | 按月的情绪日历与排行，线索词必须来自你的原话 |

---

## 目录

- [界面预览](#界面预览)
- [功能一览](#功能一览)
- [本地部署](#本地部署)
- [接上大模型](#接上大模型)
- [数据存在哪](#数据存在哪)
- [项目结构](#项目结构)
- [测试](#测试)
- [几条规矩](#几条规矩)
- [素材与协议](#素材与协议)

---

## 功能一览

| 页面 | 路径 | 能做什么 |
|---|---|---|
| 日记 | `/diary/:date` | 横线本编辑器，停止输入约 0.9 秒自动保存；输入 `@` 邀请角色，留言以便签形式夹在对应行下；右下角「伙伴」小窗可按角色追问 |
| 手账 | `/scrapbook/:date` | 一键把当天日记排成手账：10 种版式 × 10 种风格、红笔划线、页边批注、矢量贴纸；贴纸可拖可转可改字；**导出长图 PNG** |
| 历史 | `/history` | 回看写过的日记，刷新后正文与留言完整恢复 |
| 情绪 | `/mood` | 按月的情绪日历、汇总句和情绪排行。**纯关键词规则，不调用模型**，线索词必须来自你的原文 |
| 回信 | `/letters` | 角色主动写来的信，引用你某天日记里的原话。可设开关、频率（每天／隔天／每 3 天／每周）和钟点 |
| 模型 | `/models` | 在页面上自己配模型：多家供应商预设、多套并存、按用途分配、一键测连通 |
| 角色 | `/characters` | 角色市集：订阅、召唤到今天、看档案（记忆 / 定时提醒）、填自己的画像 |
| 角色工坊 | `/studio` | 用脚本自建角色（`await` 取数据、`print` / `card` 把内容并进线索、`learn` 留下记忆、`llm` / `respond` 交给模型写回应） |

**每次只出一条回应**：角色先用工具查线索（情绪、账本、天气、旧日记、名句），再由模型用自己的语气写成一句话夹在日记里 —— 不再额外贴一张工具卡片，工具查到的数字和原句会写进那句话。

**角色阵容**：对位 Zigi 的 7 位（记账员小班、贝果、天气女孩、彼得、布鲁诺、僧人弘一、中文家教劳拉）＋ 原创 5 位（小满、阿序、小柚、老歌 DJ、英文家教）＋ 特色 6 位。每人 `intro` 都是第一人称自述，配一句召唤文案和一段演示日记。

**特色角色**（每个都带一个专属工具，机制不同而不是只换语气）：

| 角色 | 领域 | 专属工具 | 它做什么 |
|---|---|---|---|
| 墨白 | 文学 | `lit.echo` | 从内置唐宋名句小库里递一句合得上的，**必带出处**，不许自己编句子 |
| 格物 | 科学 | `sci.lens` | 只给一个视角（机制 / 尺度 / 概率 / 反馈…）和一句可验证的追问，**不给数字、不编研究** |
| 阿签 | 占卜 | `divination.draw` | 抽一张自写的二十四张日签，正逆位只是话头；**不预测、不算命**，卡片固定带「仅供玩味」 |
| 知微 | 情绪分析 | `emotion.scan` | 按细分词库找出情绪、轻重和混合关系，只描述**不诊断**，线索词必须来自原文 |
| 拾遗 | 记忆回溯 | `diary.search` | 从你自己以前的日记里**逐字**捡回一句相关的话，没找到就直说没找到 |
| 唱和 | 文字游戏 | `poem.cue` | 给一个今日意象，你写一句它接一句，只续不改 |

**不接模型也能完整演示**：没配 key 时，角色用各自语气库给确定性短句（标「演示回应」），手账走本地编排（全部用原话，不编自己的话）。整条链路离线可跑。

---

## 本地部署

### 0. 环境要求

| 需要 | 版本 | 怎么查 |
|---|---|---|
| Node.js | 18 及以上（推荐 20+） | `node -v` |
| Python | 3.10 及以上 | `python3 -V` |
| npm | 随 Node 一起装 | `npm -v` |

不需要数据库，不需要 Docker，不需要装 Claude / Codex 之类的 agent。

### 1. 克隆

```bash
git clone https://github.com/upperone-F/QiBan.git
cd QiBan
```

### 2. 启动三个服务（各占一个终端）

**终端 1 · 存储后端**（零依赖，不用 `npm install`）

```bash
node server/journal-server.mjs
```

看到 `我们的本子 · http://localhost:8787/` 就对了。它只提供 `/journal/*` 数据接口，直接打开根路径会返回 410 —— 这是正常的，页面在 5173。

**终端 2 · 业务层**

```bash
cd ai-engine
python3 -m pip install -r requirements.txt
cp .env.example .env          # 先原样复制，key 可以之后再填
python3 -m uvicorn main:app --port 8000
```

**终端 3 · 前端**

```bash
cd web
npm install
npm run dev
```

浏览器打开 **http://localhost:5173** 。

### 3. 确认跑通了

```bash
curl http://127.0.0.1:8000/api/health          # 业务层活着，会告诉你模型接没接上
curl http://127.0.0.1:8787/journal/capabilities # 存储层活着
curl http://127.0.0.1:8787/journal/kv/diary/    # 列出已有日记（注意结尾要有斜杠）
```

页面上写两行字 → 刷新 → 字还在，就说明三边都通了。

### 4. 端口和地址

| 服务 | 默认端口 | 换法 |
|---|---|---|
| 存储后端 | 8787 | `PORT=9000 node server/journal-server.mjs`，同时在 `.env` 里改 `TONGYE_API_BASE` |
| 业务层 | 8000 | 换 uvicorn 的 `--port`，同时给前端设 `AI_API` |
| 前端 | 5173 | `npm run dev -- --port 6000` |

Vite 把 `/api` 代理到 `http://127.0.0.1:8000`；业务层换端口时启动前端要带上环境变量：

```bash
AI_API=http://127.0.0.1:8010 npm run dev
```

### 常见问题

| 现象 | 多半是 | 怎么办 |
|---|---|---|
| 页面能开，但一点就报请求失败 | 存储后端（8787）没启动 | 先起终端 1 |
| 角色留言标着「演示回应」 | 没配模型 key | 见下面「接上大模型」，不配也能演示 |
| `http://127.0.0.1:5173` 打不开 | Vite 可能只监听了 IPv6 | 改用 `http://localhost:5173` |
| 8000 / 5173 提示端口被占用 | 之前的进程还在 | `lsof -nP -iTCP:8000 -sTCP:LISTEN` 找到 PID 后关掉 |
| `pip install` 特别慢 | 默认源慢 | 换镜像：`pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple` |
| `npm install` 特别慢 | 同上 | `npm install --registry=https://registry.npmmirror.com` |
| Python 报语法错 | 版本低于 3.10 | 升级 Python |
| 回信一直没来 | 业务层没在运行 | 回信由常驻 Agent 定时写，业务层关着就不会触发；下次启动会补发 |

---

## 接上大模型

两种方式，任选其一，也可以都配（页面上的配置优先）。

### 方式 A：填 `.env`（最省事）

编辑 `ai-engine/.env`，只填这一行就够：

```bash
LLM_API_KEY=你的DeepSeek_API_Key
```

默认就是 DeepSeek（`https://api.deepseek.com/v1` + `deepseek-chat`），角色回应、手账排版、角色回信共用。要换别的 OpenAI 兼容接口或给某个用途单独指定模型，才需要动 `.env.example` 里那些可选项。

**改完要重启业务层（终端 2）**，Node 后端读的是同一份配置，不会出现「角色接了模型、手账还在演示」的错位。

### 方式 B：在页面上配（推荐，可多套、可切换）

打开 **http://localhost:5173/models** ：

1. 点「＋ 加一套」，选供应商（DeepSeek / 通义千问 / Moonshot / 智谱 / OpenAI / 本地 Ollama 等预设），填名字、模型名、密钥，保存
2. 点「测一下」确认能连通 —— 连不上会把模型的原话告诉你
3. 在「用途分配」里给 **角色回应 / 手账排版 / 角色回信** 分别指定用哪一套；选「自动」就跟着默认走

密钥只存在你本机，接口返回的是打码值。配置改了立刻生效，不用重启。

### 核对接入状态

```bash
curl http://127.0.0.1:8000/api/config
```

能看到哪个功能走模型、用的什么模型；key 本身不会出现在任何接口里。

---

## 数据存在哪

**全部在本机，没有数据库，没有云端。**

```
server/journal-data/kv/        每一类数据一个文件夹，一份文档一个 JSON
├── diary / entries            你的日记正文
├── companion_replies          角色留言
├── letters                    角色写来的回信
├── scrapbook_pages            排好的手账页（含你摆过的贴纸）
├── character_memories         角色记住的事
├── model_configs              你在页面上配的模型（含明文 key）
└── ...
```

- 这个目录和 `ai-engine/.env` 都在 `.gitignore` 里，**push 到 GitHub 不会带上你的日记和密钥**
- 别人 clone 下来是一份空数据的栖伴，需要自己填 key —— 这是对的
- 备份 / 迁移：把整个 `server/journal-data/` 拷走就行
- 想彻底清空：删掉 `server/journal-data/kv/` 下的内容即可

浏览器 `localStorage` 只存界面偏好（看了哪一页、填过的城市），不存日记。

---

## 项目结构

```
QiBan/
├── web/                 Vue 3 + Vite 前端
│   └── src/
│       ├── views/       八个页面：日记 / 手账 / 历史 / 情绪 / 回信 / 模型 / 角色 / 工坊
│       ├── components/  编辑器、角色菜单、手账纸、贴纸库、侧栏
│       ├── composables/ 自动保存、全局轻提示
│       └── api/         统一接口封装
├── ai-engine/           FastAPI 业务层
│   ├── api/             路由：日记 / 角色 / 手账 / 情绪 / 回信 / 模型
│   ├── agent/           角色引擎、手账编排器、情绪轨迹、回信 Agent、模型中心
│   ├── characters/      角色配置（人格、风格、互动规则、降级短句）
│   ├── integrations/    模型客户端、存储客户端
│   └── tests/           102 项测试
└── server/              Node 零依赖 JSON KV 后端（沿用上一代「同页」的后端）
    ├── journal-server.mjs   存储 + 手账排版接口
    ├── journal-mcp.mjs      给 agent 的 MCP 工具（可选）
    ├── BACKEND.md           接口说明
    └── AGENT.md             agent 做一页的步骤和规矩
```

浏览器只访问 FastAPI 的 `/api`；FastAPI 统一管角色逻辑、模型 key 和保存规则，再通过 Node 后端读写 JSON KV。**模型 key 和存储令牌都不出现在前端。**

想把这套装进自己的 App：照 [`server/BACKEND.md`](server/BACKEND.md) 写同样的路由，或者直接用参考后端，WebView 加载它的地址。

给 agent 装工具（以 Claude Code 为例，可选）：

```bash
claude mcp add journal -e JOURNAL_URL=http://localhost:8787 -e JOURNAL_TOKEN= -- node /你的路径/QiBan/server/journal-mcp.mjs
```

---

## 测试

```bash
cd ai-engine && python3 -m pytest -q     # 后端 102 项
cd web && npm run build                  # 前端构建
```

测试会用到临时数据目录，不会碰你 `server/journal-data/` 里的真实日记。

---

## 几条规矩

页面和 agent 都守这四条：

- 原话一个字不改；不是原话的标「演示」，或者别放。
- 没有的不编：没有 GPS 不画路线，没有 EXIF 不写参数，没有天气就空着。
- 不生图：只用照片、手画感的线和贴纸库里的素材。
- 你自己打的字、摆过的贴纸，重做那一页的时候不覆盖。

---

## 素材与协议

表情、图标、胶带花色、博物馆藏品各有出处和许可，见 [NOTICE.md](NOTICE.md)。字贴、印章、小动物这些贴纸是原作者画的，演示照片是原作者自己拍的，都不在开源协议里。

本项目基于 [TangfanOVO/tongye](https://github.com/TangfanOVO/tongye) 的后端与素材发展而来，沿用其 [AGPL-3.0](LICENSE) 协议，商用可另外授权，详见 [COMMERCIAL.md](COMMERCIAL.md)：

| 你打算怎么用 | 要做什么 |
|---|---|
| 只在自己手里用 | 什么都不用做，随便改 |
| 发出去，或者放到网上给别人用 | 整个项目按 AGPL-3.0 开源 |
| 商用，但不想开源 | 去原项目 [开一个 issue](https://github.com/TangfanOVO/tongye/issues/new) 拿授权 |

让 AI 读了这个仓库的代码、版式数据或样式再改写出来的东西，一样是衍生作品，照 AGPL-3.0 办。
