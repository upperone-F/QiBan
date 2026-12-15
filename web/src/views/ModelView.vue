<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { api } from '../api'

const hub = ref({ providers: [], purposes: {}, configs: [], routes: {}, active: {}, envReady: false })
const err = ref('')
const note = ref('')
const testing = ref('')
const results = ref({})
const form = ref(null)
const formEl = ref(null)
const nameInput = ref(null)
const saving = ref(false)

const emptyForm = () => ({ id: '', name: '', provider: 'deepseek', base_url: '', api_key: '', model: '' })

// 每个用途在做什么，说人话
const PURPOSE_HINT = {
  reply: '日记里 @ 角色时的回应',
  build: '把手账排成版面',
  letter: '角色主动写来的信',
}

const providerOf = (id) => hub.value.providers.find((p) => p.id === id) || { name: '自定义', models: [], needKey: true }

const editing = computed(() => Boolean(form.value && form.value.id))
const hintModels = computed(() => (form.value ? providerOf(form.value.provider).models : []))

function usedBy(id) {
  return Object.entries(hub.value.routes || {})
    .filter(([k, v]) => v === id && k !== 'default')
    .map(([k]) => hub.value.purposes[k] || k)
}

function isDefault(id) {
  return (hub.value.routes || {}).default === id
}

/** 实际正在用这套的用途（含没显式指定、被「自动」选中的）。 */
function activeFor(id) {
  return Object.entries(hub.value.active || {})
    .filter(([, v]) => v && String(v.id) === String(id))
    .map(([k]) => hub.value.purposes[k] || k)
}

/** 被「自动」选中的用途：没单独指定，但默认或第一套落到了它身上。 */
function autoBy(id) {
  const explicit = new Set(usedBy(id))
  return activeFor(id).filter((label) => !explicit.has(label))
}

/** 这套配置齐不齐：地址、模型名、必要时的密钥。 */
function ready(cfg) {
  if (!String(cfg.base_url || '').trim()) return false
  if (!String(cfg.model || '').trim()) return false
  return Boolean(cfg.apiKey) || !providerOf(cfg.provider).needKey
}

function setHub(data) {
  if (!data) return
  hub.value = {
    providers: data.providers || [],
    purposes: data.purposes || {},
    configs: data.configs || [],
    routes: data.routes || {},
    active: data.active || {},
    envReady: Boolean(data.envReady),
  }
}

async function load() {
  try {
    setHub(await api.models())
  } catch (e) {
    err.value = '读不到模型配置：' + e.message
  }
}

function pick(providerId) {
  const p = providerOf(providerId)
  form.value.provider = providerId
  if (p.baseUrl) form.value.base_url = p.baseUrl
  if (p.models.length && !p.models.includes(form.value.model)) form.value.model = p.models[0]
}

function startNew() {
  form.value = emptyForm()
  pick('deepseek')
}

function startEdit(cfg) {
  form.value = {
    id: cfg.id, name: cfg.name, provider: cfg.provider,
    base_url: cfg.base_url, api_key: '', model: cfg.model,
  }
  note.value = ''
}

/** 打开表单后把它滚到眼前并聚焦名字框——否则表单在页面最底下，看着像点了没反应。 */
async function openForm(cfg) {
  if (cfg) startEdit(cfg)
  else startNew()
  err.value = ''
  note.value = ''
  await nextTick()
  formEl.value?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  nameInput.value?.focus()
}

function closeForm() {
  form.value = null
  err.value = ''
}

async function save() {
  if (saving.value) return
  saving.value = true
  err.value = ''
  note.value = ''
  try {
    const body = { ...form.value }
    if (editing.value) {
      if (!body.api_key) body.api_key = '••'   // 没重填就保留原来的 key
      setHub(await api.updateModel(body.id, body))
      note.value = '改好了。'
    } else {
      setHub(await api.createModel(body))
      note.value = '加好了。往下翻能看到它，点「测一下」确认能连通。'
    }
    form.value = null
  } catch (e) {
    err.value = '没存上：' + e.message
  } finally {
    saving.value = false
  }
}

