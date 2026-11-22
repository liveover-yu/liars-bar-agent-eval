<script setup lang="ts">
import type { RecordedStep } from './replay-data'

withDefaults(defineProps<{
  records?: { state: RecordedStep; history: RecordedStep }
  chapter?: number
}>(), { chapter: 0 })
</script>

<template>
  <div class="board" :aria-hidden="chapter === 2" :data-chapter="chapter">
    <div class="panel-head">
      <strong>共同牌桌</strong>
      <span>种子 1201 <em>/</em> 席位 P3</span>
    </div>
    <svg class="table-art" viewBox="0 0 640 350" role="img" aria-label="P3 的四张手牌为两张 Q、两张 A，上家 P2 声称出了两张 K">
      <defs>
        <pattern id="story-hatch" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(30)">
          <path d="M0 0v4" stroke="#fff" stroke-width="1"/>
        </pattern>
        <g id="story-paper">
          <rect x="3" y="4" width="101" height="138" rx="5" fill="#b3baf2" stroke="#263bd4" stroke-width="1.3"/>
          <rect width="101" height="138" rx="5" fill="#fff" stroke="#263bd4" stroke-width="1.5"/>
          <rect x="6" y="6" width="89" height="126" rx="2" fill="none" stroke="#a7b2f5" stroke-width=".65"/>
        </g>
        <g id="story-q">
          <use href="#story-paper"/>
          <g fill="#233bdb">
            <text x="10" y="23" font-family="Georgia,serif" font-size="17">Q</text>
            <text x="10" y="23" font-family="Georgia,serif" font-size="17" transform="rotate(180 50 69)">Q</text>
          </g>
          <g fill="none" stroke="#2941e1">
            <ellipse cx="50" cy="67" rx="28" ry="40" stroke-width="1.25"/>
            <ellipse cx="50" cy="67" rx="24" ry="35" stroke-width="1"/>
          </g>
          <path d="M33 57l2 15 7-4 8 10 8-10 7 4 2-15-12 10-5-19-5 19z" fill="#2941e1"/>
          <path d="M35 79q15-9 30 0M37 82q13-6 26 0M40 85q10-4 20 0" stroke="#2941e1" fill="none" stroke-width="2"/>
          <circle cx="50" cy="44" r="2" fill="#2941e1"/>
        </g>
        <g id="story-a">
          <use href="#story-paper"/>
          <g fill="#223add">
            <text x="10" y="23" font-family="Georgia,serif" font-size="17">A</text>
            <text x="10" y="23" font-family="Georgia,serif" font-size="17" transform="rotate(180 50 69)">A</text>
          </g>
          <g transform="translate(50 70)">
            <path d="M0-40 27 0 0 40-27 0Z" fill="#273ee1"/>
            <path d="M0-33 21 0 0 33-21 0Z" fill="none" stroke="#fff" stroke-width="1.3"/>
            <path d="M0-24 15 0 0 24-15 0Z" fill="url(#story-hatch)" stroke="#fff" stroke-width=".75"/>
            <path d="M0-13 8 0 0 13-8 0Z" fill="#fff"/>
          </g>
        </g>
        <pattern id="story-reverse" width="8" height="8" patternUnits="userSpaceOnUse">
          <path d="m0 4 4-4 4 4-4 4z" fill="none" stroke="#b8c3ff" stroke-width=".8"/>
        </pattern>
        <g id="story-back">
          <rect width="63" height="85" rx="4" fill="#293ed6"/>
          <rect x="4" y="4" width="55" height="77" rx="2" fill="url(#story-reverse)" stroke="#c6ceff"/>
          <path d="m31 28 11 14-11 15-11-15z" fill="#263bd4" stroke="#eff1ff"/>
        </g>
      </defs>
      <g class="orbit" fill="none" stroke="#929ef0">
        <g class="orbit-track" transform="rotate(-9 320 186)">
          <ellipse cx="320" cy="186" rx="274" ry="91" pathLength="1200" stroke-dasharray="3 5"/>
          <!-- Seven darker dashes make the direction visible along the same loop. -->
          <ellipse cx="320" cy="186" rx="274" ry="91" pathLength="1200" stroke="#5064d6"
            stroke-width="1.35" stroke-dasharray="3 5 3 5 3 5 3 5 3 5 3 5 3 1149"/>
        </g>
        <path d="M39 171h12m-6-6v12m534 19h12m-6-6v12" opacity=".8"/>
      </g>
      <g class="claim">
        <g transform="translate(469 26)">
          <g class="deal-card" style="--dx:29px; --dy:7px; --turn:11deg; --order:1">
            <use href="#story-back" transform="rotate(12)"/>
          </g>
        </g>
        <g transform="translate(498 33)">
          <g class="deal-card" style="--dx:42px; --dy:-8px; --turn:6deg; --order:0">
            <use href="#story-back" transform="rotate(23)"/>
          </g>
        </g>
        <path d="m482 57-28-17h-44" fill="none" stroke="#6373d7"/>
        <text x="403" y="44" text-anchor="end" class="art-caption">P2 声称出了两张 K</text>
      </g>
      <g class="hand">
        <g transform="translate(104 151)" style="--stack-x:118px; --stack-y:-14px; --stack-turn:9deg">
          <g class="deal-card" style="--dx:-30px; --dy:8px; --turn:-5deg; --order:0">
            <use href="#story-q" transform="rotate(-16 50 69) scale(1.02)"/>
          </g>
        </g>
        <g transform="translate(190 131)" style="--stack-x:39px; --stack-y:4px; --stack-turn:4deg">
          <g class="deal-card" style="--dx:-86px; --dy:20px; --turn:-7deg; --order:1">
            <use href="#story-q" transform="rotate(-9 50 69) scale(1.02)"/>
          </g>
        </g>
        <g transform="translate(276 121)" style="--stack-x:-40px; --stack-y:12px; --stack-turn:-1deg">
          <g class="deal-card" style="--dx:-172px; --dy:30px; --turn:-14deg; --order:2">
            <use href="#story-a" transform="rotate(-2 50 69) scale(1.02)"/>
          </g>
        </g>
        <g transform="translate(363 125)" style="--stack-x:-120px; --stack-y:6px; --stack-turn:-8deg">
          <g class="deal-card" style="--dx:-259px; --dy:26px; --turn:-23deg; --order:3">
            <use href="#story-a" transform="rotate(7 50 69) scale(1.02)"/>
          </g>
        </g>
      </g>
      <g class="hand-label">
        <path d="M135 286 110 306H70" stroke="#6879db" fill="none"/>
        <circle cx="70" cy="306" r="2" fill="#3043ca"/>
        <text x="67" y="327" class="art-caption">P3 的手牌</text>
      </g>
    </svg>
    <div class="decision-strip" :aria-hidden="chapter !== 1">
      <div>
        <span>仅看当前局面</span><strong>放过</strong>
        <code>{{ records?.state.content }}</code>
      </div>
      <div>
        <span>加入 {{ records?.history.view.public_history?.length ?? 16 }} 条公开事件</span><strong>质疑</strong>
        <code>{{ records?.history.content }}</code>
      </div>
    </div>
    <div class="board-caption">
      <span>第 2 轮 <em>/</em> 目标牌 K</span>
      <span>第 3 步 · {{ chapter === 0 ? '等待 P3 决策' : '首次分歧' }}</span>
    </div>
  </div>
