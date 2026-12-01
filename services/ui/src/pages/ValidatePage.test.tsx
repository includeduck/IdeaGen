import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import type { RunEvent } from '../api/types'
import { ValidatePage } from './ValidatePage'

class FakeEventSource {
  static latest: FakeEventSource
  url: URL
  listeners: Record<string, (event: MessageEvent) => void> = {}
  onmessage: ((event: MessageEvent) => void) | null = null
  onerror: (() => void) | null = null
  constructor(url: URL) { this.url = url; FakeEventSource.latest = this }
  addEventListener(type: string, listener: EventListener) { this.listeners[type] = listener as (event: MessageEvent) => void }
  close() {}
}

describe('ValidatePage', () => {
  it('submits an idea, subscribes to progress, and answers a relevant clarification', async () => {
    vi.stubGlobal('EventSource', FakeEventSource)
    window.__CONFIG__ = { apiBaseUrl: '/api' }
    render(<MemoryRouter><ValidatePage /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Idea title'), { target: { value: 'Campus Tutor' } })
    fireEvent.change(screen.getByLabelText('Describe the idea'), { target: { value: 'A peer tutoring exchange for university courses.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Start validation' }))

    expect(await screen.findByRole('link', { name: 'Open validation result' })).toHaveAttribute('href', '/runs/run_90')
    await waitFor(() => expect(FakeEventSource.latest).toBeDefined())
    expect(FakeEventSource.latest.url.pathname).toBe('/api/runs/run_90/events')
    const questionEvent: RunEvent = {
      run_id: 'run_90', seq: 50, type: 'question', ts: '2026-12-02T09:00:00Z',
      question: { question_id: 'q_validate', text: 'Will tutors be paid?', affects: ['feasibility'], options: ['Yes', 'No'] },
    }
    FakeEventSource.latest.listeners.question(new MessageEvent('question', { data: JSON.stringify(questionEvent) }))
    expect(await screen.findByText('Will tutors be paid?')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Yes'))
    fireEvent.click(screen.getByRole('button', { name: 'Answer' }))
    await waitFor(() => expect(screen.queryByText('Will tutors be paid?')).not.toBeInTheDocument())
  })
})
