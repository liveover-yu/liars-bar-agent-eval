import assert from 'node:assert/strict'
import test from 'node:test'
import {
  advanceComputerTurns, advanceComputerTurnsAsync, displayHand, forkPracticeDecision,
  newPracticeGame, nextRound, submitPlayerAction, submitPlayerActionAsync,
} from '../src/practice-game.ts'

function challengeAt(game, challenger) {
  game.phase = 'challenge'
  game.target = 'Q'
  game.currentActor = challenger
  game.challenger = challenger
  game.lastPlay = { seat: 'P4', count: 1, cards: ['K'] }
  return game
}

test('duplicate cards and forced passes are rejected without advancing state', () => {
  const game = newPracticeGame()
  game.seats[0].hand = ['Q', 'K', 'A']
  const initial = structuredClone(game)
  assert.throws(() => submitPlayerAction(game, { kind: 'play', cards: ['Q', 'Q'] }))
  assert.deepEqual(game, initial)
  challengeAt(game, 'P1')
  game.forcedChallenge = true
  const forced = structuredClone(game)
  assert.throws(() => submitPlayerAction(game, { kind: 'challenge', decision: false }))
  assert.deepEqual(game, forced)
})

test('a decision can be replayed after loading a save, without changing the original', () => {
  const game = challengeAt(newPracticeGame(), 'P1')
  game.seats[3].shotAt = 0
  const firstAction = game.nextEventId
  submitPlayerAction(game, { kind: 'challenge', decision: true })
  const saved = JSON.parse(JSON.stringify(game))
  const branch = forkPracticeDecision(saved, firstAction)
  assert.notEqual(branch.id, game.id)
  assert.equal(branch.phase, 'challenge')
  assert.equal(branch.seats[3].alive, true)
  assert.deepEqual(branch.events, game.events.filter(event => event.id < firstAction))
  submitPlayerAction(branch, { kind: 'challenge', decision: false })
  assert.equal(branch.phase, 'play')
  assert.equal(branch.currentActor, 'P1')
  assert.equal(branch.events.at(-1).kind, 'challenge')
  assert.deepEqual(saved, game)
  assert.deepEqual(game.events.slice(-3).map(event => event.kind), ['challenge', 'reveal', 'penalty'])
  assert.equal(game.seats[3].alive, false)
  assert.equal(forkPracticeDecision(saved, 99999), null)
})

test('after the human is eliminated, local opponents play through the end of each round', () => {
  const game = challengeAt(newPracticeGame(), 'P1')
  game.lastPlay.cards = ['Joker']
  game.seats[0].shotAt = 0
  submitPlayerAction(game, { kind: 'challenge', decision: true })
  assert.deepEqual(displayHand(game), [])
  while (game.phase !== 'over') {
    assert.equal(game.phase, 'result')
    assert.ok(game.round < 24)
    nextRound(game)
    advanceComputerTurns(game)
  }
  assert.equal(game.seats.filter(player => player.alive).length, 1)
  assert.deepEqual(game.events.slice(-3).map(event => event.kind), ['reveal', 'penalty', 'terminal'])
})

test('only current seat observations reach the strategy and repeated advances share the same turn', async () => {
  const game = challengeAt(newPracticeGame(), 'P2')
  const views = []
  const strategy = async view => {
    views.push(view)
    assert.deepEqual(view.hand, game.seats[1].hand)
    view.hand.length = 0
    return { kind: 'challenge', decision: true }
  }
  await Promise.all([advanceComputerTurnsAsync(game, strategy), advanceComputerTurnsAsync(game, strategy)])
  assert.equal(views.length, 1)
  assert.deepEqual(Object.keys(views[0]).sort(),
    ['count', 'forced', 'hand', 'history', 'phase', 'previousSeat', 'seat', 'target'])
  assert.equal(game.seats[1].hand.length, 5)
  assert.equal(game.events.filter(event => event.kind === 'challenge').length, 1)
  assert.equal(game.events.find(event => event.kind === 'challenge').source, 'model')
})

test('illegal model moves and unavailable providers fall back without applying a second move', async () => {
  const game = newPracticeGame()
  const requests = []
  const strategy = async view => {
    requests.push(view)
    if (view.phase === 'challenge') throw new Error('model offline')
    return { kind: 'play', cards: [] }
  }
  await submitPlayerActionAsync(game, { kind: 'play', cards: [game.seats[0].hand[0]] }, strategy)
  assert.ok(requests.some(view => view.phase === 'play'))
  const aiActions = game.events.filter(event => event.seat !== 'P1' && ['challenge', 'play'].includes(event.kind))
  assert.equal(aiActions.length, requests.length)
  assert.ok(aiActions.every(event => event.source === 'fallback'))
  assert.ok(game.events.filter(event => event.kind === 'play').every(event => !('cards' in event)))
})

test('cancelling a pending model decision discards a late response', async () => {
  const game = challengeAt(newPracticeGame(), 'P2')
  const previous = structuredClone(game)
  const controller = new AbortController()
  let finish
  const waiting = advanceComputerTurnsAsync(game, () => new Promise(resolve => { finish = resolve }), controller.signal)
  await Promise.resolve()
  controller.abort()
  finish({ kind: 'challenge', decision: true })
  await waiting
  assert.deepEqual(game, previous)
})

test('a cancelled turn can resume while the old provider is still responding', async () => {
  const game = challengeAt(newPracticeGame(), 'P2')
  const controller = new AbortController()
  let finish
  const old = advanceComputerTurnsAsync(game, () => new Promise(resolve => { finish = resolve }), controller.signal)
  await Promise.resolve()
  controller.abort()
  await advanceComputerTurnsAsync(game, async () => ({ kind: 'challenge', decision: true }))
  finish({ kind: 'challenge', decision: false })
  await old
  const calls = game.events.filter(event => event.kind === 'challenge')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].decision, true)
})

test('local and fast model opponents hold each decision for at least one second', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  for (const source of ['local', 'model']) {
    const game = challengeAt(newPracticeGame(), 'P2')
    game.forcedChallenge = true
    const before = structuredClone(game)
    const strategy = source === 'model' ? async () => ({ kind: 'challenge', decision: true }) : undefined
    const waiting = advanceComputerTurnsAsync(game, strategy)
    await new Promise(resolve => setImmediate(resolve))
    t.mock.timers.tick(999)
    await new Promise(resolve => setImmediate(resolve))
    assert.deepEqual(game, before)
    t.mock.timers.tick(1001)
    await waiting
    assert.equal(game.events.find(item => item.kind === 'challenge').source, source)
  }
})

test('a model still thinking at two seconds is cancelled and compensated exactly once', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  const game = challengeAt(newPracticeGame(), 'P2')
  game.forcedChallenge = true
  let finish, requestSignal
  const waiting = advanceComputerTurnsAsync(game, (_view, signal) => {
    requestSignal = signal
    return new Promise(resolve => { finish = resolve })
  })
  await new Promise(resolve => setImmediate(resolve))
  t.mock.timers.tick(1999)
  assert.equal(requestSignal.aborted, false)
  assert.equal(game.events.some(item => item.kind === 'challenge'), false)
  t.mock.timers.tick(1)
  await waiting
  assert.equal(requestSignal.aborted, true)
  finish({ kind: 'challenge', decision: true })
  await new Promise(resolve => setImmediate(resolve))
  assert.deepEqual(game.events.filter(item => item.kind === 'challenge').map(item => item.source), ['fallback'])
})
