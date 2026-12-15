<script setup>
import { computed, ref, watch } from 'vue'
import { renderSticker, canEditText, ensureFor } from './stickers'

const props = defineProps({
  page: { type: Object, required: true },
  editable: { type: Boolean, default: false },
})
const emit = defineEmits(['stickers'])

const root = ref(null)
const items = ref([])
const selected = ref(-1)
const editingText = ref(false)
const textDraft = ref('')
const packs = ref(0)

watch(() => props.page.mystk, (v) => {
  items.value = JSON.parse(JSON.stringify(v || []))
  if (selected.value >= items.value.length) selected.value = -1
  // 页面里已经贴着的胶带/颜文字/表情贴，先把素材包取回来再画
  ensureFor(items.value).then(() => { packs.value += 1 })
}, { immediate: true })

const text = computed(() => props.page.text || {})
const paragraphs = computed(() => String(text.value.p1 || '').split(/\n{2,}/).map((x) => x.trim()).filter(Boolean))
const quote = computed(() => text.value.quote || null)
const photos = computed(() => (props.page.photos || []).filter((p) => p && p.src))
const notes = computed(() => props.page.chat || [])
const steps = computed(() => props.page.steps || [])
const wx = computed(() => props.page.wx || null)

// 日期戳没给字就盖这天的日期，别留旧项目的示例日期
function withDefaults(s) {
  if (s.c === 'stamp' && s.k === 'date' && !s.t) {
    const d = String(props.page.date || '')
    return { ...s, t: d ? d.replace(/-/g, '·') : '' }
  }
  return s
}

const drawn = computed(() => {
  packs.value // 素材包到位后重画一次
  return items.value
    .map((s, i) => ({ ...s, i, art: renderSticker(withDefaults(s)) }))
    .filter((s) => s.art)
})

const isFree = (s) => typeof s.x === 'number' && typeof s.y === 'number'
const free = computed(() => drawn.value.filter(isFree))
const on = (b) => drawn.value.filter((s) => !isFree(s) && s.b === b)
// 「只留重点」版式把正文收起来了，贴在正文旁的贴纸改放到票根那一行，别跟着一起消失
const bodyStickers = computed(() => (layout.value === 'poster' ? [] : on('p1')))
const loose = computed(() => drawn.value.filter((s) => !isFree(s) && !['ti', 'qu', 'pe'].includes(s.b) && !(s.b === 'p1' && layout.value !== 'poster')))

const sel = computed(() => (selected.value >= 0 ? drawn.value.find((s) => s.i === selected.value) : null))

// 红笔：[[要划线的那几个字]] 拆成片段
const pen = computed(() => {
  const raw = text.value.pen
  if (!raw || !raw.text) return null
  const parts = []
  const re = /\[\[(.+?)\]\]/g
  let last = 0
  let m
  while ((m = re.exec(raw.text))) {
    if (m.index > last) parts.push({ t: raw.text.slice(last, m.index), mark: false })
    parts.push({ t: m[1], mark: true })
    last = m.index + m[0].length
  }
  if (last < raw.text.length) parts.push({ t: raw.text.slice(last), mark: false })
  return { parts, margin: raw.margin || '' }
})

const needsPhotos = ['cover', 'polaroid', 'postcard']
const layout = computed(() => {
  const want = props.page.layout || 'column'
  if (needsPhotos.includes(want) && !photos.value.length) return 'column'
  return want
})
const styleId = computed(() => props.page.style || 'qingmo')

const dateLabel = computed(() => {
  const d = String(props.page.date || '')
  const [y, m, day] = d.split('-')
  return y ? `${+y} 年 ${+m} 月 ${+day} 日` : d
})
const dayNum = computed(() => String(props.page.date || '').slice(8, 10))
const weekday = computed(() => {
  const d = new Date(String(props.page.date || '') + 'T12:00:00')
  return Number.isNaN(d.getTime()) ? '' : '周' + '日一二三四五六'[d.getDay()]
})
const wxLabel = computed(() => {
  if (!wx.value) return ''
  const map = { 0: '晴', 1: '多云', 2: '阴', 3: '雨', 45: '雾', 51: '小雨', 61: '雨', 63: '雨', 71: '雪', 80: '阵雨', 95: '雷雨' }
  const parts = [map[wx.value.code] || '']
  if (wx.value.hi != null) parts.push(`${Math.round(wx.value.hi)}°`)
  if (wx.value.lo != null) parts.push(`${Math.round(wx.value.lo)}°`)
  return parts.filter(Boolean).join(' · ')
})

function commit() {
  emit('stickers', JSON.parse(JSON.stringify(items.value)))
}

function patch(i, next) {
  items.value[i] = { ...items.value[i], ...next, u: 1 }
}

