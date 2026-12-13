#!/usr/bin/env node
/* 我们的本子 · 参考后端（Node 18+，零依赖）
 *
 *   JOURNAL_TOKEN=换成一串随机字 node journal-server.mjs
 *   手机打开  http://<这台机器>:8787/?token=同一串字
 *
 * 做的事：
 *   1. 存页面的数据（db）：/journal/kv/<集合>/<id>，一份一个 JSON 文件，放在 ./journal-data/kv/
 *   2. 存图（assets）：/journal/assets
 *   3. 推变化（SSE）：/journal/events，两个人、手机和 agent 改了都会推
 *   4. 页面要调的工具：/journal/tool/sync_talk、/journal/tool/get_kaomoji（转给你的 App，见 TOOL_HOOKS）
 *   5. 日记角色：GET /journal/characters、POST /journal/reply（Key 只在服务端，未配模型时用本地模板，mode=demo）
 *   6. 给 agent 读原料：/journal/sources/<YYYY-MM-DD>（照片 EXIF + 聊天 + 吃了吗 + 天气 + 书摘 + 健康 + 日记正文）
 *      和 /journal/photos/<id>/publish（把相册里的一张图放进本子，返回 url）、/journal/photos/<id>/raw（给 agent 看原图）
 *   7. 一键排版：GET /journal/capabilities、POST /journal/build（把某天日记直接做成手帐页，不用外部 agent）
 *
 * 你已经有自己的数据库和相册的话：保持这些路径和返回格式不变，把 sources / publish / TOOL_HOOKS 里读文件的地方换成你自己的就行。
 */
import http from "node:http";
import fs from "node:fs/promises";
import fss from "node:fs";
import path from "node:path";
import crypto from "node:crypto";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));

/* 零依赖读 .env：和 ai-engine 共用同一份配置，用户只填一个 LLM_API_KEY 即可。
   先项目根、再 ai-engine/.env；进程里已有的环境变量优先，不被覆盖。 */
function loadDotEnv(file) {
  try {
    for (const raw of fss.readFileSync(file, "utf8").split(/\r?\n/)) {
      const line = raw.trim();
      if (!line || line.startsWith("#")) continue;
      const eq = line.indexOf("=");
      if (eq < 1) continue;
      const key = line.slice(0, eq).trim();
      let val = line.slice(eq + 1).trim();
      if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) val = val.slice(1, -1);
      if (!(key in process.env)) process.env[key] = val;
    }
  } catch { /* 没这个文件就用进程环境变量 */ }
}
loadDotEnv(path.join(HERE, "..", ".env"));
loadDotEnv(path.join(HERE, "..", "ai-engine", ".env"));

const PORT = +(process.env.PORT || 8787);
const TOKEN = process.env.JOURNAL_TOKEN || "";
const DATA = path.resolve(process.env.JOURNAL_DATA || path.join(HERE, "journal-data"));
const PAGE = path.resolve(process.env.JOURNAL_PAGE || path.join(HERE, "..", "book", "app.html"));
/* 原料：换成你自己的。照片索引的格式见 BACKEND.md「照片索引」 */
const PHOTO_INDEX = process.env.PHOTO_INDEX || path.join(DATA, "sources", "photos.json");   // [{id,file,local:"2026-09-27 10:39",lat,lon,f,shutter,iso,focal,model,jpg}]
const PHOTO_DIR = process.env.PHOTO_DIR || path.join(DATA, "sources", "photos");           // jpg 所在目录（jpg 字段相对它）
const CHAT_FILE = process.env.CHAT_FILE || path.join(DATA, "sources", "chat.json");        // {"2026-09-27":[{w:"her",t:"09:46",p:"原话"}]}
const FOOD_FILE = process.env.FOOD_FILE || path.join(DATA, "sources", "food.json");        // 吃了吗的导出：{"2026-09-27":[{slot,shop,place,time,dishes:[{name,verdict,note}],note}]}
const BOOK_FILE = process.env.BOOK_FILE || path.join(DATA, "sources", "book.json");        // 书摘：{"2026-09-27":[{book,author,ch,quote,note,who,t}]}
const HEALTH_FILE = process.env.HEALTH_FILE || path.join(DATA, "sources", "health.json");  // 健康：{"2026-09-27":[{k,n,v,s}]}，心情经期这类私密的别放
const TALK_LOG = path.join(DATA, "talk.jsonl");
/* 日记里的 AI 角色：配置只在服务端读，前端拿不到系统提示词和 API Key */
const CHARACTERS_FILE = process.env.CHARACTERS_FILE || path.join(HERE, "characters.json");
/* 唯一必填的是 LLM_API_KEY；地址和模型都有默认值，留空即可 */
const LLM_BASE_URL = (process.env.LLM_BASE_URL || process.env.OPENAI_BASE_URL || "https://api.deepseek.com/v1").replace(/\/$/, "");
const LLM_API_KEY = process.env.LLM_API_KEY || process.env.OPENAI_API_KEY || "";
const LLM_MODEL = process.env.LLM_MODEL || process.env.OPENAI_MODEL || "deepseek-chat";
const REPLY_TIMEOUT_MS = +(process.env.REPLY_TIMEOUT_MS || 15000);
/* 一键排版：把日记做成手帐页。BUILD_MODEL 可单独指定，没配就用 LLM_MODEL */
const BUILD_MODEL = process.env.BUILD_MODEL || LLM_MODEL;
const BUILD_TIMEOUT_MS = +(process.env.BUILD_TIMEOUT_MS || 60000);
const BUILD_PROMPT_FILE = process.env.BUILD_PROMPT_FILE || path.join(HERE, "build-prompt.md");

