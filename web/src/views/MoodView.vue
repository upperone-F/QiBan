<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()

function thisMonth() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

const month = ref(thisMonth())
const data = ref(null)
const err = ref('')
const loading = ref(false)

// 十二种情绪各占一个色，只用来区分，不表示好坏
const COLORS = {
  喜悦: '#d98a3c', 平静: '#7a9a7e', 期待: '#c9a03c', 感激: '#c77b8a',
  焦虑: '#a46655', 疲惫: '#8a7f72', 委屈: '#7b8fb5', 愤怒: '#b5453c',
  孤独: '#6f7d8c', 迷茫: '#9a8ca8', 释然: '#8fae9b', 自我怀疑: '#8a6f6f',
}
const colorOf = (name) => COLORS[name] || 'var(--mute)'

const monthLabel = computed(() => {
  const [y, m] = month.value.split('-')
  return `${y} 年 ${+m} 月`
})

const summary = computed(() => data.value?.summary || { written: 0, withEmotion: 0, counts: [], line: '' })

// 日历：前面补空格对齐星期，再按 7 个一排切行
const weeks = computed(() => {
  const days = data.value?.days || []
  if (!days.length) return []
  const lead = new Date(days[0].date + 'T12:00:00').getDay()
  const cells = [...Array(lead).fill(null), ...days]
  const rows = []
  for (let i = 0; i < cells.length; i += 7) rows.push(cells.slice(i, i + 7))
  return rows
})

const maxDays = computed(() => Math.max(1, ...summary.value.counts.map((c) => c.days)))

function shift(delta) {
  const [y, m] = month.value.split('-').map(Number)
  const d = new Date(y, m - 1 + delta, 1)
  month.value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`
}

async function load() {
  loading.value = true
  err.value = ''
  try {
    data.value = await api.emotions(month.value)
  } catch (e) {
    err.value = '读不到情绪轨迹：' + e.message
    data.value = null
  } finally {
    loading.value = false
  }
}

watch(month, load)
onMounted(load)
</script>

<template>
  <div class="page mood-page">
    <header class="dhead">
      <div class="dnav">
        <button class="mini" @click="shift(-1)">‹</button>
        <b class="mood-month">{{ monthLabel }}</b>
        <button class="mini" @click="shift(1)">›</button>
        <button class="mini" @click="month = thisMonth()">回到本月</button>
      </div>
    </header>

    <h1 class="ddate">情绪轨迹</h1>
    <p class="lead">把你写下的原话按天扫一遍，认出里面出现过的情绪词。只统计，不诊断；每一格都能追到具体的词。</p>

    <p v-if="err" class="alert">{{ err }}</p>
    <p v-else-if="loading && !data" class="hint">正在翻这个月的日记…</p>

    <template v-if="data">
      <section class="mood-summary">
        <p>{{ summary.line }}</p>
      </section>

      <section class="mood-cal">
        <div class="mood-weekdays">
          <span v-for="w in '日一二三四五六'" :key="w">{{ w }}</span>
        </div>
        <div v-for="(row, ri) in weeks" :key="ri" class="mood-row">
          <template v-for="(cell, ci) in row" :key="ci">
            <button
              v-if="cell"
              class="mood-cell"
              :class="{ blank: !cell.written, has: !!cell.top }"
              :style="cell.top ? { '--tone': colorOf(cell.top) } : {}"
              :title="cell.written
                ? `${cell.date}　${cell.chars} 字${cell.top ? '　' + cell.top + '：' + cell.words.join('、') : '　没有明显的情绪词'}`
                : `${cell.date}　没写`"
              @click="router.push('/diary/' + cell.date)"
            >
              <b>{{ +cell.date.slice(8, 10) }}</b>
              <small v-if="cell.top">{{ cell.top }}</small>
              <i v-else-if="cell.written"></i>
            </button>
            <span v-else class="mood-cell empty"></span>
          </template>
        </div>
      </section>

      <section v-if="summary.counts.length" class="mood-rank">
        <h3>这个月出现过的情绪</h3>
        <div v-for="c in summary.counts" :key="c.emotion" class="mood-bar">
          <span class="mood-name">{{ c.emotion }}</span>
          <span class="mood-track">
            <i :style="{ width: (c.days / maxDays * 100) + '%', background: colorOf(c.emotion) }"></i>
          </span>
          <span class="mood-num">{{ c.days }} 天</span>
        </div>
      </section>

      <p class="hint">有底色的一天表示认出了情绪词；小圆点表示写了但没有明显的情绪词；空白表示那天没写。点任意一天可以翻回那篇日记。</p>
    </template>
  </div>
</template>
