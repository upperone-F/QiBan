<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'
import { useToast } from '../composables/useToast'
import CharacterCard from '../components/characters/CharacterCard.vue'

const router = useRouter()
const { toast, toastError } = useToast()
const items = ref([])
const subs = ref([])
const category = ref('全部')
const err = ref('')
const busyId = ref('')
const selected = ref('')
const memories = ref([])
const timers = ref([])
const newMemory = ref('')
const newTimer = ref({ text: '', due_date: '' })
const city = ref('')
const profile = ref({ gender: '', age: '', city: '', notes: '' })
const showProfile = ref(false)
const profileSaved = ref(false)
const dossierEl = ref(null)

const today = (() => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
})()

const categories = computed(() => ['全部', ...new Set(items.value.map((c) => c.category || '陪伴聊天'))])
const shown = computed(() => category.value === '全部'
  ? items.value : items.value.filter((c) => (c.category || '陪伴聊天') === category.value))
const dossier = computed(() => items.value.find((c) => c.id === selected.value) || null)

function saveCity() {
  try { localStorage.setItem('tongye-city', city.value.trim()) } catch { /* 隐私模式忽略 */ }
}

async function load() {
  const [a, b, p] = await Promise.allSettled([api.characters(), api.subscriptions(), api.profile()])
  if (a.status === 'fulfilled') items.value = a.value.items || []
  if (b.status === 'fulfilled') subs.value = b.value.items || []
  if (p.status === 'fulfilled') {
    profile.value = p.value.item || profile.value
    if (profile.value.city && !city.value) city.value = profile.value.city
  }
  err.value = [a, b].filter((x) => x.status === 'rejected').map((x) => x.reason.message).join('；')
}

async function saveProfile() {
  try {
    profile.value = (await api.saveProfile(profile.value)).item || profile.value
    if (profile.value.city) { city.value = profile.value.city; saveCity() }
    profileSaved.value = true
    setTimeout(() => { profileSaved.value = false }, 1800)
  } catch (e) { toastError('画像没保存：' + e.message) }
}

async function toggle(id) {
  try {
    const result = await api.toggleSubscription(id)
    subs.value = result.items || []
  } catch (e) { toastError('订阅没改成：' + e.message) }
}

async function summon(id) {
  busyId.value = id
  try {
    await api.summon(id, { date: today, city: city.value.trim() })
    router.push(`/diary/${today}?buddy=${id}`)
  } catch (e) { toastError('召唤失败：' + e.message) }
  finally { busyId.value = '' }
}