const ok = (res, code, body, type = "application/json; charset=utf-8") => {
  res.writeHead(code, { "Content-Type": type, "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "Authorization, Content-Type", "Access-Control-Allow-Methods": "GET, PUT, POST, DELETE, OPTIONS", "Cache-Control": "no-store" });
  res.end(body == null ? "" : typeof body === "string" || Buffer.isBuffer(body) ? body : JSON.stringify(body));
};
/* 9.27 / 2026-09-27 都认，统一成 YYYY-MM-DD（跟 MCP 工具一致） */
const fullDate = d => {
  const s = String(d || ""); let m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  if (m) return `${m[1]}-${m[2].padStart(2, "0")}-${m[3].padStart(2, "0")}`;
  m = s.match(/^(\d{1,2})[.\/](\d{1,2})$/); if (!m) return s;
  const now = new Date(); let y = now.getFullYear();
  if (new Date(y, +m[1] - 1, +m[2]) > now) y -= 1;
  return `${y}-${m[1].padStart(2, "0")}-${m[2].padStart(2, "0")}`;
};
const safe = s => String(s).replace(/[^\w.\-一-鿿]/g, "_").slice(0, 120);
const kvFile = p => { const parts = p.split("/").filter(Boolean).map(safe); return path.join(DATA, "kv", ...parts) + ".json"; };
const readBody = req => new Promise((r, j) => { const c = []; req.on("data", d => c.push(d)); req.on("end", () => r(Buffer.concat(c))); req.on("error", j); });
const readJSON = async (f, d = null) => { try { return JSON.parse(await fs.readFile(f, "utf8")); } catch { return d; } };
/* 日记正文也是那天的原料；只取用户写的段落，AI 留言不进手帐 */
async function diaryLines(date) {
  const doc = await readJSON(kvFile("diary/" + date), null);
  if (!doc || !Array.isArray(doc.blocks)) return [];
  return doc.blocks.filter(b => b && b.type === "user")
    .map(b => String(b.text || "").replace(/@[^\s@]+/g, "").trim())
    .filter(Boolean);
}

/* ---------- 日记角色：配置 / 降级 / 安全 / 模型代理 ---------- */
let charCache = { at: 0, cfg: null };
async function charConfig() {
  if (charCache.cfg && Date.now() - charCache.at < 30000) return charCache.cfg;
  const cfg = await readJSON(CHARACTERS_FILE, null);
  if (!cfg || !Array.isArray(cfg.characters) || !cfg.characters.length) throw new Error("角色配置读不到：" + CHARACTERS_FILE);
  charCache = { at: Date.now(), cfg }; return cfg;
}
/* 很轻的限流：挡住误触和连点，不做用户体系 */
const rateMap = new Map();
function rateOK(key, max = 20, ms = 60000) {
  const now = Date.now(), r = rateMap.get(key) || { n: 0, at: now };
  if (now - r.at > ms) { r.n = 0; r.at = now; }
  r.n++; rateMap.set(key, r);
  if (rateMap.size > 2000) for (const [k, v] of rateMap) if (now - v.at > ms) rateMap.delete(k);
  return r.n <= max;
}
/* 没配模型时，本地按角色和关键词给一小段，保证整条流程可用（会标 mode=demo） */
function pickFallback(c, text) {
  const f = c.fallbacks || {}, t = String(text || "");
  const hit = (...ks) => ks.some(k => t.includes(k));
  let key = "default";
  if (hit("?", "？", "怎么办", "为什么", "建议", "帮我", "该怎么", "如何解决")) key = "question";
  else if (hit("跑通", "解决", "找到", "好了", "通过", "成功", "搞定", "平静下来", "头绪")) key = "progress";
  else if (hit("报错", "bug", "Bug", "BUG", "代码", "异常", "编译", "debug", "调试")) key = "bug";
  else if (hit("烦", "累", "难过", "沮丧", "焦虑", "压力", "不顺利", "糟糕", "崩溃", "烦人")) key = "negative";
  const pool = (f[key] && f[key].length ? f[key] : f.default) || ["我在这儿，先陪你把这一句放一放。"];
  return pool[Math.floor(Math.random() * pool.length)];
}
async function callLLM(cfg, c, body) {
  const sys = [
    `你叫${c.name}。${c.persona || ""}`,
    c.style ? `说话风格：${c.style}` : "",
    c.interaction ? `互动规则：${c.interaction}` : "",
    cfg.commonRules ? `共同规则：${cfg.commonRules}` : "",
    "只输出给用户的那一小段回应本身。不要加角色名、标题、引号或解释。"
  ].filter(Boolean).join("\n");
  const parts = [`用户这次主动邀请你回应的日记段落：\n${body.text}`];
  if (body.date) parts.push(`日期：${body.date}`);
  if (body.context.length) parts.push(`当天更早写下的日记（仅供参考，不要复述）：\n${body.context.join("\n")}`);
  if (body.memory.length) parts.push(`用户授权读取的历史日记片段（只允许引用这里真实出现过的事，不得编造）：\n${body.memory.join("\n")}`);
  const r = await fetch(LLM_BASE_URL + "/chat/completions", {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: "Bearer " + LLM_API_KEY },
    body: JSON.stringify({ model: LLM_MODEL, messages: [{ role: "system", content: sys }, { role: "user", content: parts.join("\n\n") }], temperature: Number(c.temperature ?? 0.8), max_tokens: 400, stream: false }),
    signal: AbortSignal.timeout(REPLY_TIMEOUT_MS)
  });
  if (!r.ok) throw new Error("模型接口返回 " + r.status + " " + (await r.text().catch(() => "")).slice(0, 160));
  const j = await r.json();
  const raw = (j && j.choices && j.choices[0] && (j.choices[0].message?.content ?? j.choices[0].text)) || "";
  const out = String(raw).trim().replace(/^["“']+/, "").replace(/["”']+$/, "").trim();
  if (!out) throw new Error("模型没有返回内容");
  return out.slice(0, +(cfg.replyLimit || 500));
}

/* ---------- 推送 ---------- */
const clients = new Set();
const push = (p, data) => { const line = `data: ${JSON.stringify({ path: p, data })}\n\n`; clients.forEach(c => c.write(line)); };
async function writeKV(p, data) {
  const f = kvFile(p); await fs.mkdir(path.dirname(f), { recursive: true });
  await fs.writeFile(f, JSON.stringify(data)); push(p, data); return { ok: 1 };
}

/* ---------- 一键排版：日记 → 手帐页 ----------
   日记正文是原料主角，模型只给一页 day/<M.D>；原话核对用现成的 checkWords，不过就喂回去重试一次。
   没配 Key（或调用失败）时用本地确定性生成一页演示页，整条链路离线也能走通。 */
let kitCache = { at: 0, kit: null };
async function buildKit() {
  if (kitCache.kit && Date.now() - kitCache.at < 60000) return kitCache.kit;
  const kit = await readJSON(path.join(HERE, "journal-kit.json"), { layouts: [], styles: [] });
  kitCache = { at: Date.now(), kit }; return kit;
}
const SHEET_STICKERS = ["seal", "tape", "shape", "handdrawn", "word", "kaomoji"];
async function buildStickers() {
  const d = await readJSON(path.join(HERE, "sticker-catalog.json"), { items: [], cats: {} });
  const pick = {};
  for (const c of SHEET_STICKERS) { const L = (d.items || []).filter(x => x.c === c).slice(0, 5); if (L.length) pick[c] = L.map(x => ({ c: x.c, k: x.k, n: x.n || x.g || "" })); }
  return pick;
}
/* 原料预加工：给模型的照片去掉大字段，只留拼页需要的；带 src 的标出来 */
function buildMaterial(src, lines) {
  const photos = (src.photos || []).slice(0, 30).map(p => {
    const o = { id: p.id, t: p.t, lat: p.lat, lon: p.lon, f: p.f, shutter: p.shutter, iso: p.iso, focal: p.focal, model: p.model };
    if (p.src) o.src = p.src;
    return o;
  });
  return { date: src.date, day: src.day, diary: lines, photos, chat: (src.chat || []).slice(0, 60), food: src.food || null,
    wx: src.wx || null, book: (src.book || []).slice(0, 8), health: (src.health || []).slice(0, 8) };
}
function extractJSON(raw) {
  let s = String(raw || "").trim();
  const fence = s.match(/```(?:json)?\s*([\s\S]*?)```/i); if (fence) s = fence[1].trim();
  const a = s.indexOf("{"), b = s.lastIndexOf("}");
  if (a < 0 || b <= a) throw new Error("模型没有返回 JSON 对象");
  try { return JSON.parse(s.slice(a, b + 1)); }
  catch (e) { try { return JSON.parse(s.slice(a, b + 1).replace(/,\s*([}\]])/g, "$1")); } catch { throw new Error("模型返回的 JSON 解析不了：" + e.message); } }
}
/* build 路径专属：prompt 要求 p1 逐句摘自日记，所以这里也逐句核一遍（通用 checkWords 不管 p1） */
function checkP1(doc, lines) {
  const p1 = String((doc && doc.text && doc.text.p1) || "");
  if (!p1) return [];
  const hay = lines.map(norm).join(""), bad = [];
  for (const part of p1.split(/[。！？!?；;\n]+/).map(s => s.trim()).filter(s => s.length > 1))
    if (!hay.includes(norm(part))) bad.push({ 哪里: "text.p1", 写的: part.slice(0, 200), 那天最像的原话: String(lines[0] || "").slice(0, 200) });
  return bad;
}
async function callBuild(modelMaterial, kit, extras, retryNote) {
  const prompt = await fs.readFile(BUILD_PROMPT_FILE, "utf8");
  const sys = [prompt,
    "\n可用版式：" + (kit.layouts || []).map(x => `${x.id}=${x.name}`).join("、"),
    "可用风格：" + (kit.styles || []).map(x => `${x.id}=${x.name}`).join("、"),
    "可用贴纸（c/k/n）：" + JSON.stringify(extras.stickers)].join("\n");
  const user = JSON.stringify(modelMaterial) + (retryNote ? "\n\n上一次生成被原话核对退回，问题如下，请照「那天最像的原话」原样重抄后重写整页 JSON：\n" + retryNote : "");
  const r = await fetch(LLM_BASE_URL + "/chat/completions", {
    method: "POST", headers: { "Content-Type": "application/json", Authorization: "Bearer " + LLM_API_KEY },
    body: JSON.stringify({ model: BUILD_MODEL, messages: [{ role: "system", content: sys }, { role: "user", content: user }], temperature: 0.5, max_tokens: 2600, stream: false, response_format: { type: "json_object" } }),
    signal: AbortSignal.timeout(BUILD_TIMEOUT_MS)
  });
  if (!r.ok) throw new Error("排版接口返回 " + r.status + " " + (await r.text().catch(() => "")).slice(0, 180));
  const j = await r.json();
  const raw = j && j.choices && j.choices[0] && (j.choices[0].message?.content ?? j.choices[0].text);
  return extractJSON(raw);
}
/* 无模型时的确定性演示页：日记原文就是 p1 / quote / chat，保证原话核对一定过 */
function demoPage(day, src, lines) {
  const title = String(lines[0] || day).split(/[。！？!?；;，,]/)[0].slice(0, 12).replace(/[、：:]$/, "") || day;
  const photos = (src.photos || []).filter(p => p.src).slice(0, 6).map((p, i) => ({ src: p.src, t: p.t,
    ...(p.lat != null ? { lat: p.lat, lon: p.lon } : {}), note: "", role: i === 0 ? "hero" : undefined }));
  const say = lines.slice(0, 6).map((p, i) => ({ w: "her", t: "", p, g: "diary", ph: 0 }));
  return { day, status: "done", by: "me", mode: "demo", title, at: (src.wx && src.wx.at) || "",
    layout: photos.length >= 4 ? "polaroid" : photos.length ? "cover" : "column", style: "qingmo",
    text: { p1: lines.join(" "), quote: lines.length ? { p: lines[0], t: "" } : undefined },
    chat: say, photos, geo: (src.geo || []).filter(g => g[1] != null), shots: (src.shots || []).slice(0, 40),
    steps: [{ a: "读这天的日记", b: `${lines.length} 段`, ok: true }, { a: "排成一页", b: "演示排版（没配模型）", ok: true }], ts: Date.now() };
}
/* 生成一页 → 原话核对 → 写回；返回 {mode, steps, bad} */
async function makeDay(date, ask) {
  const src = await sources(date);
  const k = src.day;
  let lines = src.diary.slice();
  if (!lines.length && ask && ask.text) lines = String(ask.text).split(/\n+/).map(x => x.replace(/^把这天的日记排成一页[:：]?/, "").trim()).filter(Boolean);
  const started = { a: "读这天的日记", b: `${lines.length} 段`, ok: true };
  if (!lines.length) throw new Error("这天还没有日记正文，先写几段再做成手帐");
  const steps = [started];
  await writeKV("day/" + k, { day: k, status: "making", by: "me", steps, ts: Date.now() });  // 让手机先亮「在做」
  let doc, mode, degraded;
  if (LLM_API_KEY) {
    try {
      const kit = await buildKit(), extras = { stickers: await buildStickers() };
      const material = buildMaterial(src, lines);
      let note = "";
      for (let i = 0; i < 2; i++) {
        const draft = await callBuild(material, kit, extras, note);
        const cand = { ...draft, day: k, status: "done", by: "me", ts: Date.now(), steps: steps.concat([{ a: "挑照片、挑原话、排版式", b: "", ok: true }]) };
        const bad = [...await checkWords(k, cand), ...checkP1(cand, lines)];
        if (!bad.length) { doc = cand; mode = "llm"; break; }
        note = JSON.stringify(bad).slice(0, 1800);
      }
      if (!doc) throw new Error("原话核对两次都没过，改用本地演示排版");
    } catch (e) { console.error("一键排版失败，改用本地演示排版：", e.message); degraded = e.message; }
  }
  if (!doc) { doc = demoPage(k, src, lines); mode = "demo"; }
  doc.day = k; doc.status = "done"; doc.by = doc.by || "me"; doc.ts = Date.now();
  if (degraded) doc.degraded = degraded;
  await writeKV("day/" + k, doc);
  if (ask && ask.id) await writeKV("ask/" + ask.id, { ...ask, status: "done" });
  return { day: k, mode, doc, degraded: degraded || null };
}

/* ---------- 页面要调的工具：你的 App 有就转过去 ---------- */
/* 吃了吗：设了 HAVE_YOU_EATEN_URL 就从它的 GET /api/food 读整本，按日期摊开成 FOOD_FILE 一样的结构，不用改吃了吗。
   本机跑着吃了吗就是 http://127.0.0.1:8770，放在服务器上的是它的 https://…/u/<暗号>。没设或连不上就读 FOOD_FILE。 */
const HYE_URL = (process.env.HAVE_YOU_EATEN_URL || "").replace(/\/$/, "");
const HYE_V = { good: "好吃", meh: "一般", bad: "踩雷" };
let hyeCache = { at: 0, F: null };
async function foodBook() {
  if (!HYE_URL) return readJSON(FOOD_FILE, {});
  if (hyeCache.F && Date.now() - hyeCache.at < 20000) return hyeCache.F;
  try {
    const r = await fetch(HYE_URL + "/api/food"); if (!r.ok) throw new Error("http " + r.status);
    const B = await r.json();
    const shop = new Map((B.shops || []).map(s => [s.id, s])), br = new Map((B.branches || []).map(b => [b.id, b])), dish = new Map((B.dishes || []).map(d => [d.id, d])), logs = new Map();
    for (const l of B.logs || []) { if (!logs.has(l.meal_id)) logs.set(l.meal_id, []); logs.get(l.meal_id).push(l); }
    const F = {};
    for (const m of [...(B.meals || [])].reverse()) {   // 它给的是新的在前，摊开时按先后
      const b = br.get(m.branch_id), s = b && shop.get(b.shop_id);
      const dishes = (logs.get(m.id) || []).map(l => ({ name: l.name || (dish.get(l.dish_id) || {}).name || "", verdict: HYE_V[l.verdict] || "", note: l.note || "" })).filter(d => d.name);
      (F[m.eaten_on] = F[m.eaten_on] || []).push({ slot: m.slot || "", shop: (s && s.name) || "", place: m.place || (b ? [b.area, b.label].filter(Boolean).join(" ") : ""), time: "", how: m.how || "", dishes, note: m.note || "" });
    }
    hyeCache = { at: Date.now(), F }; return F;
  } catch (e) { console.error("吃了吗连不上，先读 FOOD_FILE：", e.message); return readJSON(FOOD_FILE, {}); }
}

const TOOL_HOOKS = {
  /* 把本子里说的话写回你们的聊天。你们聊天那一边接一个 HTTP 入口的话，填 TALK_WEBHOOK */
  async sync_talk(args) {
    await fs.mkdir(DATA, { recursive: true });
    await fs.appendFile(TALK_LOG, JSON.stringify({ at: Date.now(), ...args }) + "\n");
    if (process.env.TALK_WEBHOOK) await fetch(process.env.TALK_WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(args) }).catch(() => {});
    return { written: (args.turns || []).length };
  },
  /* 「吃了吗」联动（另一个开源项目 github.com/TangfanOVO/have-you-eaten）：本子里「吃了吗」栏和 agent 读原料都走这两个钩子。
     设了 HAVE_YOU_EATEN_URL 就读吃了吗自己的数据（见下面 foodBook），没设读 FOOD_FILE。
     参考实现读 FOOD_FILE：{"2026-09-27":[{slot,shop,place,time,dishes:[{name,verdict,note}],note}]} */
  async food_days(args) { const F = await foodBook(); return { days: Object.keys(F).filter(d => (!args.from || d >= args.from) && (!args.to || d <= args.to)).map(d => ({ date: d, n: [].concat(F[d]).reduce((a, m) => a + ((m && m.dishes) || [1]).length, 0) })) }; },
  async food_day(args) { const F = await foodBook(); return { date: args.date, meals: [].concat(F[args.date] || []) }; },
  /* 颜文字库：KAOMOJI_FILE（默认 sources/kaomoji.json）。字符串数组就行；也可以直接指向 fuyue-kaomoji-drawer 的库
     （~/.fuyue-kaomoji/kaomoji.json，或它仓库里的 catalog/kaomoji.json），按分类挑。没有就是空的 */
  async get_kaomoji(args = {}) { const raw = await readJSON(process.env.KAOMOJI_FILE || path.join(DATA, "sources", "kaomoji.json"), []);
    const L = (Array.isArray(raw) ? raw : raw.items || []).map(x => typeof x === "string" ? { v: x, tags: [] } : { v: x.value || x.kaomoji || x.text || "", tags: [].concat(x.categories || x.tags || x.mood || [], x.label || []) }).filter(x => x.v);
    const tagged = L.some(x => x.tags.length), mood = String(args.mood || "");
    const pool = mood && tagged ? L.filter(x => x.tags.some(t => String(t).includes(mood))) : L.slice();   // 有分类就按心情挑，挑不到就不给，别把不相干的塞进那一栏
    for (let i = pool.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [pool[i], pool[j]] = [pool[j], pool[i]]; }
    return { kaomoji: pool.slice(0, +(args.count || args.limit) || 3).map(x => x.v) }; }
};

