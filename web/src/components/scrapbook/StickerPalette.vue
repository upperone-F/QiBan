<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import {
  baseCatalog, extraCatalog, emojiCatalog, hasExtra, hasEmoji, setExtra, setEmoji, renderSticker,
} from './stickers'

const emit = defineEmits(['pick', 'drop'])

const STATIC_TABS = [
  { id: 'word', name: '字贴' },
  { id: 'shape', name: '形状' },
  { id: 'stamp', name: '印章' },
  { id: 'pet', name: '小动物' },
  { id: 'memo', name: '便签' },
  { id: 'tape', name: '胶带', lazy: 'extra' },
  { id: 'line', name: '花边', lazy: 'extra' },
  { id: 'kao', name: '颜文字', lazy: 'extra' },
  { id: 'emoji', name: '表情贴', lazy: 'emoji' },
]

const tab = ref('word')
const groups = ref(baseCatalog())
const color = ref(0)
const kaoStyle = ref(0)
const emojiGroup = ref('')
const loading = ref(false)
const ghost = ref(null)
const ghostArt = ref(null)

const tabs = computed(() => STATIC_TABS)

const current = computed(() => {
  if (tab.value === 'emoji') {
    const all = groups.value.filter((g) => g.id === 'emoji')
    const g = all.find((x) => x.name === emojiGroup.value) || all[0]
    return g ? { ...g, items: g.items } : null
  }
  return groups.value.find((g) => g.id === tab.value) || null
})

const colors = computed(() => (tab.value === 'tape' || tab.value === 'line' ? current.value?.colors || [] : []))

const shown = computed(() => (current.value?.items || [])
  .map((item) => ({ item, art: renderSticker(withParams(item)) }))
  .filter((x) => x.art))

function withParams(item) {
  const s = { c: item.c, k: item.k }
  if (item.t) s.t = item.t
  if (item.c === 'tape' || item.c === 'line') s.ci = color.value
  if (item.c === 'kao') s.st = kaoStyle.value
  return s
}

async function ensure(id) {
  const needExtra = id === 'tape' || id === 'line' || id === 'kao'
  const needEmoji = id === 'emoji'
  if ((needExtra && !hasExtra()) || (needEmoji && !hasEmoji())) {
    loading.value = true
    try {
      if (needExtra) setExtra(await import('./stickers-extra'))
      if (needEmoji) setEmoji(await import('./stickers-emoji'))
    } finally { loading.value = false }
  }
  // 素材包可能已经被纸面加载过了，这里一律重新列一遍
  groups.value = [...baseCatalog(), ...extraCatalog(), ...emojiCatalog()]
  if (needEmoji && !emojiGroup.value) emojiGroup.value = groups.value.find((g) => g.id === 'emoji')?.name || ''
}

async function select(id) {
  tab.value = id
  color.value = 0
  await ensure(id)
}

watch(tab, (id) => { ensure(id) })
onMounted(() => { /* 素材包等用户点到那一栏再加载 */ })

// 点一下贴到纸上；按住拖到纸上落在想要的位置
function onDown(e, item) {
  if (e.button != null && e.button !== 0) return
  const s = withParams(item)
  const art = renderSticker(s)
  if (!art) return
  e.preventDefault()
  const sx = e.clientX
  const sy = e.clientY
  let moved = false
  const mv = (ev) => {
    if (!moved && Math.hypot(ev.clientX - sx, ev.clientY - sy) < 6) return
    if (!moved) { moved = true; ghost.value = { x: ev.clientX, y: ev.clientY }; ghostArt.value = art }
    ghost.value = { x: ev.clientX, y: ev.clientY }
  }
  const up = (ev) => {
    window.removeEventListener('pointermove', mv)
    window.removeEventListener('pointerup', up)
    window.removeEventListener('pointercancel', up)
    ghost.value = null
    ghostArt.value = null
    if (moved) emit('drop', s, ev.clientX, ev.clientY)
    else emit('pick', s)
  }
  window.addEventListener('pointermove', mv)
  window.addEventListener('pointerup', up)
  window.addEventListener('pointercancel', up)
}
</script>

<template>
  <div class="pal">
    <div class="pal-tabs">
      <button
        v-for="t in tabs"
        :key="t.id"
        class="pal-tab"
        :class="{ on: tab === t.id }"
        @click="select(t.id)"
      >{{ t.name }}</button>
    </div>

    <div v-if="colors.length" class="pal-row">
      <span class="pal-lab">颜色</span>
      <button
        v-for="(c, i) in colors"
        :key="i"
        class="pal-chip"
        :class="{ on: color === i }"
        :style="{ background: c === 'pen' ? 'var(--sp-pen)' : c }"
        :title="c"
        @click="color = i"
      ></button>
    </div>

    <div v-if="tab === 'kao'" class="pal-row">
      <span class="pal-lab">底</span>
      <button v-for="(n, i) in ['无', '框', '气泡', '色块']" :key="i" class="pal-pill" :class="{ on: kaoStyle === i }" @click="kaoStyle = i">{{ n }}</button>
    </div>

    <div v-if="tab === 'emoji'" class="pal-row">
      <span class="pal-lab">分组</span>
      <button
        v-for="g in groups.filter((x) => x.id === 'emoji')"
        :key="g.name"
        class="pal-pill"
        :class="{ on: emojiGroup === g.name }"
        @click="emojiGroup = g.name"
      >{{ g.name }}</button>
    </div>

    <p v-if="loading" class="pal-hint">正在取素材…</p>

    <div v-else-if="shown.length" class="pal-grid" :class="'g-' + tab">
      <button
        v-for="(x, i) in shown"
        :key="i"
        class="pal-item"
        :title="x.item.n + ' · 点一下贴上，按住可拖到纸上'"
        @pointerdown="onDown($event, x.item)"
      >
        <span class="pal-art" :style="{ width: Math.min(160, x.art.w) + 'px' }" v-html="x.art.svg || x.art.html"></span>
      </button>
    </div>
    <p v-else class="pal-hint">这一栏暂时没有素材。</p>

    <p class="pal-hint">点一下贴到纸上；按住拖到想要的位置。贴上后可以随意拖动、旋转、放大、撕掉。</p>

    <div v-if="ghost" class="pal-ghost" :style="{ left: ghost.x + 'px', top: ghost.y + 'px' }">
      <span v-html="ghostArt?.svg || ghostArt?.html || ''"></span>
    </div>
  </div>
</template>
