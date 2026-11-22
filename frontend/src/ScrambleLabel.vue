<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{ text: string }>()
const letters = computed(() => Array.from(props.text))
const visible = ref<string[] | null>(null)
const label = ref<HTMLElement>()
const motion = matchMedia('(prefers-reduced-motion: reduce)')
const noise = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ#%&*+=?/'
const duration = 300
let link: HTMLAnchorElement | null = null
let frame = 0
let run = 0

function reset() {
  ++run
  cancelAnimationFrame(frame)
  visible.value = null
}

async function scramble(event: PointerEvent | FocusEvent) {
  if (motion.matches || (event instanceof PointerEvent && event.pointerType === 'touch')) return
  if (event.type === 'focus' && !link?.matches(':focus-visible')) return
  reset()
  const current = run
  // If the pointer arrives early, start when the entrance has revealed the label.
  const entrance = label.value!.getAnimations().filter(animation => animation.playState === 'running')
  if (entrance.length) await Promise.allSettled(entrance.map(animation => animation.finished))
  if (current !== run || label.value?.closest('[inert]')) return

  const started = performance.now()
  let lastTick = -1
  function draw(now: number) {
    const progress = (now - started) / duration
    if (progress >= 1) {
      visible.value = null
      return
    }
    const tick = Math.floor(progress * letters.value.length * 2)
    if (tick !== lastTick) {
      lastTick = tick
      visible.value = letters.value.map((letter, index) =>
        index < Math.floor(tick / 2) ? letter : noise[Math.floor(Math.random() * noise.length)])
    }
    frame = requestAnimationFrame(draw)
  }
  draw(started)
}

onMounted(() => {
  link = label.value!.closest('a')
  link?.addEventListener('pointerenter', scramble)
  link?.addEventListener('focus', scramble)
  link?.addEventListener('pointerleave', reset)
  link?.addEventListener('blur', reset)
  motion.addEventListener('change', reset)
})
onBeforeUnmount(() => {
  reset()
  link?.removeEventListener('pointerenter', scramble)
  link?.removeEventListener('focus', scramble)
  link?.removeEventListener('pointerleave', reset)
  link?.removeEventListener('blur', reset)
  motion.removeEventListener('change', reset)
})
</script>

<template>
  <span ref="label" class="scramble-label" aria-hidden="true"><i
    v-for="(glyph, index) in visible ?? letters" :key="index"
    :class="{ noise: glyph !== letters[index] }">{{ glyph }}</i></span>
</template>

<style scoped>
.scramble-label { display: inline-grid; grid-auto-flow: column; grid-auto-columns: 1em; text-align: center; }
.scramble-label i { font-style: normal; }
.scramble-label .noise { font-family: ui-monospace, monospace; color: #dfe9ff; }
</style>
