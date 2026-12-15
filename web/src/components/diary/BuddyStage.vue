<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({
  characters: { type: Array, default: () => [] },
  threads: { type: Array, default: () => [] },
  subscribed: { type: Array, default: () => [] },
  activeId: { type: String, default: '' },
  date: { type: String, default: '' },
  busy: { type: Boolean, default: false },
})
const emit = defineEmits(['update:activeId', 'close', 'summon', 'send'])

const draft = ref('')
const sending = ref(false)
const listEl = ref(null)

// 悬浮窗位置：拖动标题栏即可移动，记住上次放的地方
const POS_KEY = 'tongye-thread-pos'
const stageEl = ref(null)
const position = ref(null)
const dragging = ref(false)
let drag = null

function clamp(p) {
  const el = stageEl.value
  const w = el?.offsetWidth || Math.min(360, window.innerWidth - 24)
  const h = el?.offsetHeight || 360
  const left = Math.min(Math.max(10, p.left), Math.max(10, window.innerWidth - w - 10))
  const top = Math.min(Math.max(10, p.top), Math.max(10, window.innerHeight - Math.min(h, 120) - 10))
  return { left: Math.round(left), top: Math.round(top) }
}

function restore() {
  try {
    const saved = JSON.parse(localStorage.getItem(POS_KEY) || '')
    if (Number.isFinite(saved?.left) && Number.isFinite(saved?.top)) return clamp(saved)
  } catch { /* 没有历史位置就用默认 */ }
  const w = stageEl.value?.offsetWidth || Math.min(360, window.innerWidth - 24)
  return clamp({ left: window.innerWidth - w - 24, top: 92 })
}

function onResize() {
  if (position.value) position.value = clamp(position.value)
}

function onPointerDown(event) {
  if (event.button !== 0 || event.target.closest('button')) return
  const el = stageEl.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  position.value = { left: rect.left, top: rect.top }
  drag = { dx: event.clientX - rect.left, dy: event.clientY - rect.top }
  dragging.value = true
  el.setPointerCapture?.(event.pointerId)
  window.addEventListener('pointermove', onPointerMove)
  window.addEventListener('pointerup', onPointerUp)
  window.addEventListener('pointercancel', onPointerUp)
  event.preventDefault()
}

function onPointerMove(event) {
  if (!drag) return
  position.value = clamp({ left: event.clientX - drag.dx, top: event.clientY - drag.dy })
}

function onPointerUp() {
  if (!drag) return
  drag = null
  dragging.value = false
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
  if (position.value) {
    try { localStorage.setItem(POS_KEY, JSON.stringify(position.value)) } catch { /* 隐私模式下不记住 */ }
  }
}

onMounted(async () => {
  await nextTick()
  position.value = restore()
  window.addEventListener('resize', onResize)
})
onBeforeUnmount(() => {
  window.removeEventListener('pointermove', onPointerMove)
  window.removeEventListener('pointerup', onPointerUp)
  window.removeEventListener('pointercancel', onPointerUp)
  window.removeEventListener('resize', onResize)
})

const visible = computed(() => {
  const present = new Set(props.threads.map((t) => t.character_id))
  return props.characters.filter((c) => present.has(c.id) || props.subscribed.includes(c.id))
})
const active = computed(() => props.characters.find((c) => c.id === props.activeId) || null)
const thread = computed(() => props.threads.find((t) => t.character_id === props.activeId) || null)

watch(visible, (list) => {
  if (props.activeId && list.some((c) => c.id === props.activeId)) return
  const first = list.find((c) => props.subscribed.includes(c.id)) || list[0]
  if (first) emit('update:activeId', first.id)
}, { immediate: true })

// 换人或来了新消息，视线直接落到最新那句，不用自己往下扒拉
watch(() => `${props.activeId}:${thread.value?.items?.length || 0}`, async () => {
  await nextTick()
  if (listEl.value) listEl.value.scrollTop = listEl.value.scrollHeight
})

function badge(item) {
  if (item.mode === 'safety') return '安全提示'
  if (item.mode === 'demo') return '演示回应'
  if (item.card) return '脚本动作'
  return item.source === 'summon' ? '召唤回应' : '模型回应'
}

async function submit() {
  const text = draft.value.trim()
  if (!text || !props.activeId || sending.value) return
  sending.value = true
  try {
    await emit('send', { characterId: props.activeId, text })
    draft.value = ''
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <aside
    ref="stageEl"
    class="buddy-stage"
    :class="{ dragging }"
    :style="position ? { left: position.left + 'px', top: position.top + 'px' } : { right: '24px', top: '92px' }"
  >
    <header class="stage-head" title="按住这里拖动窗口" @pointerdown="onPointerDown">
      <span class="stage-grip" aria-hidden="true"></span>
      <b>伙伴线程</b>
      <small>拖动标题栏移动 · 不写入正文</small>
      <button class="mini" title="收起线程" @pointerdown.stop @click="emit('close')">×</button>
    </header>

    <div class="buddy-rail">
      <button
        v-for="c in visible"
        :key="c.id"
        class="buddy-av"
        :class="{ on: c.id === activeId }"
        :style="{ '--rc': c.color || '#8b7a6b' }"
        :title="'切换到 ' + c.name"
        @click="emit('update:activeId', c.id)"
      >
        <span>{{ c.avatar || c.name?.slice(0, 1) }}</span>
        <small>{{ c.name }}</small>
      </button>
      <p v-if="!visible.length" class="stage-empty">还没有伙伴在场。订阅角色，或在日记里 @ 一位。</p>
    </div>

    <template v-if="active">
      <div class="stage-actions">
        <button class="btn small pri" :disabled="busy" @click="emit('summon', active.id)">
          {{ busy ? '正在出场…' : '召唤 ' + active.name }}
        </button>
        <span>{{ active.tag || active.category }}</span>
      </div>

      <div ref="listEl" class="thread-list">
        <p v-if="!thread?.items?.length" class="stage-empty">
          {{ active.name }} 还没说话。写一句后 @ 他，或者点上面的召唤。
        </p>
        <div
          v-for="item in thread?.items || []"
          :key="item.id"
          class="thread-line"
          :class="[item.role, item.source]"
        >
          <div v-if="item.role === 'user'" class="t-user">
            <span class="t-name">我</span>
            <p>{{ item.content }}</p>
          </div>
          <div v-else class="t-bot" :style="{ '--rc': active.color || '#8b7a6b' }">
            <span class="t-av">{{ active.avatar || active.name?.slice(0, 1) }}</span>
            <div class="t-main">
              <div class="t-meta">
                <b>{{ active.name }}</b>
                <small>{{ badge(item) }}</small>
              </div>
              <p v-if="item.quoted" class="t-quote">↳ {{ item.quoted }}</p>
              <p class="t-text">{{ item.content }}</p>
              <div v-if="item.card" class="t-card" :class="'k-' + item.card.kind">
                <b>{{ item.card.title }}</b>
                <p>{{ item.card.text }}</p>
                <span v-for="(v, k) in item.card.data || {}" :key="k" class="t-chip">{{ k }} · {{ v }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <form class="stage-compose" @submit.prevent="submit">
        <textarea
          v-model="draft"
          rows="2"
          :placeholder="'在这条线程里再问 ' + active.name + ' 一句（明确邀请才会回应）'"
          @keydown.enter.exact.prevent="submit"
        ></textarea>
        <button class="btn small pri" :disabled="sending || !draft.trim()">发给 {{ active.name }}</button>
      </form>
    </template>
  </aside>
</template>
