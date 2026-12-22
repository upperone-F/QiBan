<script setup>
import { computed, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api'

const router = useRouter()
const step = ref(1)
const err = ref('')
const saving = ref(false)

const form = reactive({
  name: '', avatar: '', color: '#B07C88', intro: '', tag: '', category: '陪伴聊天',
  style: '', persona: '', interaction: '', tools: [],
  memory: { enabled: false }, temperature: 0.8, scriptText: '{\n  "onSummon": [],\n  "onMention": []\n}',
})

const presets = {
  blank: { label: '空白', tools: [], script: { onSummon: [], onMention: [] } },
  ledger: {
    label: '记账员', tools: ['bookkeeping.add', 'bookkeeping.balance'],
    script: {
      onSummon: [
        { op: 'await', tool: 'bookkeeping.balance', as: 'ledger' },
        { op: 'card', kind: 'ledger', title: '账本小结', text: '{{ledger.text}}', data: {} },
      ],
      onMention: [
        { op: 'await', tool: 'bookkeeping.add', as: 'ledger' },
        { op: 'print', text: '{{ledger.text}}' },
      ],
    },
  },
  weather: {
    label: '天气提醒', tools: ['weather'],
    script: {
      onSummon: [
        { op: 'await', tool: 'weather', as: 'w' },
        { op: 'print', text: '{{w.summary}}' },
        { op: 'card', kind: 'weather', title: '今天怎么穿', text: '{{w.outfit}}', data: { 气温: '{{w.temp}}' } },
      ],
      onMention: [{ op: 'print', text: '我看到了你写的这一段：{{text}}' }],
    },
  },
  tutor: {
    label: '日记家教', tools: [],
    script: {
      onMention: [{ op: 'llm', instruction: '针对这一段给一条具体建议，不超过 80 字，不改写原文。', text: '{{text}}' }],
      onSummon: [{ op: 'print', text: '把想练习的段落写在日记里，再 @我一次。' }],
    },
  },
}

const toolList = [
  'diary.recent', 'diary.today', 'mood', 'datetime', 'weather',
  'memory.search', 'memory.list', 'bookkeeping.add', 'bookkeeping.balance',
  'sticker.pick', 'timer.due',
]

const script = computed(() => {
  try { return JSON.parse(form.scriptText) } catch { return null }
})

function applyPreset(key) {
  const preset = presets[key]
  form.tools = [...preset.tools]
  form.scriptText = JSON.stringify(preset.script, null, 2)
  err.value = ''
}

function toggleTool(tool) {
  form.tools = form.tools.includes(tool)
    ? form.tools.filter((t) => t !== tool) : [...form.tools, tool]
}

function next() {
  err.value = ''
  if (step.value === 1 && !form.name.trim()) err.value = '先给角色起个名字'
  if (step.value === 2 && !form.persona.trim()) err.value = '写两三句人格，角色才知道自己是谁'
  if (step.value === 3 && (!script.value || typeof script.value !== 'object')) err.value = '脚本要是合法的 JSON'
  if (err.value) return
  step.value = Math.min(3, step.value + 1)
}

async function save() {
  // 步骤条可以随便跳着改，但交出去之前该填的还得填
  if (!form.name.trim()) { err.value = '先给角色起个名字'; step.value = 1; return }
  if (!form.persona.trim()) { err.value = '写两三句人格，角色才知道自己是谁'; step.value = 2; return }
  if (!script.value) { err.value = '脚本还不是合法 JSON'; step.value = 3; return }
  saving.value = true
  err.value = ''
  try {
    await api.createCharacter({
      name: form.name, avatar: form.avatar, color: form.color, intro: form.intro,
      tag: form.tag, category: form.category, style: form.style, persona: form.persona,
      interaction: form.interaction, tools: form.tools, memory: form.memory,
      temperature: Number(form.temperature), script: script.value,
    })
    router.push('/characters')
  } catch (e) { err.value = e.message }
  finally { saving.value = false }
}
</script>

<template>
  <div class="page studio-page">
    <h1>自建角色</h1>
    <p class="lead">三步就好：先定人设，再挑能力，最后排一小段脚本。脚本只使用白名单工具，不会执行任意代码。</p>

    <div class="studio-steps">
      <button v-for="n in 3" :key="n" :class="{ on: step === n, done: step > n }" @click="step = n">
        {{ ['', '人设', '能力', '脚本'][n] }}
      </button>
    </div>

    <section v-if="step === 1" class="studio-form">
      <label>名字 <input v-model="form.name" placeholder="例如：夜航员" /></label>
      <label>头像字 <input v-model="form.avatar" maxlength="2" placeholder="夜" /></label>
      <label>颜色 <input v-model="form.color" type="color" /></label>
      <label>一句话介绍 <input v-model="form.intro" placeholder="陪你把夜里想到的事说清楚" /></label>
      <label>标签 <input v-model="form.tag" placeholder="夜谈陪伴" /></label>
      <label>分类
        <select v-model="form.category">
          <option>陪伴聊天</option><option>生活助手</option><option>学习知识</option>
        </select>
      </label>
    </section>

    <section v-else-if="step === 2" class="studio-form">
      <label>人格（角色是谁） <textarea v-model="form.persona" rows="4" placeholder="你是……你只回应被邀请的那一段……"></textarea></label>
      <label>说话风格 <textarea v-model="form.style" rows="2"></textarea></label>
      <label>互动规则 <textarea v-model="form.interaction" rows="2"></textarea></label>
      <label>温度 <input v-model.number="form.temperature" type="range" min="0" max="1.2" step="0.1" /></label>
      <label class="check"><input v-model="form.memory.enabled" type="checkbox" /> 允许读取用户显式开启的历史记忆</label>
      <div class="tool-picks">
        <b>可用工具</b>
        <button v-for="t in toolList" :key="t" :class="{ on: form.tools.includes(t) }" @click="toggleTool(t)">{{ t }}</button>
      </div>
    </section>

    <section v-else class="studio-form">
      <div class="preset-row">
        <b>从模板开始</b>
        <button v-for="(p, key) in presets" :key="key" class="btn small" @click="applyPreset(key)">{{ p.label }}</button>
      </div>
      <label>脚本 JSON（onSummon 召唤 / onMention @ 邀请）
        <textarea v-model="form.scriptText" rows="14" spellcheck="false" class="code"></textarea>
      </label>
      <p class="hint">动作：await（取工具结果）· print / card（把内容并进线索）· learn（留下记忆）· llm / respond（交给模型写回应）。每个角色每次只出一条回应。模板里用 <code v-pre>{{变量名.字段}}</code> 引用结果。</p>
    </section>

    <p v-if="err" class="alert">{{ err }}</p>
    <div class="studio-foot">
      <button v-if="step > 1" class="btn" @click="step -= 1">上一步</button>
      <button v-if="step < 3" class="btn pri" @click="next">下一步</button>
      <button v-else class="btn pri" :disabled="saving" @click="save">{{ saving ? '正在保存…' : '创建角色' }}</button>
    </div>
  </div>
</template>
