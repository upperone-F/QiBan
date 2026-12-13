// 贴纸矢量定义直接搬自旧 tongye 的 book/app.html（同一套画法），颜色走 CSS 变量。
// 胶带 / 花边 / 颜文字 / 表情贴体积大，放在 stickers-extra.js 和 stickers-emoji.js 里按需加载。
const MONO='font-family="IBM Plex Mono,monospace"',SERIF='font-family="Noto Serif SC,serif"';
let _u=0;const uid=()=>"u"+(++_u)+Math.random().toString(36).slice(2,6);
const HAND='font-family="Long Cang,Kaiti SC,STKaiti,cursive"';
const T=(x,y,t,sz,fill,font,anchor="middle",extra="")=>`<text x="${x}" y="${y}" text-anchor="${anchor}" ${font||SERIF} font-size="${sz}" fill="${fill}" ${extra}>${t}</text>`;
const tw=t=>[...String(t)].reduce((a,c)=>a+(c.charCodeAt(0)<256?.6:1),0);
const esc=t=>String(t).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
function stampCells(t){t=String(t||"").trim()||"批";const ch=[...t];if(/^[\x20-\x7e]+$/.test(t)||ch.length>4)return {wide:1,cells:[t]};
 if(ch.length===1)return {cells:[ch[0],"批"]};if(ch.length===2)return {g2:1,cells:[ch[0],ch[1],"批","准"]};if(ch.length===3)return {g2:1,cells:[...ch,"批"]};return {g2:1,cells:ch}}
function stampSVG(t){const c=stampCells(t);
 if(c.wide){const w=Math.round(Math.max(54,24+tw(c.cells[0])*10.5));return {w,svg:`<svg viewBox="0 0 ${w} 36"><rect x="1" y="1" width="${w-2}" height="34" rx="3" fill="var(--pen)"/><rect x="4" y="4" width="${w-8}" height="28" rx="1.5" fill="none" stroke="var(--paper)" stroke-width=".9"/>${T(w/2,23.5,esc(c.cells[0]),14,"var(--paper)",MONO,"middle",'font-weight="700" letter-spacing="1"')}</svg>`}}
 const body=c.g2?c.cells.map((x,i)=>T(i%2?34:16,i<2?23:41,esc(x),14,"var(--paper)",SERIF,"middle",'font-weight="600"')).join(""):T(25,23,esc(c.cells[0]),16,"var(--paper)",SERIF,"middle",'font-weight="600"')+T(25,42,esc(c.cells[1]),16,"var(--paper)",SERIF,"middle",'font-weight="600"');
 return {w:50,svg:`<svg viewBox="0 0 50 50"><rect x="1" y="1" width="48" height="48" rx="3" fill="var(--pen)"/><rect x="4" y="4" width="42" height="42" rx="1.5" fill="none" stroke="var(--paper)" stroke-width=".9"/>${body}</svg>`}}
