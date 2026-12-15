<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import DiaryEditor from '../components/diary/DiaryEditor.vue'
import BuddyStage from '../components/diary/BuddyStage.vue'
import { useAutoSave } from '../composables/useAutoSave'
import { useToast } from '../composables/useToast'

const route = useRoute()
const router = useRouter()

function today() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

const date = ref(route.params.date || today())
const title = ref('')
const blocks = ref([])
const replies = ref([])
const characters = ref([])
const hideAI = ref(false)
const memory = ref(false)
const busy = ref(false)
const err = ref('')
const hasBook = ref(false)
const editor = ref(null)
const cfg = ref(null)
const threads = ref([])
const subscribed = ref([])
const stageOpen = ref(false)
const activeBuddy = ref('')
const stageBusy = ref(false)
const stageToast = ref('')
let stageToastTimer = 0
const { toastError } = useToast()

// 只存写了字的横线；有 AI 留言的空行也保留，否则留言找不到锚点
// 末尾成片的空白横线是视觉留白，不写进数据
function meaningfulBlocks() {
  const anchors = new Set(replies.value.map((r) => r.reply_to_block_id))
  const list = blocks.value.filter((b) => String(b.content || '').trim() || anchors.has(b.id))
  return list.length ? list : []
}

const { status, mark, flush } = useAutoSave(
  (snap) => api.saveDiary(snap.date, { title: snap.title, blocks: snap.blocks }),
  900,
  // 存哪一天、存什么内容，在按下保存那一刻就定下来
  () => ({ date: date.value, title: title.value, blocks: meaningfulBlocks() }),
)

const shownReplies = computed(() => hideAI.value ? replies.value.filter((r) => r.loading || r.error) : replies.value)
const stageChars = computed(() => {
  const ids = new Set([...threads.value.map((t) => t.character_id), ...subscribed.value])
  return characters.value.filter((c) => ids.has(c.id)).slice(0, 6)
})
const dateLabel = computed(() => {
  const [y, m, d] = date.value.split('-')
  return `${y} 年 ${+m} 月 ${+d} 日`
})

const MIN_LINES = 14 // 打开就是一页横线，不用面对一条孤零零的空行
let lineSeq = 0
function blankBlock() { return { id: `u-${Date.now().toString(36)}-${++lineSeq}`, type: 'user', content: '' } }
function fillPage(lines) {
  const out = [...lines]
  while (out.length < MIN_LINES) out.push(blankBlock())
  if (!String(out[out.length - 1].content || '').trim()) return out
  return [...out, blankBlock()]
}

function city() {
  try { return localStorage.getItem('tongye-city') || '' } catch { return '' }
}

function hintStage(text) {
  stageToast.value = text
  window.clearTimeout(stageToastTimer)
  stageToastTimer = window.setTimeout(() => { stageToast.value = '' }, 6000)
}

async function reloadThreads() {
  try {
    const result = await api.threads(date.value)
    threads.value = result.threads || []
  } catch { /* 线程读不到不影响正文 */ }
}

async function load() {
  busy.value = true
  err.value = ''
  try {
    const doc = await api.diary(date.value)
    title.value = doc.title || ''
    const saved = (doc.blocks || []).map((b) => ({ id: b.id, type: 'user', content: b.content || '' }))
    // 铺满一页横线：有内容的行照常显示，后面补齐空行供随时落笔
    blocks.value = fillPage(saved)
    replies.value = (doc.replies || []).map((r) => ({ ...r, character: r.character || {} }))
    const [th, sub, book] = await Promise.allSettled([api.threads(date.value), api.subscriptions(), api.scrapbookExists(date.value)])
    if (th.status === 'fulfilled') threads.value = th.value.threads || []
    if (sub.status === 'fulfilled') subscribed.value = sub.value.items || []
    // 这天已经做过手账就给出入口，不用再跑一遍
    hasBook.value = book.status === 'fulfilled' && !!book.value.exists
  } catch (e) {
    err.value = e.message
    blocks.value = fillPage([])
  } finally {
    busy.value = false
  }
}

