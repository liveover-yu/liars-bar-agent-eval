<script setup lang="ts">
import { computed, ref } from 'vue'

const hovering = ref(false)
const toggled = ref(false)
const expanded = computed(() => hovering.value || toggled.value)
function pointerHover(event: PointerEvent, inside: boolean) {
  if (event.pointerType === 'touch') return
  hovering.value = inside
  toggled.value = false
}
function keyboardFocus(event: FocusEvent) {
  if ((event.currentTarget as HTMLElement).matches(':focus-visible')) toggled.value = true
}
</script>

<template>
<button class="ex-home-art" type="button" aria-label="展开手牌，两张 Q、两张 A"
  :aria-pressed="expanded" @pointerenter="pointerHover($event, true)" @pointerleave="pointerHover($event, false)"
  @focus="keyboardFocus" @blur="toggled = false" @click="!hovering && (toggled = !toggled)">
<span class="ex-home-legend" aria-hidden="true"><span>P3 的手牌</span><span>Q × 2　A × 2</span></span>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 362" aria-hidden="true" focusable="false">
<defs>
 <pattern id="points" width="13" height="13" patternUnits="userSpaceOnUse"><rect width="1.4" height="1.4" fill="#bbc5fb"/></pattern>
 <pattern id="hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><path d="M0 0v4" stroke="#fff" stroke-width="1"/></pattern>
 <g id="paper"><rect x="3" y="4" width="101" height="138" rx="5" fill="#b3baf2" stroke="#263bd4" stroke-width="1.3"/><rect width="101" height="138" rx="5" fill="#fff" stroke="#263bd4" stroke-width="1.5"/><rect x="6" y="6" width="89" height="126" rx="2" fill="none" stroke="#a7b2f5" stroke-width=".65"/></g>
 <g id="q"><use href="#paper"/><g fill="#233bdb"><text x="10" y="23" font-family="Georgia,serif" font-size="17">Q</text><text x="10" y="23" font-family="Georgia,serif" font-size="17" transform="rotate(180 50 69)">Q</text></g><g fill="none" stroke="#2941e1"><ellipse cx="50" cy="67" rx="28" ry="40" stroke-width="1.25"/><ellipse cx="50" cy="67" rx="24" ry="35" stroke-width="1"/></g><path d="M33 57l2 15 7-4 8 10 8-10 7 4 2-15-12 10-5-19-5 19z" fill="#2941e1"/><path d="M35 79q15-9 30 0M37 82q13-6 26 0M40 85q10-4 20 0" stroke="#2941e1" fill="none" stroke-width="2"/><circle cx="50" cy="44" r="2" fill="#2941e1"/></g>
 <g id="a"><use href="#paper"/><g fill="#223add"><text x="10" y="23" font-family="Georgia,serif" font-size="17">A</text><text x="10" y="23" font-family="Georgia,serif" font-size="17" transform="rotate(180 50 69)">A</text></g><g transform="translate(50 70)"><path d="M0-40 27 0 0 40-27 0Z" fill="#273ee1"/><path d="M0-33 21 0 0 33-21 0Z" fill="none" stroke="#fff" stroke-width="1.3"/><path d="M0-24 15 0 0 24-15 0Z" fill="url(#hatch)" stroke="#fff" stroke-width=".75"/><path d="M0-13 8 0 0 13-8 0Z" fill="#fff"/></g></g>
</defs>
<rect class="hand-plate-grid" width="600" height="362" fill="url(#points)" fill-opacity=".55"/>
<g class="hand-orbit-layer">
<g fill="none" transform="rotate(-13 307 176)">
  <ellipse class="hand-orbit-dashes" cx="307" cy="176" rx="263" ry="96" pathLength="1200"
    stroke="#4050d9" stroke-opacity=".64" stroke-width=".85" stroke-dasharray="3 5"/>
  <!-- Seven slightly darker dashes make the direction visible. Both patterns span a whole number of periods. -->
  <ellipse class="hand-orbit-accent" cx="307" cy="176" rx="263" ry="96" pathLength="1200"
    stroke="#344bdc" stroke-width="1.4" stroke-dasharray="3 5 3 5 3 5 3 5 3 5 3 5 3 1149"/>
</g>
<path d="M54 156h12m-6-6v12m467 66h12m-6-6v12" fill="none" stroke="#4050d9" opacity=".64" stroke-width=".85"/>
</g>
<g class="hand-stack">
<path d="M27 276 146 243l72-45" stroke="#5263e8" fill="none"/><circle cx="27" cy="276" r="3.5" fill="#263bd8"/>
<g v-for="(face, index) in ['q', 'q', 'a', 'a']" :key="index" class="gallery-card" :data-card-index="index"
  :style="{ '--dx': (93 * index) + 'px', '--dy': (-25 * index) + 'px', '--order': index }">
  <use :href="'#' + face" transform="matrix(1.08 .21 -.46 .86 87 133)"/>
</g>
<g class="hand-fork"><g fill="none" stroke="#2a3ee1"><path d="m420 184 46 25 78-22" stroke-width="1.6"/><path d="m466 209 53 44" stroke-width="1.6" stroke-dasharray="4 4"/></g><circle cx="466" cy="209" r="3.5" fill="#283fe1"/><circle cx="544" cy="187" r="4" stroke="#283fe1" fill="#e7eaff"/><circle cx="519" cy="253" r="4" fill="#283fe1"/></g>
</g>
<g class="hand-plate-notes" transform="translate(22 324)" fill="#3d4fc9" font-family="Arial,sans-serif" font-size="9" letter-spacing="1.2"><text>SEED 1201</text><text x="493">STEP 03</text></g>
</svg>
</button>
</template>
