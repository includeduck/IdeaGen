import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { RunEvent } from '../api/types'
import { logout } from '../api/client'
import { DiscoverPage } from './DiscoverPage'

class FakeEventSource {
  static last: FakeEventSource
  static lastUrl: URL
  listeners: Record<string, (event: MessageEvent) => void> = {}
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  constructor(url: URL) { FakeEventSource.last = this; FakeEventSource.lastUrl = url }
  addEventListener(type: string, listener: EventListener) { this.listeners[type] = listener as (event: MessageEvent) => void }
  close() {}
}

describe('DiscoverPage', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('starts a Discover run and renders schema-shaped live progress', async () => {
    Object.defineProperty(globalThis, 'EventSource', { configurable: true, value: FakeEventSource })
    logout()
    window.__CONFIG__ = { apiBaseUrl: '/api' }
    window.sessionStorage.setItem('ideagen_access_token', 'fixture-token')
    render(<DiscoverPage />)
    fireEvent.change(screen.getByLabelText('What area are you curious about?'), { target: { value: 'student wellbeing' } })
    fireEvent.click(screen.getByRole('button', { name: 'Find ideas' }))
    expect(await screen.findByRole('region', { name: 'Run progress' })).toBeInTheDocument()
    await waitFor(() => expect(FakeEventSource.last).toBeDefined())
    expect(FakeEventSource.lastUrl.pathname).toBe('/api/runs/run_90/events')
    expect(FakeEventSource.lastUrl.searchParams.get('access_token')).toBe('fixture-token')
    const event: RunEvent = {
      run_id: 'run_90', seq: 1, type: 'agent_started', ts: '2026-12-01T09:00:00Z',
      agent: 'evidence', message: 'Retrieving evidence',
    }
    FakeEventSource.last.listeners.agent_started(new MessageEvent('agent_started', { data: JSON.stringify(event) }))
    expect(await screen.findByText('Retrieving evidence')).toBeInTheDocument()

    const questionEvent: RunEvent = {
      run_id: 'run_90', seq: 2, type: 'question', ts: '2026-12-01T09:00:01Z',
      question: { question_id: 'q_1', text: 'How will customers access this?', affects: ['feasibility'], options: ['Upload their own', 'Fetch from LMS'] },
    }
    FakeEventSource.last.listeners.question(new MessageEvent('question', { data: JSON.stringify(questionEvent) }))
    expect(await screen.findByText('How will customers access this?')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Upload their own'))
    fireEvent.click(screen.getByRole('button', { name: 'Answer' }))
    await waitFor(() => expect(screen.queryByRole('form', { name: 'Clarifying question' })).not.toBeInTheDocument())

    const approvalEvent: RunEvent = {
      run_id: 'run_90', seq: 3, type: 'approval_required', ts: '2026-12-01T09:00:02Z',
      approval: { approval_id: 'ap_1', action: 'Deep search', estimated_cost_usd: 0.2, spent_usd: 0.1, budget_usd: 0.2, message: 'This step exceeds your budget.' },
    }
    FakeEventSource.last.listeners.approval_required(new MessageEvent('approval_required', { data: JSON.stringify(approvalEvent) }))
    expect(await screen.findByRole('region', { name: 'Approval required' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Approve' }))
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Approval required' })).not.toBeInTheDocument())
    logout()
  })
})