const LIB={
 word:{name:"字贴",items:{
  jinri:{n:"今日份",edit:1,def:"今日份",gen:t=>{const w=Math.round(26+tw(t)*14);return {w,svg:`<svg viewBox="0 0 ${w} 34"><rect x="1.5" y="1.5" width="${w-3}" height="31" rx="15.5" fill="var(--paper)" stroke="var(--ink)" stroke-width="1.3" stroke-dasharray="3 2.4"/>${T(w/2,22.5,esc(t),14,"var(--ink)")}</svg>`}}},
  haochi:{n:"对话框",edit:1,def:"好吃！",gen:t=>{const w=Math.round(30+tw(t)*17);return {w,svg:`<svg viewBox="0 0 ${w} 58"><path d="M8,6h${w-16}a6,6 0 0 1 6,6v24a6,6 0 0 1-6,6H34l-14,12 3-12H8a6,6 0 0 1-6-6V12a6,6 0 0 1 6-6z" fill="var(--paper)" stroke="var(--ink)" stroke-width="1.4" stroke-linejoin="round"/>${T(w/2,31,esc(t),17,"var(--pen)",HAND)}</svg>`}}},
  xiangni:{n:"爱心字",edit:1,def:"喜欢",gen:t=>{const fs=Math.min(16,46/Math.max(1,tw(t)));return {w:70,svg:`<svg viewBox="0 0 70 62"><path d="M35,58C14,44 3,33 3,19A15,15 0 0 1 35,12A15,15 0 0 1 67,19C67,33 56,44 35,58z" fill="var(--pen-soft)" stroke="var(--pen)" stroke-width="1.6"/>${T(35,34,esc(t),fs.toFixed(1),"var(--pen)",HAND)}</svg>`}}},
  first:{n:"飘带",edit:1,def:"第一次",gen:t=>{const w=Math.round(52+tw(t)*15);return {w,svg:`<svg viewBox="0 0 ${w} 40"><path d="M1,12h14v22H1l6-11z M${w-1},12H${w-15}v22h14l-6-11z" fill="var(--ink2)"/><path d="M12,6h${w-24}v24H12z" fill="var(--pen)"/><path d="M12,30l4,6v-6zM${w-12},30l-4,6v-6z" fill="var(--ink)"/>${T(w/2,23,esc(t),13,"var(--paper)",SERIF,"middle",'letter-spacing="2"')}</svg>`}}},
  tag:{n:"行李牌",edit:1,def:"SEP · 26",gen:t=>{const w=Math.round(Math.max(86,40+tw(t)*10));return {w,svg:`<svg viewBox="0 0 ${w} 44"><path d="M18,2h${w-22}a3,3 0 0 1 3,3v34a3,3 0 0 1-3,3H18L2,22z" fill="var(--chip)" stroke="var(--ink)" stroke-width="1.2"/><circle cx="16" cy="22" r="3.2" fill="var(--paper)" stroke="var(--ink)"/>${T((w+20)/2,18,"BAGGAGE · 行李",7,"var(--mute)",MONO)}${T((w+20)/2,33,esc(t),12,"var(--ink)",MONO)}</svg>`}}},
  daoci:{n:"框框字",edit:1,def:"到此一游",gen:t=>{const w=Math.round(24+tw(t)*16);return {w,svg:`<svg viewBox="0 0 ${w} 40"><rect x="2" y="2" width="${w-4}" height="36" fill="none" stroke="var(--pen)" stroke-width="2"/><rect x="6" y="6" width="${w-12}" height="28" fill="none" stroke="var(--pen)" stroke-width=".8"/>${T(w/2,26,esc(t),15,"var(--pen)",SERIF,"middle",'font-weight="600" letter-spacing="1"')}</svg>`}}},
  yun:{n:"波浪字",edit:1,def:"晕船了",gen:t=>{const w=Math.round(30+tw(t)*21);let p=`M8,32`;for(let x=8;x<w-12;x+=12)p+=" q6,-6 12,0";return {w,svg:`<svg viewBox="0 0 ${w} 40">${T(w/2,22,esc(t),19,"var(--ink)",HAND)}<path d="${p}" fill="none" stroke="var(--pen)" stroke-width="1.6" stroke-linecap="round"/></svg>`}}},
  label:{n:"标签条",edit:1,def:"Day 2",gen:t=>{const w=Math.round(36+tw(t)*13);return {w,svg:`<svg viewBox="0 0 ${w} 30"><path d="M0,3h${w-10}l10,12-10,12H0z" fill="var(--ink)"/><circle cx="${w-14}" cy="15" r="2.4" fill="var(--paper)"/>${T((w-12)/2,20,esc(t),12,"var(--paper)",MONO,"middle",'letter-spacing="1"')}</svg>`}}},
  scrap:{n:"小纸条",edit:1,def:"OMG",gen:t=>{const w=Math.round(30+tw(t)*18);return {w,svg:`<svg viewBox="0 0 ${w} 40"><path d="M2,6l${(w-4)/4},-3 ${(w-4)/4},2 ${(w-4)/4},-2 ${(w-4)/4},3v28l-${(w-4)/3},3 -${(w-4)/3},-2 -${(w-4)/3},2z" fill="var(--paper)" stroke="var(--line)"/>${T(w/2,26,esc(t),18,"var(--ink)",HAND)}</svg>`}}},
  circ:{n:"圆圈字",edit:1,def:"开心",gen:t=>{const fs=Math.min(15,40/Math.max(1,tw(t)));return {w:58,svg:`<svg viewBox="0 0 58 58"><circle cx="29" cy="29" r="26" fill="var(--pen)"/><circle cx="29" cy="29" r="21.5" fill="none" stroke="var(--paper)" stroke-width=".9" stroke-dasharray="2 2"/>${T(29,34,esc(t),fs.toFixed(1),"var(--paper)",SERIF,"middle",'font-weight="600"')}</svg>`}}}
 }},
 shape:{name:"形状",items:{
  star:{w:46,n:"星星",make:()=>`<svg viewBox="0 0 46 46"><path d="M23,3l5.6,13.4 14.4,1.2-11,9.4 3.4,14.1L23,33.6 10.6,41.1 14,27 3,17.6l14.4-1.2z" fill="var(--pen-soft)" stroke="var(--pen)" stroke-width="1.6" stroke-linejoin="round"/></svg>`},
  heart:{w:40,n:"爱心",make:()=>`<svg viewBox="0 0 40 36"><path d="M20,34C8,26 2,19 2,11A9,9 0 0 1 20,7A9,9 0 0 1 38,11C38,19 32,26 20,34z" fill="var(--pen)"/></svg>`},
  spark:{w:38,n:"闪闪",make:()=>`<svg viewBox="0 0 38 38"><path d="M19,2C20,14 24,18 36,19C24,20 20,24 19,36C18,24 14,20 2,19C14,18 18,14 19,2z" fill="var(--ink)"/></svg>`},
  arrow:{w:80,n:"箭头",make:()=>`<svg viewBox="0 0 80 40" fill="none" stroke="var(--pen)" stroke-width="1.8" stroke-linecap="round"><path d="M4,32C20,4 46,4 70,22"/><path d="M60,24l10-2-4-9"/></svg>`},
  circle:{w:120,n:"圈起来",make:()=>`<svg viewBox="0 0 120 54" fill="none" stroke="var(--pen)" stroke-width="1.8" stroke-linecap="round"><path d="M70,6C30,2 4,14 6,30C8,48 70,52 102,40C122,32 116,10 84,6C70,4 50,6 40,9"/></svg>`},
  check:{w:40,n:"打勾",make:()=>`<svg viewBox="0 0 40 40"><rect x="2" y="6" width="30" height="30" rx="3" fill="var(--paper)" stroke="var(--ink)" stroke-width="1.4"/><path d="M8,20l8,9L38,2" fill="none" stroke="var(--pen)" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg>`},
  burst:{w:56,n:"！",make:()=>{const p=[];for(let i=0;i<24;i++){const a=i*Math.PI/12,r=i%2?17:26;p.push(`${(28+Math.cos(a)*r).toFixed(1)},${(28+Math.sin(a)*r).toFixed(1)}`)}return `<svg viewBox="0 0 56 56"><polygon points="${p.join(" ")}" fill="var(--paper)" stroke="var(--ink)" stroke-width="1.3"/>${T(28,36,"！",22,"var(--pen)",SERIF,"middle",'font-weight="700"')}</svg>`}}
 }},
 stamp:{name:"印章",items:{
  han:{n:"幡的章",edit:1,who:"her",def:"幡",gen:t=>stampSVG(t)},
  feng:{n:"枫的章",edit:1,who:"me",def:"枫",gen:t=>stampSVG(t)},
  yiyue:{n:"圆章",edit:1,def:"已阅",gen:t=>{const fs=Math.min(15,34/Math.max(1,tw(t)));return {w:56,svg:`<svg viewBox="0 0 56 56"><circle cx="28" cy="28" r="25" fill="none" stroke="var(--pen)" stroke-width="2.2"/><circle cx="28" cy="28" r="20" fill="none" stroke="var(--pen)" stroke-width=".8"/>${T(28,33,esc(t),fs.toFixed(1),"var(--pen)",SERIF,"middle",'font-weight="600"')}</svg>`}}},
  ok:{n:"方章",edit:1,def:"OK!",gen:t=>{const w=Math.round(26+tw(t)*15);return {w,svg:`<svg viewBox="0 0 ${w} 36"><rect x="2" y="2" width="${w-4}" height="32" rx="5" fill="none" stroke="var(--pen)" stroke-width="2.2"/>${T(w/2,25,esc(t),17,"var(--pen)",MONO,"middle",'font-weight="700" letter-spacing="1"')}</svg>`}}},
  date:{n:"日期戳",edit:1,def:"2026·09·26",gen:t=>{const w=Math.round(Math.max(70,26+tw(t)*10));return {w,svg:`<svg viewBox="0 0 ${w} 40"><ellipse cx="${w/2}" cy="20" rx="${w/2-2}" ry="18" fill="none" stroke="var(--pen)" stroke-width="1.8"/><line x1="10" x2="${w-10}" y1="12" y2="12" stroke="var(--pen)" stroke-width=".8"/><line x1="10" x2="${w-10}" y1="28" y2="28" stroke="var(--pen)" stroke-width=".8"/>${T(w/2,24.5,esc(t),11,"var(--pen)",MONO,"middle",'font-weight="500"')}</svg>`}}},
  sunny:{w:60,n:"好天气",make:()=>`<svg viewBox="0 0 60 60"><circle cx="30" cy="30" r="27" fill="none" stroke="var(--pen)" stroke-width="2"/><circle cx="30" cy="24" r="7" fill="none" stroke="var(--pen)" stroke-width="1.6"/>${[0,60,120,180,240,300].map(a=>`<path d="M30,13v-4" transform="rotate(${a} 30 24)" stroke="var(--pen)" stroke-width="1.6" stroke-linecap="round"/>`).join("")}${T(30,47,"好天气",10,"var(--pen)",SERIF,"middle",'font-weight="600"')}</svg>`},
  post:{n:"邮戳",edit:1,def:"SYDNEY",gen:t=>{const id=uid();return {w:78,svg:`<svg viewBox="0 0 78 60"><defs><path id="${id}" d="M8,30a22,22 0 0 1 44,0"/></defs><circle cx="30" cy="30" r="26" fill="none" stroke="var(--pen)" stroke-width="1.6"/><text font-family="IBM Plex Mono,monospace" font-size="8" fill="var(--pen)" letter-spacing="1"><textPath href="#${id}" startOffset="50%" text-anchor="middle">${esc(t)}</textPath></text>${T(30,38,"2026",10,"var(--pen)",MONO)}${[0,1,2,3].map(i=>`<path d="M52,${18+i*8}q4,-3 8,0t8,0 8,0" fill="none" stroke="var(--pen)" stroke-width="1"/>`).join("")}</svg>`}}}
 }},
 pet:{name:"小动物",items:{
  sheep:{w:70,n:"小羊",make:()=>`<svg viewBox="0 0 70 54" stroke="var(--ink)" stroke-width="1.4" stroke-linecap="round"><path d="M18,40v10M26,41v9M42,41v9M50,40v10" fill="none"/><path d="M14,26a8,8 0 0 1 8-12 9,9 0 0 1 15-4 9,9 0 0 1 14 4 8,8 0 0 1 6 13 7,7 0 0 1-6 12 9,9 0 0 1-13 3 9,9 0 0 1-14 0 7,7 0 0 1-10-16z" fill="var(--paper)"/><ellipse cx="60" cy="24" rx="7" ry="9" fill="var(--ink)" stroke="none"/><circle cx="62" cy="22" r="1.2" fill="var(--paper)" stroke="none"/><path d="M55,17q-4-1-5 3" fill="none"/></svg>`},
  sealion:{w:84,n:"海狮",make:()=>`<svg viewBox="0 0 84 52" stroke="var(--ink)" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M6,44C14,40 30,40 42,34C52,29 54,16 60,10C64,6 72,6 74,11C76,16 72,20 68,22C64,26 64,34 66,44C60,48 52,46 50,40C40,46 20,50 6,44z" fill="var(--ink2)"/><path d="M50,40l-6,8 10-2" fill="var(--ink2)"/><circle cx="68" cy="12" r="1.3" fill="var(--paper)" stroke="none"/><path d="M74,14l8-1M74,16l7 2" fill="none" stroke-width=".8"/></svg>`},
  penguin:{w:46,n:"小企鹅",make:()=>`<svg viewBox="0 0 46 60"><ellipse cx="23" cy="34" rx="16" ry="22" fill="var(--ink)"/><ellipse cx="23" cy="38" rx="10" ry="16" fill="var(--paper)"/><circle cx="18" cy="20" r="1.8" fill="var(--paper)"/><circle cx="28" cy="20" r="1.8" fill="var(--paper)"/><path d="M20,25l3,4 3-4z" fill="var(--pen)"/><path d="M14,56h7M25,56h7" stroke="var(--pen)" stroke-width="2.4" stroke-linecap="round"/></svg>`},
  capy:{w:76,n:"卡皮巴拉",make:()=>`<svg viewBox="0 0 76 50" stroke="var(--ink)" stroke-width="1.4" stroke-linejoin="round"><path d="M10,40C6,30 10,18 24,16H52C60,14 70,16 72,24C74,30 70,34 64,34V44M18,40v6M30,42v4M54,42v4" fill="#B9926A" stroke-linecap="round"/><path d="M10,40h56" fill="none"/><circle cx="60" cy="22" r="1.4" fill="var(--ink)" stroke="none"/><path d="M52,15l2-5 4 4" fill="#B9926A"/><path d="M68,28h3" fill="none"/></svg>`},
  coot:{w:56,n:"骨顶鸡",make:()=>`<svg viewBox="0 0 56 50"><path d="M6,34C6,22 16,16 28,18C34,10 44,10 46,18C48,24 44,28 40,30C40,40 30,44 18,42C10,42 6,38 6,34z" fill="var(--ink)"/><path d="M46,16l8,3-8 2z" fill="var(--paper)" stroke="var(--ink)" stroke-width=".8"/><ellipse cx="44" cy="14" rx="2.6" ry="3" fill="var(--paper)"/><circle cx="40" cy="18" r="1.3" fill="var(--pen)"/><path d="M4,44q10-4 20 0t20 0" fill="none" stroke="var(--pen)" stroke-width="1.2" opacity=".7"/></svg>`},
  panda:{w:58,n:"花花",make:()=>`<svg viewBox="0 0 58 54"><circle cx="13" cy="12" r="8" fill="var(--ink)"/><circle cx="45" cy="12" r="8" fill="var(--ink)"/><ellipse cx="29" cy="30" rx="24" ry="21" fill="var(--paper)" stroke="var(--ink)" stroke-width="1.4"/><ellipse cx="20" cy="28" rx="5" ry="6.5" transform="rotate(-20 20 28)" fill="var(--ink)"/><ellipse cx="38" cy="28" rx="5" ry="6.5" transform="rotate(20 38 28)" fill="var(--ink)"/><circle cx="21" cy="27" r="1.5" fill="var(--paper)"/><circle cx="37" cy="27" r="1.5" fill="var(--paper)"/><ellipse cx="29" cy="37" rx="3" ry="2" fill="var(--ink)"/><path d="M26,41q3 3 6 0" fill="none" stroke="var(--ink)" stroke-width="1.2" stroke-linecap="round"/><circle cx="13" cy="38" r="3" fill="var(--pen-soft)"/><circle cx="45" cy="38" r="3" fill="var(--pen-soft)"/></svg>`}
 }},
 memo:{name:"便签",items:{
  yellow:{w:118,n:"黄便签",html:true,def:"写点什么…"},
  lined:{w:130,n:"横线纸",html:true,def:"今天…"},
  grid:{w:110,n:"方格纸",html:true,def:"记一下"},
  pink:{w:112,n:"粉便签",html:true,def:"嘿嘿"},
  blue:{w:112,n:"蓝便签",html:true,def:"记得…"},
  mint:{w:112,n:"薄荷便签",html:true,def:"今天很好"},
  washi:{w:124,n:"胶带便签",html:true,def:"贴一句"},
  kraft:{w:136,n:"牛皮吊牌",html:true,def:"送给你"},
  index:{w:150,n:"索引卡",html:true,def:"TODAY"},
  ring:{w:140,n:"活页纸",html:true,def:"碎碎念…"},
  fold:{w:120,n:"折角纸",html:true,def:"偷偷说"},
  cloud:{w:130,n:"云朵",html:true,def:"好天气"},
  ticket:{w:150,n:"入场券",html:true,def:"入场券"},
  tear:{w:120,n:"撕页点阵",html:true,def:"灵感"},
  env:{w:130,n:"小信封",html:true,def:"给你"},
  todo:{w:130,n:"清单",html:true,def:"☐ 吃饭 ☐ 睡觉"},
  date:{w:130,n:"日期卡",html:true,def:"今天…"},
  black:{w:110,n:"黑卡",html:true,def:"晚安"}
 }}
};

