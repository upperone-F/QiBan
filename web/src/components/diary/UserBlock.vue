<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import MentionMenu from './MentionMenu.vue'

const props = defineProps({
  block: { type: Object, required: true },
  characters: { type: Array, default: () => [] },
  subscribed: { type: Array, default: () => [] },
  mentioned: { type: Array, default: () => [] },
  showPlaceholder: { type: Boolean, default: false },
})
const emit = defineEmits(['update', 'mention', 'unmention', 'next', 'change'])

const ta = ref(null)
const showMenu = ref(false)
const query = ref('')
const active = ref(0)
const menuUp = ref(false)
const menuMax = ref(460)
const showAll = ref(false)
const LINE = 30

// 按当前行的可用空间决定菜单朝向与高度，保证整个列表落在视口内，
// 不会溢出屏幕把目光带到文末；列表内部自己滚动。
function placeMenu() {
  const el = ta.value
  if (!el) return
  const rect = el.getBoundingClientRect()
  const roomBelow = window.innerHeight - rect.bottom - 6
  const roomAbove = rect.top - 6
  if (roomBelow >= 380 || roomBelow >= roomAbove) {
    menuUp.value = false
    menuMax.value = Math.max(120, Math.min(460, roomBelow))
  } else {
    menuUp.value = true
    menuMax.value = Math.max(120, Math.min(460, roomAbove))
  }
}

// 有输入时跨全部角色精确匹配（Zigi: type @buddy name or title）；
// 没输入时默认只列已订阅的常用角色，订阅为空则退回全部，避免菜单空白。
const matches = computed(() => {
  const q = query.value.toLowerCase().trim()
  const all = props.characters
  if (q) {
    return all.filter((c) => [c.name, c.id, c.tag, c.category].some((v) => String(v || '').toLowerCase().includes(q)))
  }
  const subs = new Set(props.subscribed || [])
  const mine = all.filter((c) => subs.has(c.id))
  if (showAll.value || !mine.length) return all
  const rest = all.filter((c) => !subs.has(c.id))
  return [...mine, ...rest]
})
const subscribedCount = computed(() => {
  const subs = new Set(props.subscribed || [])
  return props.characters.filter((c) => subs.has(c.id)).length
})
const mineCount = computed(() => (!showAll.value && !query.value.trim() && subscribedCount.value) ? subscribedCount.value : 0)

function grow() {
  const el = ta.value
  if (!el) return
  el.style.height = 'auto'
  el.style.height = Math.max(LINE, el.scrollHeight) + 'px'
}

function onInput(e) {
  const value = e.target.value
  const caret = e.target.selectionStart ?? value.length
  const hit = value.slice(0, caret).match(/@([^\s@]{0,12})$/)
  if (hit) { showMenu.value = true; query.value = hit[1]; active.value = 0; placeMenu() }
  else { showMenu.value = false; dropInserted() }
  grow()
  emit('update', value)
  emit('change')
}

// @角色是一个整块标记：光标贴着它时，一次 Backspace / Delete 删除整块
function markerAtCaret(value, caret, dir) {
  let best = null
  for (const char of props.mentioned || []) {
    const token = '@' + char.name
    if (!char.name) continue
    let idx = value.indexOf(token)
    while (idx !== -1) {
      const s = idx
      const e = idx + token.length
      const hit = dir === 'back' ? (caret > s && caret <= e) : (caret >= s && caret < e)
      if (hit && (!best || e - s > best.len)) best = { char, s, e, len: e - s }
      idx = value.indexOf(token, idx + 1)
    }
  }
  if (!best) return null
  // 插入标记时补的空格也一并带走，别留下 "猫 ，它" 这种悬空空格
  if (best.s > 0 && /\s/.test(value[best.s - 1])) best.s -= 1
  else if (dir === 'forward' && best.e < value.length && /\s/.test(value[best.e])) best.e += 1
  return best
}

function eraseMarker(dir) {
  const el = ta.value
  if (!el || el.selectionStart !== el.selectionEnd) return false
  const value = el.value
  const caret = el.selectionStart ?? value.length
  const hit = markerAtCaret(value, caret, dir)
  if (!hit) return false
  const next = value.slice(0, hit.s) + value.slice(hit.e)
  showMenu.value = false
  el.value = next
  el.setSelectionRange(hit.s, hit.s)
  emit('update', next)
  emit('unmention', { blockId: props.block.id, charId: hit.char.id })
  nextTick(() => {
    grow()
    el.focus()
    el.setSelectionRange(hit.s, hit.s)
  })
  return true
}