async function remove(cfg) {
  if (!window.confirm(`删掉「${cfg.name}」？分给它的用途会改用别的模型。`)) return
  try {
    setHub(await api.deleteModel(cfg.id))
    if (form.value && form.value.id === cfg.id) form.value = null
    const next = { ...results.value }
    delete next[cfg.id]
    results.value = next
  } catch (e) {
    err.value = '没删掉：' + e.message
  }
}

async function route(purpose, configId) {
  try {
    setHub(await api.routeModel({ purpose, config_id: configId }))
  } catch (e) {
    err.value = '没分配成功：' + e.message
  }
}

async function test(cfg) {
  if (testing.value) return
  testing.value = cfg.id
  try {
    results.value = { ...results.value, [cfg.id]: await api.testModel(cfg.id) }
  } catch (e) {
    results.value = { ...results.value, [cfg.id]: { ok: false, error: e.message } }
  } finally {
    testing.value = ''
  }
}

async function importEnv() {
  try {
    setHub(await api.importEnvModel())
    note.value = '已把 .env 里那套导进来。'
  } catch (e) {
    err.value = '导入失败：' + e.message
  }
}

onMounted(load)
</script>

<template>
  <div class="page model-page">
    <header class="model-top">
      <h1 class="ddate">模型</h1>
      <p class="lead">配你自己的模型。可以存好几套，随时切换；角色回应、手账排版、角色回信可以各用各的。密钥只存在你这台电脑上，页面上只显示打码后的样子。</p>
    </header>

    <p v-if="err && !form" class="alert">{{ err }}</p>
    <p v-if="note" class="letter-note">{{ note }}</p>

    <!-- 表单放在最上面：点「＋ 加一套」后一眼就能看到，不用往下翻 -->
    <section v-if="form" ref="formEl" class="model-panel model-form">
      <div class="model-panel-head">
        <h3>{{ editing ? '改这套' : '加一套模型' }}</h3>
        <button class="mini" @click="closeForm">收起</button>
      </div>

      <p v-if="err" class="alert">{{ err }}</p>

      <div class="model-field">
        <span class="model-label">供应商</span>
        <div class="model-providers">
          <button
            v-for="p in hub.providers" :key="p.id" type="button"
            :class="{ on: form.provider === p.id }" @click="pick(p.id)"
          >{{ p.name }}</button>
        </div>
        <p class="model-help">选预设会自动填好接口地址；模型名和密钥还得你自己填。</p>
      </div>

      <div class="model-grid">
        <label class="model-field">
          <span class="model-label">名字</span>
          <input ref="nameInput" v-model="form.name" type="text" placeholder="随便起，方便你认" />
        </label>
        <label class="model-field">
          <span class="model-label">模型名</span>
          <input v-model="form.model" type="text" :list="'models-' + form.provider" placeholder="deepseek-chat" />
          <datalist :id="'models-' + form.provider">
            <option v-for="m in hintModels" :key="m" :value="m" />
          </datalist>
        </label>
      </div>

      <label class="model-field">
        <span class="model-label">接口地址</span>
        <input v-model="form.base_url" type="text" placeholder="https://api.xxx.com/v1" />
      </label>

      <label class="model-field">
        <span class="model-label">
          密钥
          <i v-if="!providerOf(form.provider).needKey" class="model-opt">可留空</i>
        </span>
        <input
          v-model="form.api_key" type="password" autocomplete="off"
          :placeholder="editing ? '不重填就保留原来的' : (providerOf(form.provider).needKey ? 'sk-…' : '本地模型不用填')"
        />
      </label>

      <div class="model-form-foot">
        <button class="btn accent" :disabled="saving" @click="save">{{ saving ? '保存中…' : '保存' }}</button>
        <button class="btn" @click="closeForm">取消</button>
        <span class="model-help">存好之后点「测一下」确认能连通。</span>
      </div>
    </section>

    <section class="model-panel">
      <div class="model-panel-head">
        <h3>现在在用</h3>
        <span class="model-eyebrow">{{ hub.configs.length }} 套配置</span>
      </div>
      <div class="model-uses">
        <div v-for="(label, key) in hub.purposes" :key="key" class="model-use" :class="{ off: !hub.active[key] }">
          <span class="model-use-label">{{ label }}</span>
          <template v-if="hub.active[key]">
            <b>{{ hub.active[key].model }}</b>
            <small>
              <i class="model-dot" />
              {{ hub.active[key].name }}<i v-if="hub.active[key].source === 'env'">（.env 兜底）</i>
            </small>
          </template>
          <span v-else class="model-none">还没有可用模型</span>
          <span class="model-use-hint">{{ PURPOSE_HINT[key] }}</span>
        </div>
      </div>
    </section>

    <section class="model-panel">
      <div class="model-panel-head">
        <h3>已配置的模型</h3>
        <button class="btn small accent" @click="openForm()">＋ 加一套</button>
      </div>

      <div v-if="!hub.configs.length" class="model-empty">
        <p>还没有配置。</p>
        <template v-if="hub.envReady">
          <p>现在用的是 <b>.env</b> 里那套，可以把它导进来从这里管。</p>
          <button class="btn small" @click="importEnv">导入 .env 那套</button>
        </template>
        <template v-else>
          <p>加一套才能用真模型。</p>
        </template>
      </div>

      <article
        v-for="cfg in hub.configs" :key="cfg.id" class="model-card"
        :class="{ live: activeFor(cfg.id).length || isDefault(cfg.id), short: !ready(cfg) }"
      >
        <header class="model-card-head">
          <div class="model-title">
            <b>{{ cfg.name }}</b>
            <small>{{ providerOf(cfg.provider).name }} · {{ cfg.model }}</small>
          </div>
          <div class="model-tags">
            <span v-if="isDefault(cfg.id)" class="model-tag">默认</span>
            <span v-for="p in usedBy(cfg.id)" :key="p" class="model-tag">{{ p }}</span>
            <span v-for="p in autoBy(cfg.id)" :key="'auto-' + p" class="model-tag ghost">{{ p }} · 自动</span>
            <span v-if="!ready(cfg)" class="model-tag warn">没填全</span>
          </div>
        </header>

        <dl class="model-meta">
          <div>
            <dt>地址</dt>
            <dd>{{ cfg.base_url }}</dd>
          </div>
          <div>
            <dt>密钥</dt>
            <dd>{{ cfg.apiKey || '不需要' }}</dd>
          </div>
        </dl>

        <p v-if="results[cfg.id]" class="model-result" :class="{ bad: !results[cfg.id].ok }">
          <template v-if="results[cfg.id].ok">
            连通了 · {{ results[cfg.id].latencyMs }}ms · 回「{{ results[cfg.id].sample }}」
          </template>
          <template v-else>连不上：{{ results[cfg.id].error }}</template>
        </p>

        <div class="model-actions">
          <button class="mini" :disabled="testing === cfg.id" @click="test(cfg)">
            {{ testing === cfg.id ? '测试中…' : '测一下' }}
          </button>
          <button class="mini" @click="openForm(cfg)">改</button>
          <button class="mini danger" @click="remove(cfg)">删</button>
        </div>
      </article>
    </section>

    <section class="model-panel">
      <div class="model-panel-head">
        <h3>哪个用途用哪套</h3>
        <span class="model-eyebrow">改完立刻生效</span>
      </div>

      <div class="model-routes">
        <label v-for="(label, key) in hub.purposes" :key="key" class="model-route">
          <span class="model-route-text">
            <b>{{ label }}</b>
            <small>{{ PURPOSE_HINT[key] }}</small>
          </span>
          <select :value="hub.routes[key] || ''" @change="route(key, $event.target.value)">
            <option value="">自动（跟默认 / 第一套）</option>
            <option v-for="c in hub.configs" :key="c.id" :value="c.id">{{ c.name }} · {{ c.model }}</option>
          </select>
        </label>

        <label class="model-route">
          <span class="model-route-text">
            <b>默认</b>
            <small>没单独指定的用途跟它走</small>
          </span>
          <select :value="hub.routes.default || ''" @change="route('default', $event.target.value)">
            <option value="">不设默认</option>
            <option v-for="c in hub.configs" :key="c.id" :value="c.id">{{ c.name }} · {{ c.model }}</option>
          </select>
        </label>
      </div>

      <p class="hint">「自动」= 没单独指定的用途跟默认走；没设默认就用列表里第一套可用的。</p>
    </section>
  </div>
</template>