// 胶带 / 花边 / 颜文字 / 表情贴：素材包按需加载后再登记进来
let EXTRA = null
let EMOJI = null
export function setExtra(mod) { EXTRA = mod }
export function setEmoji(mod) { EMOJI = mod }
export function hasExtra() { return !!EXTRA }
export function hasEmoji() { return !!EMOJI }

// 纸面上已经有的贴纸需要哪几包素材，先补齐再画（否则刷新后胶带/颜文字会消失）
export async function ensureFor(list) {
  const cats = new Set((list || []).map((s) => s && s.c))
  if ((cats.has('tape') || cats.has('line') || cats.has('kao')) && !EXTRA) {
    setExtra(await import('./stickers-extra'))
  }
  if (cats.has('emoji') && !EMOJI) {
    setEmoji(await import('./stickers-emoji'))
  }
}

const escHtml = (t) => esc(String(t == null ? '' : t))

// 便签是 HTML 块：站内只读，改字走选中后的输入框
function memoHtml(k, text) {
  const label = text || ({ yellow: '写点什么…', kraft: '送给你', ticket: '入场券', cloud: '好天气', index: 'TODAY', todo: '清单' })[k] || '便签'
  return `<div class="sp-memo m-${escHtml(k)}"><span>${escHtml(label)}</span></div>`
}

