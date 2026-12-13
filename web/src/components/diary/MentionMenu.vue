<script setup>
import { nextTick, ref, watch } from 'vue'

const props = defineProps({
  characters: { type: Array, default: () => [] },
  active: { type: Number, default: 0 },
  up: { type: Boolean, default: false },
  maxHeight: { type: Number, default: 460 },
  showAll: { type: Boolean, default: false },
  subscribedCount: { type: Number, default: 0 },
  filtering: { type: Boolean, default: false },
  mineCount: { type: Number, default: 0 },
})
const emit = defineEmits(['select', 'toggleAll'])
const root = ref(null)

// 键盘上下移动时，把高亮项带进可视区（列表限高后需要）
watch(() => props.active, async () => {
  await nextTick()
  root.value?.querySelector('.mm-item.on')?.scrollIntoView({ block: 'nearest' })
})
</script>

<template>
  <div class="mention-menu" :class="{ up }" :style="{ maxHeight: maxHeight + 'px' }" ref="root">
    <div class="mm-head">
      <span class="mm-title">{{ filtering ? '匹配角色' : (showAll ? '全部角色' : '我的伙伴') }}</span>
      <button v-if="!filtering && subscribedCount > 0" class="mm-toggle" @mousedown.prevent="emit('toggleAll')">
        {{ showAll ? '收起' : '全部 ' + characters.length + ' 位' }}
      </button>
    </div>
    <template v-for="(c, i) in characters" :key="c.id">
      <div v-if="mineCount && i === mineCount" class="mm-divider">其他角色 · 去角色市集订阅可置顶</div>
      <button
        class="mm-item"
        :class="{ on: i === active, 'mm-rest': mineCount > 0 && i >= mineCount }"
        @mousedown.prevent="emit('select', c)"
      >
        <span class="mm-av" :style="{ background: c.color || '#b08' }">{{ c.avatar || c.name[0] }}</span>
        <span class="mm-tx"><b>{{ c.name }}</b><small>{{ c.tag || '伙伴' }}</small></span>
      </button>
    </template>
    <div v-if="!characters.length" class="mm-empty">没有匹配的角色</div>
  </div>
</template>