function deselect() {
  selected.value = -1
  editingText.value = false
}

// 贴纸：按住就拖；还没被拖过的贴纸先按当前画面位置转成纸面坐标
function onStickerDown(e, s) {
  if (!props.editable) return
  if (e.button != null && e.button !== 0) return
  e.preventDefault()
  e.stopPropagation()
  selected.value = s.i
  editingText.value = false
  const el = root.value
  if (!el) return
  const base = el.getBoundingClientRect()
  const box = e.currentTarget.getBoundingClientRect()
  const x0 = isFree(s) ? s.x : Math.round(box.left - base.left)
  const y0 = isFree(s) ? s.y : Math.round(box.top - base.top)
  // 一碰就钉在纸面上：之后怎么改版式都不会被挤走
  const pinned = !isFree(s)
  if (pinned) patch(s.i, { x: x0, y: y0 })
  const sx = e.clientX
  const sy = e.clientY
  let moved = false
  const mv = (ev) => {
    const dx = ev.clientX - sx
    const dy = ev.clientY - sy
    if (!moved && Math.hypot(dx, dy) < 3) return
    moved = true
    patch(s.i, { x: Math.round(x0 + dx), y: Math.round(y0 + dy) })
  }
  const up = () => {
    window.removeEventListener('pointermove', mv)
    window.removeEventListener('pointerup', up)
    window.removeEventListener('pointercancel', up)
    if (moved || pinned) commit()
  }
  window.addEventListener('pointermove', mv)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}

function rotate() { if (sel.value) { patch(sel.value.i, { r: ((sel.value.r || 0) + 15) % 360 }); commit() } }
function zoom(step) {
  if (!sel.value) return
  const next = Math.min(2.6, Math.max(0.4, +((sel.value.s || 1) + step).toFixed(2)))
  patch(sel.value.i, { s: next })
  commit()
}
function toFront() {
  if (!sel.value) return
  const i = sel.value.i
  const [s] = items.value.splice(i, 1)
  items.value.push({ ...s, u: 1, under: 0 })
  selected.value = items.value.length - 1
  commit()
}
function toggleUnder() {
  if (!sel.value) return
  patch(sel.value.i, { under: sel.value.under ? 0 : 1 })
  commit()
}
function remove() {
  if (!sel.value) return
  items.value.splice(sel.value.i, 1)
  selected.value = -1
  commit()
}
function startText() {
  if (!sel.value) return
  textDraft.value = sel.value.t || ''
  editingText.value = true
}
function applyText() {
  if (!sel.value) return
  patch(sel.value.i, { t: textDraft.value.slice(0, 14) })
  editingText.value = false
  commit()
}

const stickerStyle = (s) => ({
  left: s.x + 'px',
  top: s.y + 'px',
  width: Math.round((s.art.w || 60) * (s.s || 1)) + 'px',
  transform: `rotate(${s.r || 0}deg)`,
})

const barStyle = computed(() => {
  const s = sel.value
  if (!s || !isFree(s)) return { left: '12px', top: '12px' }
  const w = Math.round((s.art.w || 60) * (s.s || 1))
  return { left: Math.max(8, Math.min(s.x + w / 2 - 120, (root.value?.clientWidth || 600) - 250)) + 'px', top: Math.max(6, s.y - 46) + 'px' }
})

defineExpose({ el: root, deselect })
</script>