// s = {c, k, t, ci, st}；返回 {w, svg} 或 {w, html}，画不出来就返回 null
export function renderSticker(s) {
  if (!s || !s.c) return null
  if (s.c === 'tape') return EXTRA ? EXTRA.renderTape(s) : null
  if (s.c === 'line') return EXTRA ? EXTRA.renderLine(s) : null
  if (s.c === 'kao') return EXTRA ? EXTRA.renderKao(s) : null
  if (s.c === 'emoji') return EMOJI ? EMOJI.renderEmoji(s) : null
  const cat = LIB[s.c]
  const item = cat && cat.items && cat.items[s.k]
  if (!item) return null
  const text = s.t || item.def || ''
  if (item.html) return { w: item.w || 120, html: memoHtml(s.k, text) }
  if (typeof item.gen === 'function') {
    const out = item.gen(text)
    return out && out.svg ? { w: out.w || item.w || 60, svg: out.svg } : null
  }
  if (typeof item.make === 'function') return { w: item.w || 60, svg: item.make() }
  return null
}

// 这张贴纸能不能改字
export function canEditText(s) {
  if (!s) return false
  if (s.c === 'kao' || s.c === 'memo') return true
  const item = LIB[s.c]?.items?.[s.k]
  return !!(item && item.edit)
}

