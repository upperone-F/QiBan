<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { useToast } from '../composables/useToast'

const router = useRouter()
const { toast, toastError } = useToast()

const items = ref([])
const roster = ref([])
const err = ref('')
const loading = ref(false)
const writing = ref(false)
const form = ref({ date: '', character_id: '' })
const note = ref('')
const sched = ref(null)
const saving = ref(false)
const now = ref(Date.now())
let tick = 0
let poll = 0

const FREQS = [
  { n: 1, t: '每天' },
  { n: 2, t: '隔天' },
  { n: 3, t: '每 3 天' },
  { n: 7, t: '每周' },
]

const nextText = computed(() => {
  if (!sched.value) return ''
  if (!sched.value.enabled) return '已暂停'
  if (sched.value.letters >= sched.value.maxLetters) return '回信盒满了，先收起来几封'
  if (!sched.value.waiting) return '等有够旧的日记'
  if (!sched.value.nextDueAt) return '—'
  const due = new Date(sched.value.nextDueAt)
  const mins = Math.round((due.getTime() - now.value) / 60000)
  if (mins <= 0) return '随时（已到点，Agent 正在写）'
  if (mins < 60) return `${mins} 分钟后`
  if (mins < 1440) return `${Math.round(mins / 60)} 小时后`
  return `${Math.round(mins / 1440)} 天后`
})

function label(date) {
  const [y, m, d] = String(date || '').split('-')
  return y ? `${+m} 月 ${+d} 日` : date
}

function since(iso) {
  if (!iso) return ''
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return ''
  const days = Math.floor((Date.now() - then.getTime()) / 86400000)
  if (days <= 0) return '刚刚'
  if (days === 1) return '昨天'
  return `${days} 天前`
}

async function load() {
  loading.value = true
  err.value = ''
  try {
    const res = await api.letters()
    items.value = res.items || []
  } catch (e) {
    err.value = '读不到回信：' + e.message
  } finally {
    loading.value = false
  }
  try {
    sched.value = await api.letterSettings()
  } catch { /* 设置读不到不影响看信 */ }
}

async function patch(body) {
  if (saving.value) return
  saving.value = true
  try {
    sched.value = await api.saveLetterSettings(body)
  } catch (e) {
    toastError('设置没存上：' + e.message)
  } finally {
    saving.value = false
  }
}

async function open(letter) {
  if (letter.read) return
  letter.read = true
  try { await api.readLetter(letter.id) } catch { /* 标不上不影响读 */ }
  window.dispatchEvent(new Event('letters-changed'))
}

async function remove(letter) {
  if (!window.confirm(`把「${letter.title || '这封信'}」收起来？收起来就看不到了。`)) return
  try {
    await api.deleteLetter(letter.id)
    items.value = items.value.filter((x) => x.id !== letter.id)
    window.dispatchEvent(new Event('letters-changed'))
    toast('已收起')
  } catch (e) {
    toastError('没删掉：' + e.message)
  }
}

async function write() {
  if (!form.value.date || writing.value) return
  writing.value = true
  err.value = ''
  note.value = ''
  try {
    const made = await api.writeLetter({ date: form.value.date, character_id: form.value.character_id })
    items.value = [made, ...items.value]
    note.value = `${made.character?.name || '角色'}写好了。`
    toast(`${made.character?.name || '角色'}写好了，在上面`)
    form.value.date = ''
  } catch (e) {
    err.value = '没写成：' + e.message
    toastError('没写成：' + e.message)
  } finally {
    writing.value = false
  }
}

/** 回信是后台 Agent 自己写的：停在这一页也要能等到新信。 */
async function refresh() {
  try {
    const [res, st] = await Promise.all([api.letters(), api.letterSettings()])
    const fresh = res.items || []
    const grew = fresh.length > items.value.length
    items.value = fresh
    sched.value = st
    if (grew) {
      toast('有新的回信')
      window.dispatchEvent(new Event('letters-changed'))
    }
  } catch { /* 后台刷新失败不打扰正在看信的人 */ }
}

onMounted(async () => {
  try { roster.value = (await api.characters()).items || [] } catch { /* 名单读不到就只留自动挑选 */ }
  await load()
  tick = window.setInterval(() => { now.value = Date.now() }, 30000)
  poll = window.setInterval(refresh, 45000)
})

onBeforeUnmount(() => {
  window.clearInterval(tick)
  window.clearInterval(poll)
})
</script>

