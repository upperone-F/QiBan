<script setup>
import { ref } from 'vue'
import { RouterView } from 'vue-router'
import AppSidebar from './components/AppSidebar.vue'
import { useToast } from './composables/useToast'

const mobileOpen = ref(false)
const { toasts, dismiss } = useToast()
</script>

<template>
  <div class="app-shell" :class="{ 'sidebar-open': mobileOpen }">
    <AppSidebar @navigate="mobileOpen = false" />

    <button class="mobile-toggle" aria-label="打开侧边栏" @click="mobileOpen = !mobileOpen">☰</button>
    <div v-if="mobileOpen" class="mobile-scrim" @click="mobileOpen = false"></div>

    <div class="content-shell">
      <main><RouterView /></main>
      <footer>栖伴 · 写在自己的本子上</footer>
    </div>

    <div class="toast-stack" role="status" aria-live="polite">
      <button
        v-for="t in toasts" :key="t.id" class="toast" :class="t.kind"
        title="点一下关掉" @click="dismiss(t.id)"
      >{{ t.text }}</button>
    </div>
  </div>
</template>