// 素材库：静态类别直接列，动态类别等素材包加载完再列
export function baseCatalog() {
  return Object.entries(LIB).map(([id, cat]) => ({
    id,
    name: cat.name,
    items: Object.entries(cat.items).filter(([, it]) => !it.hide)
      .map(([k, it]) => ({ c: id, k, n: it.n, edit: !!it.edit })),
  }))
}

export function extraCatalog() {
  if (!EXTRA) return []
  return [
    { id: 'tape', name: '胶带', colors: EXTRA.TAPE_COLORS.map((c) => c[1]),
      items: EXTRA.TAPE_KEYS.map((k) => ({ c: 'tape', k, n: '胶带' })) },
    { id: 'line', name: '花边', colors: EXTRA.LINE_COLORS.map((c) => c[1]),
      items: EXTRA.LINE_KEYS.map((k) => ({ c: 'line', k, n: EXTRA.LINE_NAMES[k] || k })) },
    { id: 'kao', name: '颜文字',
      items: Object.values(EXTRA.KAO_GROUPS).flat().map((t) => ({ c: 'kao', k: '', t, n: t })) },
  ]
}

export function emojiCatalog() {
  if (!EMOJI) return []
  return Object.entries(EMOJI.EMOJI_GROUPS).map(([name, keys]) => ({
    id: 'emoji', name, items: keys.map((k) => ({ c: 'emoji', k, n: k })),
  }))
}

export const STICKER_CATS = ['shape', 'word', 'stamp', 'pet', 'memo']