function goDate(next) {
  if (next === date.value) return
  flush()
  router.push('/diary/' + next)
}

function shift(days) {
  const d = new Date(date.value + 'T12:00:00')
  d.setDate(d.getDate() + days)
  goDate(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`)
}

function previousText(blockId) {
  const i = blocks.value.findIndex((b) => b.id === blockId)
  for (let j = i - 1; j >= 0; j--) {
    const text = String(blocks.value[j].content || '').trim()
    if (text) return text
  }
  return ''
}

async function onMention({ blockId, char, characters, text }) {
  const chars = characters?.length ? characters : [char]
  const requestId = 'invite-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7)
  const tempIds = chars.map((c) => 'tmp-' + requestId + '-' + c.id)
  tempIds.forEach((id, i) => replies.value.push({
    id, reply_to_block_id: blockId, character: chars[i], loading: true,
  }))
  try {
    const result = await api.mention({
      diary_date: date.value,
      block_id: blockId,
      character_id: chars[0]?.id,
      character_ids: chars.map((c) => c.id),
      request_id: requestId,
      block_text: text,
      previous: previousText(blockId),
      memory: memory.value,
      city: city(),
    })
    replies.value = replies.value.filter((r) => !tempIds.includes(r.id))
    replies.value.push(...(result.replies || []))
    if (chars[0]) activeBuddy.value = chars[0].id
    // 回应只落在正文对应的留言卡里；线程需要用户自己从本子末尾打开
    hintStage(`${chars[0]?.name || '角色'} 已回应 · 可在日记末尾查看线程`)
    await reloadThreads()
  } catch (e) {
    const i = replies.value.findIndex((r) => tempIds.includes(r.id))
    if (i >= 0) replies.value[i] = { id: tempIds[i], reply_to_block_id: blockId, character: chars[0], error: e.message }
  }
}

async function summonBuddy(id) {
  stageBusy.value = true
  stageOpen.value = true
  activeBuddy.value = id
  try {
    await api.summon(id, { date: date.value, memory: memory.value, city: city() })
    await reloadThreads()
  } catch (e) {
    toastError('召唤失败：' + e.message)
  } finally {
    stageBusy.value = false
  }
}

async function sendThread({ characterId, text }) {
  try {
    await api.sendThread(date.value, characterId, { text, memory: memory.value, city: city() })
    await reloadThreads()
  } catch (e) {
    toastError('线程回应失败：' + e.message)
  }
}

function openStage(id = '') {
  stageOpen.value = true
  stageToast.value = ''
  if (id) activeBuddy.value = id
}

async function removeReply(id) {
  if (!id.startsWith('tmp-')) {
    try { await api.deleteReply(id) } catch (e) { toastError('没删掉这条留言：' + e.message); return }
  }
  replies.value = replies.value.filter((r) => r.id !== id)
}

async function regenerate(id) {
  const i = replies.value.findIndex((r) => r.id === id)
  if (i < 0) return
  replies.value[i] = { ...replies.value[i], loading: true, error: null }
  try {
    const result = await api.regenerate(id)
    replies.value[i] = result.reply
  } catch (e) {
    replies.value[i] = { ...replies.value[i], loading: false, error: e.message }
  }
}

function removeBlock(id) {
  replies.value = replies.value.filter((r) => r.reply_to_block_id !== id)
}

function openScrapbook() {
  router.push('/scrapbook/' + date.value)
}

// 生成完直接进手账页，日记页不留下半张结果卡；已经有的就按重做处理
async function makeBook() {
  await flush()
  router.push('/scrapbook/' + date.value + '?auto=1' + (hasBook.value ? '&redo=1' : ''))
}

watch(() => route.params.date, (value) => { if (value && value !== date.value) { flush(); date.value = value; load() } })
watch(() => route.query.buddy, (value) => { if (value) openStage(String(value)) })
onMounted(async () => {
  try { characters.value = (await api.characters()).items || [] } catch (e) { err.value = e.message }
  try { cfg.value = await api.config() } catch { /* 配置读不到就不显示状态 */ }
  if (route.query.buddy) { stageOpen.value = true; activeBuddy.value = String(route.query.buddy) }
  await load()
})
</script>

<template>
  <div class="page diary-page">
    <header class="dhead">
      <div class="dnav">
        <button class="mini" @click="shift(-1)" title="前一天">←</button>
        <input class="date-input" type="date" v-model="date" @change="goDate(date)" />
        <button class="mini" :disabled="date === today()" @click="shift(1)" title="后一天">→</button>
        <button class="mini" @click="goDate(today())">今天</button>
      </div>
      <div v-if="cfg" class="dstate" :class="{ on: cfg.llm, off: !cfg.llm }" :title="cfg.apiBase">
        {{ cfg.llm ? '模型已连接 · ' + cfg.model : '演示模式 · 未配 key' }}
      </div>
      <div class="dsave" :class="{ bad: status === '保存失败' }">{{ status }}</div>
    </header>

    <h1 class="ddate">{{ dateLabel }}</h1>
    <input class="title-input" v-model="title" placeholder="给今天起个标题（可以空着）" @input="mark" />

    <div class="dtools">
      <button class="btn pri" @click="editor?.openMenu()">@ 邀请角色</button>
      <button class="btn" :class="{ on: hideAI }" @click="hideAI = !hideAI">{{ hideAI ? '显示 AI 留言' : '只写自己' }}</button>
      <button class="btn" :class="{ on: memory }" @click="memory = !memory">记忆 · {{ memory ? '开' : '关' }}</button>
      <button v-if="hasBook" class="btn" @click="openScrapbook">查看手账 →</button>
      <button class="btn accent" @click="makeBook">{{ hasBook ? '重做手账' : '做成手账' }}</button>
    </div>

    <p v-if="err" class="alert">{{ err }}</p>
    <p v-if="busy" class="hint">正在读这天的日记…</p>

    <div class="diary-workspace">
      <DiaryEditor
        ref="editor"
        v-model:blocks="blocks"
        :replies="shownReplies"
        :characters="characters"
        :subscribed="subscribed"
        @change="mark"
        @mention="onMention"
        @delete-reply="removeReply"
        @regenerate="regenerate"
        @remove-block="removeBlock"
      />

      <button v-if="!stageOpen" class="stage-fab" title="打开伙伴线程（可拖拽）" @click="openStage()">
        <span v-if="stageChars.length" class="stage-mini-avatars">
          <i
            v-for="c in stageChars.slice(0, 3)"
            :key="c.id"
            :style="{ background: c.color || '#8b7a6b' }"
          >{{ c.avatar || c.name?.slice(0, 1) }}</i>
        </span>
        <span>伙伴</span>
        <small v-if="stageChars.length">{{ stageChars.length }}</small>
      </button>

      <div class="stage-entry-wrap">
        <button class="stage-entry" @click="openStage()">
          <span v-if="stageChars.length" class="stage-mini-avatars">
            <i
              v-for="c in stageChars"
              :key="c.id"
              :style="{ background: c.color || '#8b7a6b' }"
            >{{ c.avatar || c.name?.slice(0, 1) }}</i>
          </span>
          <span>伙伴线程</span>
          <small v-if="stageChars.length">{{ stageChars.length }} 位在场</small>
          <small v-else>（不写入正文）</small>
        </button>
        <span v-if="stageToast" class="stage-toast-inline">{{ stageToast }}</span>
      </div>

      <BuddyStage
        v-if="stageOpen"
        :characters="characters"
        :threads="threads"
        :subscribed="subscribed"
        :active-id="activeBuddy"
        :date="date"
        :busy="stageBusy"
        @update:active-id="activeBuddy = $event"
        @close="stageOpen = false"
        @summon="summonBuddy"
        @send="sendThread"
      />
    </div>
  </div>
</template>
