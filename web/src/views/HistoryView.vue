<script setup>
import { onMounted, ref } from 'vue'
import { api } from '../api'

const items = ref([])
const err = ref('')
const loading = ref(true)

onMounted(async () => {
  try { items.value = (await api.diaries()).items || [] }
  catch (e) { err.value = e.message }
  finally { loading.value = false }
})
</script>

<template>
  <div class="page">
    <h1>历史日记</h1>
    <p v-if="err" class="alert">{{ err }}</p>
    <p v-else-if="loading" class="hint">正在翻本子…</p>
    <p v-else-if="!items.length" class="hint">还没有写过日记。回「写日记」落下第一段吧。</p>
    <div v-else class="history-list">
      <RouterLink v-for="item in items" :key="item.date" class="hist-card" :to="'/diary/' + item.date">
        <span class="hist-date">{{ item.date }}</span>
        <b>{{ item.title || '没有标题的一天' }}</b>
        <span class="hist-preview">{{ item.preview || '（空白）' }}</span>
        <small>{{ item.replyCount }} 条角色回应</small>
      </RouterLink>
    </div>
  </div>
</template>
