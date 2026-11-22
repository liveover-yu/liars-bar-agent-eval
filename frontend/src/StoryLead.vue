<script setup lang="ts">
defineProps<{ text: string }>()
</script>

<template>
  <p class="lead">
    <span class="transcript">{{ text }}</span>
    <span aria-hidden="true"><template v-for="(glyph, i) in text" :key="i"><br v-if="glyph === '\n'"><span v-else class="typed" :style="{ '--i': i }">{{ glyph }}</span></template></span>
  </p>
</template>
