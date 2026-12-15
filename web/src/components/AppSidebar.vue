<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api'
import logoUrl from '../assets/logo.png'

const emit = defineEmits(['navigate'])
const route = useRoute()
const router = useRouter()

const todayDate = (() => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
})()

const diaries = ref([])
const books = ref([])
const todayChars = ref(0)
const unread = ref(0)
const query = ref('')
const err = ref('')

const keyword = computed(() => query.value.trim().toLowerCase())
const todayDiary = computed(() => diaries.value.find((d) => d.date === todayDate) || null)
const totalReplies = computed(() => diaries.value.reduce((n, d) => n + (Number(d.replyCount) || 0), 0))

const todayLabel = computed(() => {
  const [, m, d] = todayDate.split('-')
  const week = '日一二三四五六'[new Date(todayDate + 'T12:00:00').getDay()]
  return `${+m} 月 ${+d} 日 · 周${week}`
})

const streak = computed(() => {
  const dates = new Set(diaries.value.map((d) => d.date))
  const cursor = new Date(todayDate + 'T12:00:00')
  if (!dates.has(todayDate)) cursor.setDate(cursor.getDate() - 1)
  let n = 0
  while (dates.has(fmt(cursor))) {
    n += 1
    cursor.setDate(cursor.getDate() - 1)
  }
  return n
})

// Zigi 式一周状态：今天和前七天高亮，没写日记的日期半透明
const weekDays = computed(() => {
  const written = new Set(diaries.value.map((d) => d.date))
  const cursor = new Date(todayDate + 'T12:00:00')
  const rows = []
  for (let i = 6; i >= 0; i--) {
    const d = new Date(cursor)
    d.setDate(d.getDate() - i)
    const key = fmt(d)
    rows.push({
      date: key,
      day: String(d.getDate()),
      week: '日一二三四五六'[d.getDay()],
      written: written.has(key),
      today: key === todayDate,
    })
  }
  return rows
})

const todayHeadline = computed(() => {
  if (!todayDiary.value) return '今天还没有写'
  if (todayChars.value) return `已写下 ${todayChars.value} 字`
  return '今天已经写下了'
})