<template>
  <article ref="root" class="sp-page" :data-style="styleId" :data-layout="layout" :class="{ 'is-edit': editable }" @pointerdown.self="deselect">
    <header class="sp-spine">
      <b>栖伴手帐</b>
      <span>{{ page.day || page.date }}</span>
    </header>

    <div class="sp-ti">
      <div class="sp-date">
        <b>{{ dayNum }}</b>
        <span>{{ dateLabel }}<template v-if="weekday"> · {{ weekday }}</template></span>
      </div>
      <h2 class="sp-title">{{ page.title || dateLabel }}</h2>
      <p v-if="page.at" class="sp-at"><i></i>{{ page.at }}</p>
      <div v-if="on('ti').length" class="sp-stk">
        <span
          v-for="s in on('ti')"
          :key="s.i"
          class="sp-sticker"
          :class="{ sel: selected === s.i }"
          :style="{ width: s.art.w + 'px' }"
          v-html="s.art.svg || s.art.html"
          @pointerdown="onStickerDown($event, s)"
        ></span>
      </div>
    </div>

    <div v-if="wxLabel" class="sp-wx">
      <small>天气</small>
      <span>{{ wxLabel }}</span>
    </div>

    <section v-if="paragraphs.length" class="sp-p1">
      <p v-for="(p, i) in paragraphs" :key="i">{{ p }}</p>
      <div v-if="bodyStickers.length" class="sp-stk">
        <span
          v-for="s in bodyStickers"
          :key="s.i"
          class="sp-sticker"
          :class="{ sel: selected === s.i }"
          :style="{ width: s.art.w + 'px' }"
          v-html="s.art.svg || s.art.html"
          @pointerdown="onStickerDown($event, s)"
        ></span>
      </div>
    </section>

    <blockquote v-if="quote" class="sp-qu">
      <p>{{ quote.p }}</p>
      <small v-if="quote.t">{{ quote.t }}</small>
      <div v-if="on('qu').length" class="sp-stk">
        <span
          v-for="s in on('qu')"
          :key="s.i"
          class="sp-sticker"
          :class="{ sel: selected === s.i }"
          :style="{ width: s.art.w + 'px' }"
          v-html="s.art.svg || s.art.html"
          @pointerdown="onStickerDown($event, s)"
        ></span>
      </div>
    </blockquote>

    <section v-if="pen" class="sp-pe">
      <p class="sp-pen-line">
        <template v-for="(seg, i) in pen.parts" :key="i">
          <mark v-if="seg.mark">{{ seg.t }}</mark><span v-else>{{ seg.t }}</span>
        </template>
      </p>
      <p v-if="pen.margin" class="sp-pen-margin">{{ pen.margin }}</p>
      <div v-if="on('pe').length" class="sp-stk">
        <span
          v-for="s in on('pe')"
          :key="s.i"
          class="sp-sticker"
          :class="{ sel: selected === s.i }"
          :style="{ width: s.art.w + 'px' }"
          v-html="s.art.svg || s.art.html"
          @pointerdown="onStickerDown($event, s)"
        ></span>
      </div>
    </section>

    <p v-if="text.ann" class="sp-an">{{ text.ann }}</p>

    <div v-if="photos.length" class="sp-he">
      <figure v-for="(photo, i) in photos" :key="i" :class="{ hero: i === 0 }">
        <img :src="photo.src" :alt="photo.t || '那天的照片'" />
        <figcaption v-if="photo.note || photo.t">{{ photo.t }} {{ photo.note }}</figcaption>
      </figure>
    </div>

    <div v-if="notes.length" class="sp-chat">
      <div v-for="(note, i) in notes" :key="i" class="sp-note">
        <small>日记原话</small>
        <span>{{ note.p }}</span>
      </div>
    </div>

    <div v-if="text.note" class="sp-own">
      <b>我的便签</b>
      <p>{{ text.note }}</p>
    </div>

    <div v-if="loose.length" class="sp-tk">
      <span
        v-for="s in loose"
        :key="s.i"
        class="sp-sticker"
        :class="{ sel: selected === s.i }"
        :style="{ width: s.art.w + 'px' }"
        v-html="s.art.svg || s.art.html"
        @pointerdown="onStickerDown($event, s)"
      ></span>
    </div>

    <!-- 自由层：被拖动过或自己贴上去的贴纸都在这里，按纸面坐标摆放 -->
    <div class="sp-free">
      <span
        v-for="s in free"
        :key="s.i"
        class="sp-sticker free"
        :class="{ sel: selected === s.i, under: s.under }"
        :style="stickerStyle(s)"
        v-html="s.art.svg || s.art.html"
        @pointerdown="onStickerDown($event, s)"
      ></span>
    </div>

    <div v-if="editable && sel" class="sp-bar" :style="barStyle" @pointerdown.stop>
      <template v-if="editingText">
        <input v-model="textDraft" class="sp-bar-input" maxlength="14" placeholder="改字" @keydown.enter="applyText" />
        <button @click="applyText">好</button>
      </template>
      <template v-else>
        <button title="转 15°" @click="rotate">↻</button>
        <button title="放大" @click="zoom(0.2)">＋</button>
        <button title="缩小" @click="zoom(-0.2)">－</button>
        <button title="放到最上面" @click="toFront">↑</button>
        <button :title="sel.under ? '回到字上面' : '压到字下面当底图'" @click="toggleUnder">{{ sel.under ? '⤒' : '⤓' }}</button>
        <button v-if="canEditText(sel)" title="改字" @click="startText">字</button>
        <button class="bad" title="撕掉" @click="remove">✕</button>
      </template>
    </div>

    <footer class="sp-su">
      <span v-for="(step, i) in steps" :key="i">✓ {{ step.a }}<template v-if="step.b"> · {{ step.b }}</template></span>
      <span v-if="page.mode" class="sp-mode">{{ page.mode === 'llm' ? '模型编排' : '本地编排' }}</span>
    </footer>
  </article>
</template>
