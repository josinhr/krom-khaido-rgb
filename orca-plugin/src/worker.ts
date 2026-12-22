// SPDX-License-Identifier: GPL-2.0-or-later
// Orca trusted-worker plugin: flashes the Krom Khaido keyboard when an agent
// finishes or waits for you. Colors live in ~/.config/krom-rgb/config.toml ([notify]).
// Orca transpiles this file when loading it, so there is no build step.
import { execFile } from 'node:child_process'
import { existsSync } from 'node:fs'
import { homedir } from 'node:os'
import { join } from 'node:path'
import type { OrcaWorkerApi, PluginEvents } from 'orca/worker'

export type AgentStatusEvent = PluginEvents['agent.status.changed']
export type AgentState = AgentStatusEvent['state']

export type NotifyEvent = 'done' | 'waiting'

export const LIMITS = {
  cooldownMs: 1500,
  timeoutMs: 15_000,
  maxTrackedPanes: 200
} as const

const IGNORED_DONE_OUTCOMES = new Set(['cancellation', 'superseded', 'interruption'])

export function decideEvent(
  prevState: AgentState | undefined,
  event: AgentStatusEvent
): NotifyEvent | null {
  const next = event.state
  if (next === prevState) {
    return null
  }
  if (next === 'done') {
    const outcome = event.mainAgent?.outcome
    if (outcome && IGNORED_DONE_OUTCOMES.has(outcome)) {
      return null
    }
    return 'done'
  }
  if (next === 'waiting' || next === 'blocked') {
    if (prevState === 'waiting' || prevState === 'blocked') {
      return null
    }
    return 'waiting'
  }
  return null
}

export function buildNotifyArgs(event: NotifyEvent): string[] {
  return ['--if-present', '--quiet', 'notify', event, '--skip-if-voxtype-active']
}

export function resolveKromRgbBin(): string {
  const override = process.env.KROM_RGB_BIN?.trim()
  if (override) return override
  const localBin = join(homedir(), '.local', 'bin', 'krom-rgb')
  if (existsSync(localBin)) return localBin
  return 'krom-rgb'
}

function runNotify(event: NotifyEvent, log: (msg: string) => void): Promise<void> {
  const bin = resolveKromRgbBin()
  const args = buildNotifyArgs(event)
  return new Promise((resolve) => {
    execFile(bin, args, { timeout: LIMITS.timeoutMs }, (err, _stdout, stderr) => {
      if (err) {
        const detail = stderr?.trim() || err.message
        log(`krom-rgb notify ${event} error: ${detail}`)
      }
      resolve()
    })
  })
}

export type NotifyRunner = (event: NotifyEvent) => void | Promise<void>

export function createStatusHandler(
  notify: NotifyRunner,
  log: (msg: string) => void,
  now: () => number = () => Date.now()
) {
  const lastStateByPane = new Map<string, AgentState>()
  let inFlight = false
  let lastAt = 0
  let lastEvent: NotifyEvent | null = null

  return async function handleStatusChange(event: AgentStatusEvent): Promise<void> {
    const prev = lastStateByPane.get(event.paneKey)
    if (lastStateByPane.size >= LIMITS.maxTrackedPanes && !lastStateByPane.has(event.paneKey)) {
      const oldestKey = lastStateByPane.keys().next().value
      if (oldestKey !== undefined) {
        lastStateByPane.delete(oldestKey)
      }
    }
    lastStateByPane.set(event.paneKey, event.state)

    const kind = decideEvent(prev, event)
    if (!kind) return

    const ts = now()
    if (inFlight) {
      log(`skip ${kind}: another flash is in progress`)
      return
    }
    if (lastEvent === kind && ts - lastAt < LIMITS.cooldownMs) {
      log(`skip ${kind}: cooldown active`)
      return
    }

    inFlight = true
    lastAt = ts
    lastEvent = kind
    log(`agent ${event.paneKey} -> ${event.state}: notify ${kind}`)
    try {
      await notify(kind)
    } finally {
      inFlight = false
    }
  }
}

export default function activate(orca: OrcaWorkerApi): void {
  const handleStatusChange = createStatusHandler(
    (event) => runNotify(event, (msg) => orca.log(msg)),
    (msg) => orca.log(msg)
  )
  orca.events.on('agent.status.changed', handleStatusChange)
  orca.log('krom-rgb-notify active')
}
