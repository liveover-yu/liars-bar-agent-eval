<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import PracticeView from './PracticeView.vue'

const main = ref<HTMLElement | null>(null)
function normalizeEntry() {
  if (location.hash && location.hash !== '#/practice') history.replaceState(history.state, '', '#/practice')
}
onMounted(() => {
  normalizeEntry()
  window.addEventListener('hashchange', normalizeEntry)
})
onUnmounted(() => window.removeEventListener('hashchange', normalizeEntry))
</script>

<template>
  <a class="skip-link" href="#main-content" @click.prevent="main?.focus()">跳到主要内容</a>
  <main id="main-content" ref="main" class="gallery-main" tabindex="-1">
    <PracticeView />
  </main>
</template>
