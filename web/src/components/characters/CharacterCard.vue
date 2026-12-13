<script setup>
defineProps({ character: { type: Object, required: true } })
</script>

<template>
  <article class="char-card" :style="{ '--cc': character.color || '#8b7a6b' }">
    <div class="char-top">
      <span class="char-av">{{ character.avatar || character.name[0] }}</span>
      <div><b>{{ character.name }}</b><small>{{ character.tag }}</small></div>
    </div>
    <p class="char-intro">{{ character.intro }}</p>
    <p v-if="character.summonText" class="char-summon">召唤时会说：“{{ character.summonText }}”</p>
    <p v-if="character.sample" class="char-sample"><span>演示片段</span>{{ character.sample }}</p>
  </article>
</template>