async function inspect(id) {
  selected.value = selected.value === id ? '' : id
  if (!selected.value) return
  await refreshDossier(selected.value)
  // 档案在整页最底下，角色多的时候点开什么都看不到——直接滚过去
  await nextTick()
  dossierEl.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

async function addMemory() {
  const id = selected.value
  const text = newMemory.value.trim()
  if (!text || !id) return
  try {
    await api.addMemory(id, { text, kind: 'fact', date: today })
    newMemory.value = ''
    await refreshDossier(id)
    toast('记下了')
  } catch (e) { toastError('没记下：' + e.message) }
}

async function addTimer() {
  if (!newTimer.value.text.trim() || !newTimer.value.due_date || !selected.value) return
  try {
    await api.addTimer(selected.value, newTimer.value)
    newTimer.value = { text: '', due_date: '' }
    await refreshDossier(selected.value)
    toast('提醒加好了')
  } catch (e) { toastError('没加上：' + e.message) }
}

async function refreshDossier(id) {
  const [m, t] = await Promise.allSettled([api.memories(id), api.timers(id)])
  memories.value = m.status === 'fulfilled' ? m.value.items || [] : []
  timers.value = t.status === 'fulfilled' ? t.value.items || [] : []
}

async function removeMemory(id) {
  try {
    await api.deleteMemory(selected.value, id)
    await refreshDossier(selected.value)
  } catch (e) { toastError('没删掉这条记忆：' + e.message) }
}

async function removeTimer(id) {
  try {
    await api.deleteTimer(selected.value, id)
    await refreshDossier(selected.value)
  } catch (e) { toastError('没删掉这条提醒：' + e.message) }
}

onMounted(load)
</script>

<template>
  <div class="page">
    <h1>角色市集</h1>
    <p class="lead">像 Zigi 那样：召唤才出场，@ 才发言。同一页可以请几位角色，各自只回应指向自己的段落。</p>
    <p v-if="err" class="alert">{{ err }}</p>

    <div class="role-toolbar">
      <label>天气城市 <input v-model="city" placeholder="北京" @change="saveCity" /></label>
      <button class="btn small" @click="showProfile = !showProfile">我的画像 · {{ showProfile ? '收起' : '填写' }}</button>
      <router-link class="btn small" to="/studio">＋ 自建角色</router-link>
    </div>

    <section v-if="showProfile" class="role-dossier profile-panel">
      <header><b>我的画像</b><small>只读给角色做个性化建议 · 不写进日记，也不进手账</small></header>
      <div class="dossier-cols">
        <div>
          <h3>基本情况</h3>
          <div class="dossier-form">
            <input v-model="profile.gender" placeholder="性别（可不填）" />
            <input v-model="profile.age" placeholder="年龄（可不填）" />
            <input v-model="profile.city" placeholder="常在城市" />
          </div>
        </div>
        <div>
          <h3>偏好 / 备注</h3>
          <div class="dossier-form">
            <input v-model="profile.notes" placeholder="例如：喜欢简约穿搭，怕早晚温差" @keydown.enter="saveProfile" />
            <button class="btn small pri" @click="saveProfile">{{ profileSaved ? '已保存' : '保存画像' }}</button>
          </div>
        </div>
      </div>
    </section>

    <div class="role-tabs">
      <button v-for="c in categories" :key="c" :class="{ on: category === c }" @click="category = c">{{ c }}</button>
    </div>

    <div class="char-grid">
      <article v-for="c in shown" :key="c.id" class="char-card" :style="{ '--cc': c.color || '#8b7a6b' }">
        <CharacterCard :character="c" />
        <div class="role-actions">
          <button class="btn small" :class="{ on: subs.includes(c.id) }" @click="toggle(c.id)">
            {{ subs.includes(c.id) ? '已订阅' : '订阅' }}
          </button>
          <button class="btn small pri" :disabled="busyId === c.id" @click="summon(c.id)">
            {{ busyId === c.id ? '出场中…' : '召唤到今天' }}
          </button>
          <button class="btn small" @click="inspect(c.id)">{{ selected === c.id ? '收起档案' : '记忆 / 定时' }}</button>
        </div>
      </article>
    </div>

    <section v-if="dossier" ref="dossierEl" class="role-dossier">
      <header><b>{{ dossier.name }} · 档案</b><small>按角色隔离，不进日记正文</small></header>
      <div class="dossier-cols">
        <div>
          <h3>记忆（learn / 账本）</h3>
          <ul v-if="memories.length" class="dossier-list">
            <li v-for="m in memories" :key="m.id">
              <span>{{ m.text }}</span><button class="mini" @click="removeMemory(m.id)">×</button>
            </li>
          </ul>
          <p v-else class="hint">还没有记下什么。</p>
          <div class="dossier-form">
            <input v-model="newMemory" placeholder="手动补一条记忆" @keydown.enter="addMemory" />
            <button class="btn small" @click="addMemory">记下</button>
          </div>
        </div>
        <div>
          <h3>定时提醒</h3>
          <ul v-if="timers.length" class="dossier-list">
            <li v-for="t in timers" :key="t.id">
              <span>{{ t.due_date }} · {{ t.text }}</span><button class="mini" @click="removeTimer(t.id)">×</button>
            </li>
          </ul>
          <p v-else class="hint">角色会在到期那天被召唤时提起。</p>
          <div class="dossier-form">
            <input v-model="newTimer.text" placeholder="提醒内容" />
            <input v-model="newTimer.due_date" type="date" />
            <button class="btn small" @click="addTimer">加提醒</button>
          </div>
        </div>
      </div>
    </section>

    <router-link class="btn" :to="'/diary/' + today">回到今天的日记</router-link>
  </div>
</template>
