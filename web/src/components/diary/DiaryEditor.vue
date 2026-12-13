<script setup>
import { computed, nextTick, ref } from 'vue'
import UserBlock from './UserBlock.vue'
import AgentReply from './AgentReply.vue'

const props = defineProps({
  blocks: { type: Array, required: true },
  replies: { type: Array, default: () => [] },
  characters: { type: Array, default: () => [] },
  subscribed: { type: Array, default: () => [] },
})
const emit = defineEmits(['update:blocks', 'mention', 'delete-reply', 'regenerate', 'change', 'remove-block', 'split'])

const pending = ref({})
const blockRefs = ref({})

function setRef(id, el) { if (el) blockRefs.value[id] = el }

// 提示落在第一条还没写的横线上，目光自然从上往下走
const firstEmpty = computed(() => props.blocks.findIndex((b) => !String(b.content || '').trim()))

function newBlock(content = '') {
  return { id: 'u-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 6), type: 'user', content }
}

// 末尾始终留一条空横线，光标有落点，不需要点“再加一段”
function withTrailingLine(next) {
  const last = next[next.length - 1]
  if (!last || String(last.content || '').trim()) return [...next, newBlock()]
  return next
}

function updateBlock(id, content) {
  const next = props.blocks.map((b) => b.id === id ? { ...b, content } : b)
  emit('update:blocks', withTrailingLine(next))
}

// 回车换行：光标后的字挪到新的一行，并直接聚焦
async function nextLine({ blockId, value, caret }) {
  const idx = props.blocks.findIndex((b) => b.id === blockId)
  if (idx < 0) return
  const before = value.slice(0, caret)
  const after = value.slice(caret)
  const line = newBlock(after)
  const next = props.blocks.map((b, i) => i === idx ? { ...b, content: before } : b)
  next.splice(idx + 1, 0, line)
  emit('update:blocks', next)
  emit('split', { blockId, nextId: line.id, before, after })
  emit('change')
  await nextTick()
  blockRefs.value[line.id]?.focus()
}

function choose({ blockId, char, text }) {
  // 标记已经由输入框在原 @ 位置插入；这里只登记同一段的邀请名单
  const list = pending.value[blockId] || []
  if (!list.some((c) => c.id === char.id)) list.push(char)
  pending.value[blockId] = list
  if (typeof text === 'string') {
    const next = props.blocks.map((b) => b.id === blockId ? { ...b, content: text } : b)
    emit('update:blocks', withTrailingLine(next))
  }
  emit('change')
}

// 键盘整块删除 @ 标记时，文本已由输入框更新，这里只同步邀请名单
function forgetMention({ blockId, charId }) {
  const list = (pending.value[blockId] || []).filter((c) => c.id !== charId)
  if (list.length) pending.value[blockId] = list
  else delete pending.value[blockId]
  emit('change')
}

function cleanText(text, chars) {
  let out = String(text || '')
  for (const char of chars) out = out.split('@' + char.name).join('')
  return out.replace(/[ \t]{2,}/g, ' ').replace(/[ \t]+([，。！？；、,.!?;:])/g, '$1').trim()
}

function dropPending(blockId, charId) {
  const current = pending.value[blockId] || []
  const target = current.find((c) => c.id === charId)
  const list = current.filter((c) => c.id !== charId)
  const block = props.blocks.find((b) => b.id === blockId)
  if (block && target) updateBlock(blockId, cleanText(block.content, [target]))
  pending.value[blockId] = list
  if (!list.length) delete pending.value[blockId]
  emit('change')
}

function cancelInvite(blockId) {
  const block = props.blocks.find((b) => b.id === blockId)
  const chars = pending.value[blockId] || []
  if (block) updateBlock(blockId, cleanText(block.content, chars).replace(/@\s*$/, '').trim())
  delete pending.value[blockId]
  emit('change')
}

function confirmInvite(blockId) {
  const block = props.blocks.find((b) => b.id === blockId)
  const chars = pending.value[blockId] || []
  if (!block || !chars.length) return
  const text = cleanText(block.content, chars).replace(/@[^\s@]+/g, '').trim()
  delete pending.value[blockId]
  updateBlock(blockId, text)
  emit('mention', { blockId, char: chars[0], characters: chars, text })
  emit('change')
}

function openMenu() {
  // 光标在哪一行就在哪一行邀请；没有落点时才退回最后一条写了字的横线
  const focused = Object.entries(blockRefs.value).find(([, r]) => r?.isFocused?.())
  let ref = focused?.[1]
  let caret = ref?.caret?.()
  if (!ref) {
    const last = [...props.blocks].reverse().find((b) => String(b.content || '').trim())
    const id = last?.id ?? props.blocks[props.blocks.length - 1]?.id
    ref = blockRefs.value[id]
    caret = String(last?.content || '').length
  }
  ref?.openMenu?.(caret)
}

defineExpose({ openMenu })
</script>

<template>
  <div class="paper">
    <div class="paper-rule" aria-hidden="true"></div>
    <div class="diary-editor">
      <div v-for="(block, i) in blocks" :key="block.id" class="block-wrap">
        <UserBlock
          :ref="(el) => setRef(block.id, el)"
          :block="block"
          :characters="characters"
          :subscribed="subscribed"
          :mentioned="pending[block.id] || []"
          :show-placeholder="i === firstEmpty"
          @update="(v) => updateBlock(block.id, v)"
          @mention="choose"
          @unmention="forgetMention"
          @next="nextLine"
          @change="emit('change')"
        />

        <div v-if="pending[block.id]?.length" class="invite-bar">
          <span class="iv-label">同一段邀请：</span>
          <span
            v-for="char in pending[block.id]"
            :key="char.id"
            class="iv-chip"
            :style="{ '--rc': char.color }"
          >
            <i>{{ char.avatar }}</i>{{ char.name }}
            <button class="mini" :title="'移除 ' + char.name" @click="dropPending(block.id, char.id)">×</button>
          </span>
          <button class="btn small pri" @click="confirmInvite(block.id)">邀请回应</button>
          <button class="mini" @click="cancelInvite(block.id)">取消</button>
        </div>

        <AgentReply
          v-for="reply in replies.filter((r) => r.reply_to_block_id === block.id)"
          :key="reply.id"
          :reply="reply"
          @delete="(id) => emit('delete-reply', id)"
          @regenerate="(id) => emit('regenerate', id)"
        />
      </div>
    </div>
    <p class="paper-hint">回车换到下一行 · 输入 @ 邀请角色 · Shift + 回车段内换行</p>
  </div>
</template>