/* ---------- 原话核对：写进页面的原话一个字不改 ----------
   agent 写 day/<M.D> 时，chat[]、quote（或 text.quote）、正文里 <her>…</her> 包起来的，都得在那天的原话（CHAT_FILE）里
   一字不差地找得到（不算空格和引号，可以只取一段）。找到的，时间改成原话的时间；找不到的整页拒收（422），
   把最像的那句原话一起退回去，让 agent 照原文重抄。
   为什么放在后端：光靠 agent 自己记着「别改字」靠不住。实际出过：原话是「堪培拉」，页上被重打成了「堤培拉」。 */
const norm = s => String(s || "").replace(/[\s「」『』“”"']/g, "");
const similar = (a, b) => { a = norm(a); b = norm(b); if (!a || !b) return 0; const A = new Set(a); let n = 0; for (const ch of new Set(b)) if (A.has(ch)) n++; return n / Math.max(A.size, 1); };
async function checkWords(k, doc) {
  if (!doc || typeof doc !== "object") return [];
  const all = await readJSON(CHAT_FILE, {});
  const [mo, da] = String(k).split(".").map(Number);
  const keys = Object.keys(all).filter(x => +x.slice(5, 7) === mo && +x.slice(8, 10) === da).sort();
  const today = new Date().toISOString().slice(0, 10);
  const date = keys.filter(x => x <= today).pop() || keys.pop();
  const orig = (date && all[date]) || [];
  const pool = { her: orig.filter(o => o.w === "her"), me: orig.filter(o => o.w !== "her") };
  // 日记正文也算那天「她写下的原话」，手帐里可以照原句引用
  const y0 = new Date().getFullYear(), md = String(mo).padStart(2, "0") + "-" + String(da).padStart(2, "0");
  const dk = date || (md > today.slice(5) ? `${y0 - 1}-${md}` : `${y0}-${md}`);
  (await diaryLines(dk)).forEach(p => pool.her.push({ p, t: "" }));
  const find = (t, whos) => { const n = norm(t); if (!n) return null; for (const w of whos) for (const o of pool[w]) if (norm(o.p).includes(n)) return o; return null; };
  const near = (t, whos) => { let best = "", s = -1; for (const w of whos) for (const o of pool[w]) { const v = similar(t, o.p); if (v > s) { s = v; best = o.p; } } return String(best).slice(0, 200); };
  const bad = [];
  (doc.chat || []).forEach((x, i) => {
    if (!x || !x.p) return;
    const whos = x.w === "her" ? ["her"] : ["me"], o = find(x.p, whos);
    if (!o) bad.push({ 哪里: `chat[${i}]`, 写的: String(x.p).slice(0, 200), 那天最像的原话: near(x.p, whos) });
    else if (o.t) x.t = o.t;
  });
  for (const [where, q] of [["quote", doc.quote], ["text.quote", doc.text && doc.text.quote]]) {
    if (!q || !q.p) continue;
    const o = find(q.p, ["her", "me"]);
    if (!o) bad.push({ 哪里: where, 写的: String(q.p).slice(0, 200), 那天最像的原话: near(q.p, ["her", "me"]) });
    else if (o.t) q.t = o.t;
  }
  for (const [key, val] of Object.entries(doc.text || {})) {
    const s = typeof val === "string" ? val : JSON.stringify(val);
    for (const m of s.matchAll(/<her>(.+?)<\/her>/g))
      if (!find(m[1], ["her"])) bad.push({ 哪里: `text.${key} 里的 <her>`, 写的: m[1].slice(0, 200), 那天最像的原话: near(m[1], ["her"]) });
  }
  // 书摘、健康也照原样：书摘的原文要在那天的 BOOK_FILE 里找得到（可以只取一段），健康要跟那天 HEALTH_FILE 记的一样
  const pick = async file => { const A = await readJSON(file, {}); const ks = Object.keys(A).filter(x => +x.slice(5, 7) === mo && +x.slice(8, 10) === da).sort();
    const d = ks.filter(x => x <= today).pop() || ks.pop(); return (d && A[d]) || []; };
  if ((doc.book || []).length) { const L = await pick(BOOK_FILE);
    doc.book.forEach((x, i) => { if (x && x.quote && !L.some(o => norm(o.quote).includes(norm(x.quote)))) bad.push({ 哪里: `book[${i}].quote`, 写的: String(x.quote).slice(0, 200), 那天的书摘: L.map(o => String(o.quote).slice(0, 80)).slice(0, 8) }); }); }
  if ((doc.health || []).length) { const L = await pick(HEALTH_FILE);
    doc.health.forEach((x, i) => { const o = x && L.find(h => h.k === x.k); if (x && (!o || String(o.s) !== String(x.s))) bad.push({ 哪里: `health[${i}]`, 写的: x, 那天记的: o || null }); }); }
  return bad;
}

/* ---------- 给 agent 的原料 ---------- */
async function sources(date) {
  const idx = await readJSON(PHOTO_INDEX, []);
  const photos = idx.filter(p => String(p.local || "").startsWith(date)).map(p => ({ id: p.id || p.file, t: String(p.local).slice(11, 16), lat: p.lat ?? null, lon: p.lon ?? null, f: p.f ?? null, shutter: p.shutter ?? null, iso: p.iso ?? null, focal: p.focal ?? null, model: p.model ?? null, kind: p.kind || "照片", has_jpg: !!p.jpg }));
  // 本子里「交给」时传的照片：页面在缩图前从原图读的拍摄信息，跟着请求存在 ask 的 photo_meta 里（按照片地址）
  try { const dir = path.join(DATA, "kv", "ask");
    for (const f of (await fs.readdir(dir)).filter(x => x.endsWith(".json"))) { const a = await readJSON(path.join(dir, f)); if (!a || !a.photo_meta) continue;
      for (const [src, m] of Object.entries(a.photo_meta)) if (m && String(m.local || "").startsWith(date) && !photos.some(p => p.src === src))
        photos.push({ id: src, src, t: String(m.local).slice(11, 16), lat: m.lat ?? null, lon: m.lon ?? null, f: m.f ?? null, shutter: m.shutter ?? null, iso: m.iso ?? null, focal: m.focal ?? null, model: m.model ?? null, kind: "照片", has_jpg: false }); }
  } catch {}
  photos.sort((a, b) => String(a.t).localeCompare(String(b.t)));
  const chat = ((await readJSON(CHAT_FILE, {}))[date]) || [];
  const food = (await TOOL_HOOKS.food_day({ date })).meals;   // 吃了吗里那天记过的每一顿
  let wx = null;
  const g = photos.find(p => p.lat != null);
  if (g) try {   // 天气：open-meteo 历史接口，免费不用 key
    const u = `https://archive-api.open-meteo.com/v1/archive?latitude=${g.lat}&longitude=${g.lon}&start_date=${date}&end_date=${date}&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max&timezone=auto`;
    const d = await (await fetch(u)).json(); const D = d.daily;
    wx = { code: D.weather_code[0], hi: D.temperature_2m_max[0], lo: D.temperature_2m_min[0], mm: D.precipitation_sum[0], wind: D.wind_speed_10m_max[0], src: "open-meteo" };
  } catch {}
  return { date, day: `${+date.slice(5, 7)}.${+date.slice(8, 10)}`, photos, geo: photos.filter(p => p.lat != null).map(p => [p.t, p.lat, p.lon, p.id]), shots: photos.map(p => p.t), chat, food, wx,
    diary: await diaryLines(date),
    book: ((await readJSON(BOOK_FILE, {}))[date]) || [], health: ((await readJSON(HEALTH_FILE, {}))[date]) || [] };
}
async function publishPhoto(id) {
  const idx = await readJSON(PHOTO_INDEX, []);
  const p = idx.find(x => (x.id || x.file) === id);
  if (!p || !p.jpg) return null;
  const buf = await fs.readFile(path.join(PHOTO_DIR, p.jpg));
  return saveAsset(buf, "image/jpeg");
}
async function saveAsset(buf, type) {
  const ext = /png/.test(type) ? "png" : /webp/.test(type) ? "webp" : /gif/.test(type) ? "gif" : "jpg";
  const id = crypto.createHash("sha1").update(buf).digest("hex").slice(0, 20) + "." + ext;
  await fs.mkdir(path.join(DATA, "assets"), { recursive: true });
  await fs.writeFile(path.join(DATA, "assets", id), buf);
  return { id, url: `/journal/assets/${id}` };
}

/* ---------- 路由 ---------- */
http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url, "http://x");
    if (req.method === "OPTIONS") return ok(res, 204);
    if (u.pathname === "/" || u.pathname === "/index.html") {           // 页面本身：把 API 地址填进去
      let html;
      try { html = await fs.readFile(PAGE, "utf8"); }
      catch { return ok(res, 410, { error: "旧「同页」页面已随 book/ 一起移除；栖伴请访问 web/ 开发服务器（默认 5173）。本服务只保留 /journal/* 数据接口。" }); }
      html = html.replace('<meta name="journal-api" content="">', `<meta name="journal-api" content="/journal">`);
      return ok(res, 200, html, "text/html; charset=utf-8");
    }
    if (!u.pathname.startsWith("/journal/")) return ok(res, 404, { error: "not found" });
    const tk = (req.headers.authorization || "").replace(/^Bearer\s+/, "") || u.searchParams.get("token") || "";
    const isAsset = u.pathname.startsWith("/journal/assets/") && req.method === "GET";
    if (TOKEN && tk !== TOKEN && !isAsset) return ok(res, 401, { error: "token" });
    const rest = decodeURIComponent(u.pathname.slice("/journal/".length));

    if (rest === "events") {
      res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-store", Connection: "keep-alive", "Access-Control-Allow-Origin": "*" });
      res.write(": hi\n\n"); clients.add(res); const t = setInterval(() => res.write(": ping\n\n"), 25000);
      req.on("close", () => { clients.delete(res); clearInterval(t); }); return;
    }
    /* 日记 mode：角色清单（公开字段，不给系统提示词） */
    if (rest === "characters" && req.method === "GET") {
      const cfg = await charConfig();
      return ok(res, 200, { characters: cfg.characters.map(c => ({ id: c.id, name: c.name, avatar: c.avatar, color: c.color, intro: c.intro, tag: c.tag, style: c.style, memory: !!(c.memory && c.memory.enabled) })) });
    }
    /* 日记 mode：被 @ 邀请后生成一次回应。只在服务端碰模型，前端拿不到 Key */
    if (rest === "reply" && req.method === "POST") {
      if (!rateOK(tk || req.socket.remoteAddress || "anon")) return ok(res, 429, { error: "邀请太频繁了，歇一会儿再试" });
      const b = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      const cfg = await charConfig();
      const c = cfg.characters.find(x => x.id === b.characterId);
      if (!c) return ok(res, 404, { error: "角色不存在" });
      const text = String(b.text || "").trim().slice(0, 2000);
      if (!text) return ok(res, 400, { error: "还没有写下要回应的段落" });
      const clean = arr => (Array.isArray(arr) ? arr : []).map(x => String(x == null ? "" : x).slice(0, 500)).filter(Boolean).slice(0, 12);
      const payload = { text, date: String(b.date || "").slice(0, 10), context: clean(b.context), memory: clean(b.memory) };
      let reply, mode, degraded;
      if ((cfg.safety.keywords || []).some(k => text.includes(k))) { reply = cfg.safety.reply; mode = "safety"; }
      else if (LLM_API_KEY) {
        try { reply = await callLLM(cfg, c, payload); mode = "llm"; }
        catch (e) { console.error("日记角色回应失败，改用本地模板：", e.message); reply = pickFallback(c, text); mode = "demo"; degraded = e.message; }
      } else { reply = pickFallback(c, text); mode = "demo"; }
      return ok(res, 200, { text: reply, mode, character: { id: c.id, name: c.name, avatar: c.avatar, color: c.color }, ...(degraded ? { degraded } : {}) });
    }
    /* 一键排版：把某天的日记做成手帐页，写进 day/<日期>，页面收到 SSE 自动出「做好了」 */
    if (rest === "build" && req.method === "POST") {
      if (!rateOK("build:" + (tk || req.socket.remoteAddress || "anon"), 6, 60000)) return ok(res, 429, { error: "排版太频繁了，歇一会儿再试" });
      const b = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      const date = fullDate(b.date);
      if (!/^\d{4}-\d{2}-\d{2}$/.test(date)) return ok(res, 400, { error: "要一个 YYYY-MM-DD 的日期" });
      const askId = String(b.askId || "").slice(0, 80);
      const ask = askId ? await readJSON(kvFile("ask/" + askId), null) : null;
      const r = await makeDay(date, ask);
      return ok(res, 200, { ok: 1, day: r.day, mode: r.mode, title: r.doc.title || "", sub: r.doc.sub || "",
        photos: (r.doc.photos || []).length, degraded: r.degraded, steps: r.doc.steps });
    }
    /* 前端探测：后端能不能一键排版、走的是真模型还是演示 */
    if (rest === "capabilities" && req.method === "GET")
      return ok(res, 200, { build: true, mode: LLM_API_KEY ? "llm" : "demo", llmModel: BUILD_MODEL });
    if (rest.startsWith("kv/")) {
      const p = rest.slice(3);
      if (p.endsWith("/")) {                                            // 列一个集合
        const dir = path.join(DATA, "kv", ...p.split("/").filter(Boolean).map(safe));
        let files = []; try { files = (await fs.readdir(dir)).filter(f => f.endsWith(".json")); } catch {}
        const rows = await Promise.all(files.map(async f => ({ id: f.slice(0, -5), data: await readJSON(path.join(dir, f)) })));
        return ok(res, 200, rows);
      }
      const f = kvFile(p);
      if (req.method === "GET") { const d = await readJSON(f); return d == null ? ok(res, 404, { error: "none" }) : ok(res, 200, d); }
      if (req.method === "PUT") { const d = JSON.parse((await readBody(req)).toString("utf8") || "null");
        if (p.startsWith("day/")) { const bad = await checkWords(p.slice(4), d);   // 原话核对，见上面 checkWords
          if (bad.length) return ok(res, 422, { error: "有几句不是那天的原话，这一页没写进去。原话一个字不改：照「那天最像的原话」原样抄（可以只取其中一段），对不上的就别放。改好再写一次。", 对不上的: bad }); }
        await fs.mkdir(path.dirname(f), { recursive: true }); await fs.writeFile(f, JSON.stringify(d)); push(p, d); return ok(res, 200, { ok: 1 }); }
      if (req.method === "DELETE") { await fs.rm(f, { force: true }); push(p, null); return ok(res, 200, { ok: 1 }); }
    }
    if (rest === "assets" && req.method === "POST") return ok(res, 200, await saveAsset(await readBody(req), req.headers["content-type"] || ""));
    if (rest.startsWith("assets/")) {
      const f = path.join(DATA, "assets", safe(rest.slice(7)));
      if (req.method === "DELETE") { await fs.rm(f, { force: true }); return ok(res, 200, { ok: 1 }); }
      if (!fss.existsSync(f)) return ok(res, 404, { error: "none" });
      const type = f.endsWith(".png") ? "image/png" : f.endsWith(".webp") ? "image/webp" : f.endsWith(".gif") ? "image/gif" : "image/jpeg";
      res.writeHead(200, { "Content-Type": type, "Cache-Control": "public, max-age=31536000, immutable", "Access-Control-Allow-Origin": "*" }); return fss.createReadStream(f).pipe(res);
    }
    if (rest.startsWith("tool/") && req.method === "POST") {
      const name = rest.slice(5); const body = JSON.parse((await readBody(req)).toString("utf8") || "{}");
      if (!TOOL_HOOKS[name]) return ok(res, 404, { error: "tool not here: " + name });
      return ok(res, 200, await TOOL_HOOKS[name](body.args || {}));
    }
    if (rest.startsWith("sources/")) return ok(res, 200, await sources(rest.slice(8)));
    const raw = rest.match(/^photos\/(.+)\/raw$/);   // 给 agent 看一眼相册里的原图，不放进本子
    if (raw && req.method === "GET") { const idx = await readJSON(PHOTO_INDEX, []); const p = idx.find(x => (x.id || x.file) === raw[1]);
      if (!p || !p.jpg) return ok(res, 404, { error: "no jpg for this photo" });
      res.writeHead(200, { "Content-Type": "image/jpeg", "Cache-Control": "no-store" }); return fss.createReadStream(path.join(PHOTO_DIR, p.jpg)).pipe(res); }
    const m = rest.match(/^photos\/(.+)\/publish$/);
    if (m && req.method === "POST") { const a = await publishPhoto(m[1]); return a ? ok(res, 200, a) : ok(res, 404, { error: "no jpg for this photo" }); }
    return ok(res, 404, { error: "not found" });
  } catch (e) { console.error(e); ok(res, 500, { error: String(e && e.message || e) }); }
}).listen(PORT, () => console.log(`我们的本子 · http://localhost:${PORT}/${TOKEN ? "?token=…" : ""}  数据在 ${DATA}`));
