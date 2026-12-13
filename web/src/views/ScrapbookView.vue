<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import ScrapbookPaper from '../components/scrapbook/ScrapbookPaper.vue'
import StickerPalette from '../components/scrapbook/StickerPalette.vue'

const route = useRoute()
const router = useRouter()

function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const date = ref(route.params.date || today())
const page = ref(null)
const kit = ref({ layouts: [], styles: [] })
const err = ref('')
const busy = ref(false)
const missing = ref(false)
const form = ref({ title: '', style: 'qingmo', layout: 'column', note: '', hint: '' })
const saved = ref('')
const paper = ref(null)
let saveTimer = 0
let savedTimer = 0

const dateLabel = computed(() => {
  const [y, m, d] = date.value.split('-')
  return `${y} 年 ${+m} 月 ${+d} 日`
})

function syncForm() {
  form.value = {
    title: page.value?.title || '',
    style: page.value?.style || 'qingmo',
    layout: page.value?.layout || 'column',
    note: page.value?.text?.note || '',
    hint: '',
  }
}

async function load() {
  busy.value = true
  err.value = ''
  missing.value = false
  try {
    page.value = await api.scrapbookPage(date.value)
    syncForm()
  } catch (e) {
    page.value = null
    missing.value = true
    err.value = ''
  } finally {
    busy.value = false
  }
}

// pin=true 时按侧栏里选的版式和风格重排；否则让编排器自己挑
async function makeBook(pin = false) {
  busy.value = true
  err.value = ''
  try {
    const body = pin ? { layout: form.value.layout, style: form.value.style, hint: form.value.hint } : { hint: form.value.hint }
    await api.makeScrapbook(date.value, body)
    await load()
  } catch (e) {
    err.value = '手账没做成：' + e.message
  } finally {
    busy.value = false
  }
}

function flash(text) {
  saved.value = text
  window.clearTimeout(savedTimer)
  savedTimer = window.setTimeout(() => { saved.value = '' }, 2200)
}

async function save() {
  busy.value = true
  err.value = ''
  try {
    page.value = await api.saveScrapbookPage(date.value, {
      title: form.value.title, style: form.value.style, layout: form.value.layout, note: form.value.note,
    })
    syncForm()
    flash('已保存')
  } catch (e) {
    err.value = '没保存上：' + e.message
  } finally {
    busy.value = false
  }
}

// 拖动贴纸后静默落库，不打断手感
function persistStickers(list) {
  page.value = { ...page.value, mystk: list }
  window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(async () => {
    try {
      await api.saveScrapbookPage(date.value, { mystk: list })
      flash('已保存')
    } catch (e) {
      err.value = '贴纸没存上：' + e.message
    }
  }, 500)
}

function addSticker(s, x, y) {
  if (!page.value) return
  const list = JSON.parse(JSON.stringify(page.value.mystk || []))
  const el = paper.value?.el
  const width = el?.clientWidth || 640
  const height = el?.clientHeight || 800
  const left = Math.round(Math.max(8, Math.min(x ?? 40 + (list.length * 22) % 160, width - 140)))
  const top = Math.round(Math.max(8, Math.min(y ?? 120 + (list.length * 26) % 220, height - 80)))
  list.push({ ...s, x: left, y: top, r: 0, s: 1, u: 1 })
  persistStickers(list)
}

// 从素材库拖到纸上：按落点摆放
function onDrop(s, clientX, clientY) {
  const el = paper.value?.el
  if (!el) { addSticker(s); return }
  const box = el.getBoundingClientRect()
  const inside = clientX >= box.left && clientX <= box.right && clientY >= box.top && clientY <= box.bottom
  if (!inside) return
  addSticker(s, clientX - box.left - 40, clientY - box.top - 20)
}

function goDate(next) {
  if (!next || next === date.value) return
  router.push('/scrapbook/' + next)
}

function goDiary() {
  router.push('/diary/' + date.value)
}

watch(() => route.params.date, (value) => {
  if (value && value !== date.value) { date.value = value; load() }
})

onMounted(async () => {
  try { kit.value = await api.scrapbookKit() } catch { /* 清单读不到就只留默认值 */ }
  await load()
  // 从日记页点「做成手账」进来：直接开排；带 redo 的还要重排一遍
  if (route.query.auto && (missing.value || route.query.redo)) await makeBook(false)
})
</script>

<template>
  <div class="page book-page">
    <header class="dhead">
      <div class="dnav">
        <button class="mini" @click="goDiary">← 回到日记</button>
        <input class="date-input" type="date" v-model="date" @change="goDate(date)" />
      </div>
      <div class="dsave">{{ busy ? '正在处理…' : saved || (page ? '手账已保存' : '') }}</div>
    </header>

    <h1 class="ddate">{{ dateLabel }} · 手账</h1>
    <p class="lead">这一页由你的日记编排而成：原话一字不改，角色留言只留在日记里。贴纸可以随手拖动、旋转、放大、撕掉。</p>

    <p v-if="err" class="alert">{{ err }}</p>

    <div v-if="!page && !busy" class="book-empty">
      <b>这天还没有手账</b>
      <p>写好日记后点一下，编排器会读原话、挑版式、贴贴纸，给你一页可以随手改的手账。</p>
      <div class="dtools">
        <button class="btn accent" @click="makeBook(false)">从日记生成手账</button>
        <button class="btn" @click="goDiary">先去写日记</button>
      </div>
    </div>

    <p v-if="busy && !page" class="hint">正在编排这一页：读日记 → 抽原话候选 → 选版式与贴纸 → 逐字核对…</p>

    <div v-if="page" class="book-wrap">
      <div class="book-stage">
        <p v-if="busy" class="hint">正在重排…</p>
        <ScrapbookPaper ref="paper" :page="page" editable @stickers="persistStickers" />
        <p v-if="page.degraded" class="hint">模型没连上，已用本地编排：{{ page.degraded }}</p>
      </div>

      <aside class="book-side">
        <section class="side-card">
          <h3>素材</h3>
          <StickerPalette @pick="addSticker" @drop="onDrop" />
        </section>

        <section class="side-card">
          <h3>这一页</h3>
          <label>标题<input v-model="form.title" placeholder="这页叫什么" /></label>
          <div class="edit-row">
            <label>风格
              <select v-model="form.style">
                <option v-for="s in kit.styles" :key="s.id" :value="s.id">{{ s.name }}</option>
              </select>
            </label>
            <label>版式
              <select v-model="form.layout">
                <option v-for="l in kit.layouts" :key="l.id" :value="l.id">{{ l.name }}</option>
              </select>
            </label>
          </div>
          <label>我的便签<textarea v-model="form.note" rows="3" placeholder="写给这页的旁注，不改动日记原话"></textarea></label>
          <label>给重排提一句要求（可空）<input v-model="form.hint" placeholder="比如：安静一点 / 突出那杯拿铁" /></label>
          <div class="side-actions">
            <button class="btn accent" :disabled="busy" @click="save">保存</button>
            <button class="btn" :disabled="busy" @click="makeBook(true)">按我选的版式重排</button>
            <button class="btn" :disabled="busy" @click="makeBook(false)">让编排器重排</button>
          </div>
          <p class="hint">重排会换掉自动贴的贴纸，你自己贴的和拖过的那几张会留下。</p>
        </section>
      </aside>
    </div>
  </div>
</template>
