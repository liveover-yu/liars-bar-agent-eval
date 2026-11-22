<script setup lang="ts">
import { ChevronDown } from '@lucide/vue'
import type { Observation } from './replay-data'
defineProps<{ view: Observation; label: string }>()
</script>

<template>
  <div class="rv-table">
    <header class="rv-table-heading"><h2>{{ label }}</h2><span>第 {{ view.round }} 轮</span></header>
    <div class="rv-hand" role="img" :aria-label="'手牌 ' + view.hand.join('、')">
      <b v-for="(face, index) in view.hand" :key="index" class="rv-card" :class="{ 'rv-joker': face === 'Joker' }" aria-hidden="true">
        {{ face === 'Joker' ? 'J★' : face }}
      </b>
      <span v-if="!view.hand.length">手牌已出完</span>
    </div>
    <dl class="rv-board-facts">
      <div><dt>目标牌</dt><dd>{{ view.target_card }}</dd></div>
      <div><dt>模型座位</dt><dd>{{ view.seat }}</dd></div>
      <div><dt>当前阶段</dt><dd>{{ view.phase === 'play' ? '出牌' : view.forced_challenge ? '强制质疑' : '质疑' }}</dd></div>
    </dl>
    <details class="rv-seats"><summary>各席位手牌数<ChevronDown :size="14" /></summary>
      <ul><li v-for="s in view.seats" :key="s.id"><b>{{ s.id }}</b>{{ s.alive ? s.card_count + ' 张' : '已淘汰' }}</li></ul>
    </details>
  </div>
</template>