function onKeydown(e) {
  if (e.key === 'Escape' && showMenu.value) { e.preventDefault(); showMenu.value = false; dropInserted(); return }
  if (e.key === 'Backspace' || e.key === 'Delete') {
    const dir = e.key === 'Backspace' ? 'back' : 'forward'
    if (eraseMarker(dir)) { e.preventDefault(); return }
  }
  if (showMenu.value && matches.value.length) {
    if (e.key === 'ArrowDown') { e.preventDefault(); active.value = (active.value + 1) % matches.value.length; return }
    if (e.key === 'ArrowUp') { e.preventDefault(); active.value = (active.value - 1 + matches.value.length) % matches.value.length; return }
    if (e.key === 'Enter') { e.preventDefault(); pick(matches.value[active.value]); return }
  }
  // 横线本：回车直接换到下一行；Shift+Enter 仍可在同一段内换行
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    const el = ta.value
    const value = el?.value ?? String(props.block.content || '')
    const caret = el?.selectionStart ?? value.length
    showMenu.value = false
    emit('next', { blockId: props.block.id, value, caret })
  }
}

function pick(char) {
  const el = ta.value
  if (!el) return
  const value = el.value
  const caret = el.selectionStart ?? value.length
  const hit = value.slice(0, caret).match(/@([^\s@]{0,12})$/)
  showMenu.value = false
  insertedAt = -1
  if (!hit) return
  // 标记必须落回用户敲 @ 的位置，不能挪到整行末尾
  const at = caret - hit[0].length
  const before = value.slice(0, at)
  const after = value.slice(caret)
  const already = (props.mentioned || []).some((c) => c.id === char.id)
  const piece = already ? '' : (before && !/\s$/.test(before) ? ' ' : '') + '@' + char.name
  const next = before + piece + after
  const caretAfter = at + piece.length
  el.value = next
  el.setSelectionRange(caretAfter, caretAfter)
  emit('update', next)
  emit('mention', { blockId: props.block.id, char, text: next, at })
  nextTick(() => {
    grow()
    el.focus()
    el.setSelectionRange(caretAfter, caretAfter)
  })
}

// 从「@ 邀请角色」按钮进来时，这一行还没有 @，先补一个，点了角色才有落点；
// 最后没选就把补的这个 @ 收回去，不给日记留脏字符。
let insertedAt = -1

function dropInserted() {
  const at = insertedAt
  insertedAt = -1
  const el = ta.value
  if (at < 0 || !el) return
  const value = el.value
  if (value[at] !== '@' || /^@[^\s@]/.test(value.slice(at))) return
  const next = value.slice(0, at) + value.slice(at + 1)
  el.value = next
  emit('update', next)
  emit('change')
}

function openMenu(at) {
  const el = ta.value
  if (!el) return
  const value = el.value
  const caret = Math.min(typeof at === 'number' ? at : (el.selectionStart ?? value.length), value.length)
  const hit = value.slice(0, caret).match(/@([^\s@]{0,12})$/)
  let pos = caret
  if (!hit) {
    const next = value.slice(0, caret) + '@' + value.slice(caret)
    el.value = next
    pos = caret + 1
    insertedAt = caret
    emit('update', next)
    emit('change')
  }
  showMenu.value = true
  query.value = hit ? hit[1] : ''
  active.value = 0
  showAll.value = false
  placeMenu()
  el.focus()
  el.setSelectionRange(pos, pos)
}

function closeMenu() {
  if (!showMenu.value) return
  showMenu.value = false
  dropInserted()
}

function toggleShowAll() {
  showAll.value = !showAll.value
  active.value = 0
  nextTick(() => ta.value?.focus())
}

defineExpose({
  openMenu,
  focus: () => ta.value?.focus(),
  isFocused: () => document.activeElement === ta.value,
  caret: () => ta.value?.selectionStart ?? 0,
})
onMounted(grow)
watch(() => props.block.content, () => nextTick(grow))
</script>

<template>
  <div class="user-block">
    <textarea
      ref="ta"
      class="utext"
      :value="block.content"
      rows="1"
      :placeholder="showPlaceholder ? '顺着横线往下写…' : ''"
      @input="onInput"
      @keydown="onKeydown"
      @blur="closeMenu"
    ></textarea>
    <MentionMenu
      v-if="showMenu"
      :characters="matches"
      :active="active"
      :up="menuUp"
      :max-height="menuMax"
      :show-all="showAll"
      :subscribed-count="subscribedCount"
      :filtering="!!query.trim()"
      :mine-count="mineCount"
      @select="pick"
      @toggle-all="toggleShowAll"
    />
  </div>
</template>
