// SPDX-License-Identifier: GPL-2.0-or-later
import { assert, mountWorker, test } from 'orca/testing'
import * as worker from './worker.ts'
import { buildNotifyArgs, createStatusHandler, decideEvent } from './worker.ts'

test('decideEvent maps done and waiting/blocked to events', () => {
  assert.equal(
    decideEvent('working', { workspaceId: null, paneKey: 'p1', state: 'done', receivedAt: 1 }),
    'done'
  )
  assert.equal(
    decideEvent('working', { workspaceId: null, paneKey: 'p1', state: 'waiting', receivedAt: 2 }),
    'waiting'
  )
  assert.equal(
    decideEvent('working', { workspaceId: null, paneKey: 'p1', state: 'blocked', receivedAt: 3 }),
    'waiting'
  )
  assert.equal(
    decideEvent('done', { workspaceId: null, paneKey: 'p1', state: 'done', receivedAt: 4 }),
    null
  )
  assert.equal(
    decideEvent('waiting', { workspaceId: null, paneKey: 'p1', state: 'blocked', receivedAt: 5 }),
    null
  )
})

test('decideEvent ignores cancelled or superseded done outcomes', () => {
  assert.equal(
    decideEvent('working', {
      workspaceId: null,
      paneKey: 'p1',
      state: 'done',
      receivedAt: 1,
      mainAgent: { state: 'done', outcome: 'cancellation', stateStartedAt: 1 }
    }),
    null
  )
  assert.equal(
    decideEvent('working', {
      workspaceId: null,
      paneKey: 'p1',
      state: 'done',
      receivedAt: 2,
      mainAgent: { state: 'done', outcome: 'success', stateStartedAt: 2 }
    }),
    'done'
  )
})

test('createStatusHandler deduplicates bursts and respects cooldown', async () => {
  const events: string[] = []
  let clock = 10_000
  const handler = createStatusHandler(
    (event) => {
      events.push(event)
    },
    () => {},
    () => clock
  )

  await handler({ workspaceId: null, paneKey: 'p1', state: 'working', receivedAt: 1 })
  await handler({ workspaceId: null, paneKey: 'p1', state: 'done', receivedAt: 2 })
  // Second agent finishes 300 ms later with the same event -> coalesced by cooldown
  clock += 300
  await handler({ workspaceId: null, paneKey: 'p2', state: 'done', receivedAt: 3 })
  // A different event is allowed immediately
  clock += 100
  await handler({ workspaceId: null, paneKey: 'p3', state: 'waiting', receivedAt: 4 })
  // After cooldown, done flashes again
  clock += 2000
  await handler({ workspaceId: null, paneKey: 'p1', state: 'working', receivedAt: 5 })
  await handler({ workspaceId: null, paneKey: 'p1', state: 'done', receivedAt: 6 })

  assert.deepEqual(events, ['done', 'waiting', 'done'])
})

test('buildNotifyArgs keeps the voxtype guard', () => {
  const args = buildNotifyArgs('done')
  assert.ok(args.includes('--if-present'))
  assert.ok(args.includes('--skip-if-voxtype-active'))
  assert.equal(args[args.indexOf('notify') + 1], 'done')
})

test('worker activates cleanly and registers agent.status.changed listener', async () => {
  const w = await mountWorker(worker)
  assert.ok(w.logs.some((line) => line.includes('krom-rgb-notify active')))
  await w.deactivate()
})