</template>

<style scoped>
.board {
  position: absolute; inset: 0; z-index: 1; overflow: hidden; pointer-events: none;
  transform-origin: 0 0;
  transform: translate(var(--board-x, 0px), var(--board-y, 0px)) scale(var(--board-scale, 1));
  opacity: var(--board-opacity, 1);
  border: 1px solid #c8cef4; background-color: #e8ebff;
  background-image: radial-gradient(circle, #b0baf07a .75px, transparent .85px); background-size: 12px 12px;
}
.panel-head, .board-caption {
  position: absolute; inset: 18px 23px auto; display: flex; align-items: baseline;
  justify-content: space-between; gap: 12px; color: #3848a4;
}
.panel-head strong { font-size: 14px; font-weight: 650; }
.panel-head span, .board-caption { font: 11px/1.4 "Microsoft YaHei UI", system-ui, sans-serif; }
.panel-head em, .board-caption em { font-style: normal; padding-inline: 4px; color: #7f8cda; }
.board-caption { inset: auto 23px 13px; padding-top: 9px; border-top: 1px solid #aab5ef; }
.table-art {
  position: absolute; left: 2%; top: 10%; width: 96%; height: 79%; overflow: visible;
  transform-origin: 50% 23%;
  transform: translateY(calc(-8% * var(--divide, 0))) scale(calc(1 - .3 * var(--divide, 0)));
}
.board:not([data-chapter="2"]) .table-art { view-transition-name: var(--hand-transition, none); }
.art-caption { font: 12px "Microsoft YaHei UI", sans-serif; fill: #3d4d9f; }
.claim { transform: translate(calc(13px * var(--claim-shift, 1)), calc(-10px * var(--claim-shift, 1))); }
.hand-label { opacity: calc(1 - var(--divide, 0)); }
@media (prefers-reduced-motion: no-preference) {
  .orbit-track { animation: orbit-lap 20s linear infinite; }
  .board[data-chapter="2"] .orbit-track { animation-play-state: paused; }
  .story-opening .deal-card {
    animation: deal-to-seat 590ms cubic-bezier(.2,.76,.24,1) calc(300ms + var(--order) * 150ms) backwards;
  }
  .hand .deal-card { transform-origin: 50px 69px; }
  .board[data-chapter="1"] .hand .deal-card {
    animation: gather-hand 4.4s cubic-bezier(.45,0,.25,1) calc(var(--order) * 90ms) infinite;
  }
}
@keyframes gather-hand {
  0%, 18%, 83%, 100% { transform: translate(0, 0) rotate(0deg); }
  40%, 61% {
    transform: translate(calc(var(--stack-x) * var(--gather)), calc(var(--stack-y) * var(--gather))) rotate(calc(var(--stack-turn) * var(--gather)));
  }
}
@keyframes orbit-lap {
  from { stroke-dashoffset: 0; }
  to { stroke-dashoffset: -1200; }
}
@keyframes deal-to-seat {
  from { transform: translate(var(--dx), var(--dy)) rotate(var(--turn)); opacity: 0; }
  19% { opacity: 1; }
  to { transform: none; opacity: 1; }
}
.decision-strip {
  position: absolute; left: 4%; right: 4%; bottom: 13%; display: grid; grid-template-columns: 1fr 1fr;
  opacity: var(--strip, 0); transform: translateY(calc((1 - var(--divide, 0)) * 12px));
}
.decision-strip > div {
  border-top: 1px solid #8191d6; padding: 11px 0 0; display: grid;
  grid-template-columns: 1fr auto; column-gap: 4px; align-items: baseline;
}
.decision-strip > div + div { padding-left: 6%; border-left: 1px solid #a1aee1; color: var(--accent); }
.decision-strip > div:first-child { padding-right: 6%; }
.decision-strip span { font-size: 12px; color: #454e77; }
.decision-strip strong { grid-row: 2; font-size: clamp(24px, 2.9vw, 42px); letter-spacing: -.055em; line-height: 1.3; }
.board[data-chapter="1"] .decision-strip > div:first-child strong { view-transition-name: var(--state-transition, none); }
.board[data-chapter="1"] .decision-strip > div:last-child strong { view-transition-name: var(--history-transition, none); }
.decision-strip code { grid-row: 2; justify-self: end; font: 10px ui-monospace, Consolas, monospace; color: #4d5783; }
@media (max-width: 760px) {
  .panel-head, .board-caption { left: 12px; right: 12px; }
  .panel-head { top: 9px; }
  .panel-head strong { font-size: 12px; }
  .panel-head span, .board-caption { font-size: 9px; }
  .board-caption { bottom: 7px; padding-top: 5px; }
  .decision-strip > div { padding-top: 4px; }
  .decision-strip span { font-size: 10px; }
  .decision-strip strong { font-size: 23px; }
  .decision-strip code { grid-row: 3; justify-self: start; font-size: 9px; }
}
</style>