function fmt(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

function label(date) {
  const parts = String(date || '').split('-')
  return parts.length === 3 ? `${+parts[1]}.${+parts[2]}` : date || '—'
}

function titleOf(row) {
  return row.diary?.title || row.book?.title || row.diary?.preview || '空白的一天'
}

function targetOf(row) {
  return row.diary ? '/diary/' + row.date : '/scrapbook/' + row.date
}

function match(item) {
  return !keyword.value || [item.date, item.title, item.preview].join(' ').toLowerCase().includes(keyword.value)
}

const recent = computed(() => {
  const rows = new Map()
  for (const d of diaries.value) {
    if (!match(d)) continue
    rows.set(d.date, { date: d.date, diary: d, book: null })
  }
  for (const b of books.value) {
    if (!match(b)) continue
    const row = rows.get(b.date)
    if (row) row.book = b
    else rows.set(b.date, { date: b.date, diary: null, book: b })
  }
  return [...rows.values()].sort((a, b) => String(b.date).localeCompare(String(a.date))).slice(0, 7)
})

function active(path) {
  return route.path === path || route.path.startsWith(path + '/')
}

function activeDate(date) {
  return String(route.params.date || '') === date
}

// 日期条的高亮框跟随「正在看的那一天」，没带日期参数时退回今天
const viewedDate = computed(() => String(route.params.date || '') || todayDate)

function go(path) {
  if (route.fullPath !== path) router.push(path)
  emit('navigate')
}

async function load() {
  const [d, b, t, l] = await Promise.allSettled([
    api.diaries(),
    api.scrapbooks(),
    api.diary(todayDate),
    api.letters(),
  ])
  if (d.status === 'fulfilled') diaries.value = d.value.items || []
  if (b.status === 'fulfilled') books.value = b.value.items || []
  if (l.status === 'fulfilled') unread.value = Number(l.value.unread) || 0
  if (t.status === 'fulfilled') {
    todayChars.value = (t.value.blocks || []).reduce(
      (n, block) => n + String(block.content || '').replace(/\s/g, '').length, 0,
    )
  }
  err.value = [d, b, t].filter((x) => x.status === 'rejected').map((x) => x.reason.message).join('；')
}

watch(() => route.fullPath, load)
onMounted(() => {
  load()
  // 回信页里标了已读或删了信，红点要立刻跟着变
  window.addEventListener('letters-changed', load)
})
</script>

<template>
  <aside class="sidebar">
    <header class="panel-head">
      <img class="side-mark" :src="logoUrl" alt="栖伴" />
      <div class="panel-name"><b>栖伴</b><small>记忆本</small></div>
      <span class="panel-date">{{ todayLabel }}</span>
    </header>

    <section class="summary-card">
      <div class="summary-eyebrow">今天</div>
      <h2>{{ todayHeadline }}</h2>
      <p>{{ todayDiary ? (todayDiary.title || todayDiary.preview || '继续写下这一页') : '写第一句就好，角色只会在被邀请时回应。' }}</p>
      <button class="panel-primary" @click="go('/diary/' + todayDate)">
        {{ todayDiary ? '继续写' : '写今天' }} <span>→</span>
      </button>
      <div class="stats">
        <div><b>{{ diaries.length }}</b><small>日记</small></div>
        <div><b>{{ books.length }}</b><small>手账</small></div>
        <div><b>{{ totalReplies }}</b><small>回应</small></div>
        <div><b>{{ streak }}</b><small>连续天</small></div>
      </div>
    </section>

    <div class="week-strip" title="今天与前七天；浅色表示还没写，圆点表示今天">
      <button
        v-for="d in weekDays"
        :key="d.date"
        :class="{ on: d.date === viewedDate, written: d.written, today: d.today }"
        @click="go('/diary/' + d.date)"
      >
        <small>{{ d.week }}</small><b>{{ d.day }}</b>
      </button>
    </div>

    <label class="side-search">
      <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="8.5" cy="8.5" r="5.5" /><path d="M12.5 12.5 17 17" /></svg>
      <input v-model="query" type="search" placeholder="搜一搜…" />
    </label>

    <p v-if="err" class="side-error">{{ err }}</p>

    <nav class="panel-nav">
      <button :class="{ on: active('/diary') }" @click="go('/diary/' + todayDate)">日记</button>
      <button :class="{ on: active('/scrapbook') }" @click="go('/scrapbook')">手账</button>
      <button :class="{ on: active('/mood') }" @click="go('/mood')">情绪</button>
      <button :class="{ on: active('/letters') }" @click="go('/letters')">
        回信<i v-if="unread" class="nav-dot" :title="unread + ' 封没读'"></i>
      </button>
      <button :class="{ on: active('/characters') }" @click="go('/characters')">角色</button>
      <button :class="{ on: active('/models') }" @click="go('/models')">模型</button>
    </nav>

    <section class="recent">
      <div class="section-head">
        <b>最近</b>
        <button @click="go('/history')">全部 ›</button>
      </div>
      <ul v-if="recent.length">
        <li v-for="row in recent" :key="row.date">
          <div class="recent-item" :class="{ on: activeDate(row.date) }">
            <button class="recent-main" @click="go(targetOf(row))">
              <span class="recent-date">{{ label(row.date) }}</span>
              <span class="recent-title">{{ titleOf(row) }}</span>
            </button>
            <span class="recent-tags">
              <button v-if="row.diary" class="tag" title="日记" @click="go('/diary/' + row.date)">记</button>
              <button v-if="row.book" class="tag book" title="手账" @click="go('/scrapbook/' + row.date)">帐</button>
            </span>
          </div>
        </li>
      </ul>
      <p v-else class="side-empty">还没有记录，从今天开始。</p>
    </section>

    <footer class="panel-foot">日记是你的，角色只是偶尔留一句话的人。</footer>
  </aside>
</template>