<template>
  <div class="page letter-page">
    <h1 class="ddate">回信</h1>
    <p class="lead">隔了几天，角色会自己写一封短信给你：引用你某天日记里的一句原话，再说几句自己的话。引用的那句一字不改。不用你点，到点它自己写。</p>

    <p v-if="err" class="alert">{{ err }}</p>
    <p v-else-if="note" class="letter-note">{{ note }}</p>

    <section v-if="sched" class="side-card letter-sched">
      <div class="sched-head">
        <h3>自动回信</h3>
        <label class="sched-switch">
          <input type="checkbox" :checked="sched.enabled" :disabled="saving" @change="patch({ enabled: $event.target.checked })" />
          <span>{{ sched.enabled ? '开着' : '已暂停' }}</span>
        </label>
      </div>

      <div v-if="sched.enabled" class="sched-body">
        <div class="sched-row">
          <span class="sched-label">多久回一封</span>
          <div class="sched-chips">
            <button
              v-for="f in FREQS" :key="f.n" class="mini"
              :class="{ on: sched.everyDays === f.n }" :disabled="saving"
              @click="patch({ everyDays: f.n })"
            >{{ f.t }}</button>
          </div>
        </div>
        <div class="sched-row">
          <span class="sched-label">几点写</span>
          <select :value="sched.hour" :disabled="saving" @change="patch({ hour: +$event.target.value })">
            <option v-for="h in 24" :key="h - 1" :value="h - 1">{{ String(h - 1).padStart(2, '0') }}:00</option>
          </select>
        </div>
        <p class="sched-next">
          下一封：<b>{{ nextText }}</b>
          <span v-if="sched.waiting">· 手里有 {{ sched.waiting }} 篇够旧的日记可以回</span>
        </p>
        <p v-if="sched.lastNote" class="hint">{{ sched.lastNote }}</p>
        <p class="hint">后台要开着才会写；电脑关了错过的那封，下次启动会自动补上。</p>
      </div>
      <p v-else class="hint">暂停后角色不再主动写信。想某天收一封，可以用下面「请角色写一封」。</p>
    </section>

    <p v-if="loading && !items.length" class="hint">正在看有没有回信…</p>

    <div v-if="!items.length && !loading" class="book-empty">
      <b>还没有回信</b>
      <p>回信要等日记写够两天才会来。你也可以现在挑一天，请某个角色写一封。</p>
    </div>
    <section v-for="letter in items" :key="letter.id" class="letter" :class="{ unread: !letter.read }" @click="open(letter)">
      <header class="letter-head">
        <span class="letter-avatar" :style="{ background: letter.character?.color || 'var(--accent)' }">
          {{ letter.character?.avatar || '友' }}
        </span>
        <div class="letter-who">
          <b>{{ letter.character?.name || '角色' }}</b>
          <small>回 {{ label(letter.date) }} 的日记 · {{ since(letter.created_at) }}</small>
        </div>
        <i v-if="!letter.read" class="letter-dot" title="还没读"></i>
      </header>

      <h2 class="letter-title">{{ letter.title }}</h2>

      <blockquote class="letter-quote">
        <small>你写下的</small>
        <p>{{ letter.quote }}</p>
      </blockquote>

      <p class="letter-body">{{ letter.body }}</p>

      <footer class="letter-foot">
        <span class="letter-mode">{{ letter.mode === 'llm' ? '模型写的' : '本地模板' }}</span>
        <button class="mini" @click.stop="router.push('/diary/' + letter.date)">翻回那天</button>
        <button class="mini danger" @click.stop="remove(letter)">收起来</button>
      </footer>
    </section>

    <section class="side-card letter-new">
      <h3>请角色写一封</h3>
      <div class="edit-row">
        <label>回哪一天
          <input v-model="form.date" type="date" />
        </label>
        <label>谁来写
          <select v-model="form.character_id">
            <option value="">按那天的心情自动挑</option>
            <option v-for="c in roster" :key="c.id" :value="c.id">{{ c.name }}</option>
          </select>
        </label>
      </div>
      <div class="side-actions">
        <button class="btn accent" :disabled="!form.date || writing" @click="write">
          {{ writing ? '正在写…' : '写一封' }}
        </button>
      </div>
      <p class="hint">同一篇日记只会有一封回信；不指定角色时，会按那天原话里的情绪词挑一位。</p>
    </section>
  </div>
</template>
