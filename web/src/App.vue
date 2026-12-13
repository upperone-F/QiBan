<script setup>
import { ref } from 'vue'
import { RouterView } from 'vue-router'
import AppSidebar from './components/AppSidebar.vue'

const mobileOpen = ref(false)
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
  </div>
</template>
