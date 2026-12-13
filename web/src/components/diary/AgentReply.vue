<script setup>
import { computed, ref } from 'vue'

const props = defineProps({ reply: { type: Object, required: true } })
const emit = defineEmits(['delete', 'regenerate'])
const open = ref(true)

const name = computed(() => props.reply.character?.name || '伙伴')
const avatar = computed(() => props.reply.character?.avatar || name.value.slice(0, 1))
const color = computed(() => props.reply.character?.color || '#8b7a6b')
const badge = computed(() => (
  props.reply.mode === 'safety' ? '安全提示' :
  props.reply.mode === 'demo' ? '演示回应' :
  props.reply.card ? '脚本动作' :
  props.reply.source === 'summon' ? '召唤回应' : '模型回应'
))
</script>

<template>
  <div class="reply" :class="{ folded: !open, loading: reply.loading, error: reply.error }" :style="{ '--rc': color }">
    <div class="rhead">
      <span class="rav">{{ avatar }}</span>
      <b>{{ name }}</b>
      <small>{{ reply.character?.tag || '' }}</small>
      <span class="rbadge">{{ badge }}</span>
      <span class="racts">
        <button class="mini act" :data-icon="open ? '⌄' : '›'" :title="open ? '收起' : '展开'" @click="open = !open"><span class="act-label">{{ open ? '收起' : '展开' }}</span></button>
        <button v-if="!reply.loading" class="mini act" data-icon="↻" title="重新生成" @click="emit('regenerate', reply.id)"><span class="act-label">重来</span></button>
        <button v-if="!reply.loading" class="mini act danger" data-icon="×" title="删除留言" @click="emit('delete', reply.id)"><span class="act-label">删除</span></button>
      </span>
    </div>
    <div v-if="reply.loading" class="rtyping">{{ name }} 正在写下回应……</div>
    <div v-else-if="reply.error" class="rerror">没写成：{{ reply.error }} <button class="link" @click="emit('regenerate', reply.id)">再试一次</button></div>
    <template v-else>
      <div v-if="open" class="rbody">{{ reply.content }}</div>
      <div v-if="open && reply.card" class="r-card" :class="'k-' + reply.card.kind">
        <b>{{ reply.card.title }}</b>
        <p>{{ reply.card.text }}</p>
        <span v-for="(v, k) in reply.card.data || {}" :key="k" class="r-chip">{{ k }} · {{ v }}</span>
      </div>
      <div v-if="!open" class="rsummary">{{ String(reply.content || '').slice(0, 24) }}…</div>
    </template>
  </div>
</template>
