import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'
import { http, HttpResponse } from 'msw'
import insufficientVerdictFixture from '../../../../schemas/examples/verdict_insufficient_evidence.json'
import type { Verdict } from '../api/types'
import { VerdictCard } from '../components/VerdictCard'
import { server } from '../test/server'
import { VerdictPage } from './VerdictPage'

describe('VerdictPage', () => {
  it('loads a schema-aligned run from the configured API path and renders its verdict', async () => {
    window.__CONFIG__ = { apiBaseUrl: 'https://gateway.example.test' }
    render(
      <MemoryRouter initialEntries={['/runs/run_90']}>
        <Routes><Route path="/runs/:id" element={<VerdictPage />} /></Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'Your verdict' })).toBeInTheDocument()
    expect(screen.getByText('GO')).toBeInTheDocument()
    expect(screen.getByText('GO').closest('.verdict-pill')).toHaveTextContent(/GO.*BORDERLINE/)
  })

  it('renders the INSUFFICIENT EVIDENCE path from the example run fixture', async () => {
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(
      <MemoryRouter initialEntries={['/runs/run_91']}>
        <Routes><Route path="/runs/:id" element={<VerdictPage />} /></Routes>
      </MemoryRouter>,
    )

    expect(await screen.findByRole('heading', { name: 'What is missing' })).toBeInTheDocument()
    expect(screen.getByText('INSUFFICIENT_EVIDENCE')).toBeInTheDocument()
    expect(screen.getByText(/has not guessed a score/i)).toBeInTheDocument()
  })

  it('keeps the computed score visible when confidence makes a verdict insufficient', () => {
    const verdict = { ...insufficientVerdictFixture, score: 48.2 } as Verdict
    render(<VerdictCard verdict={verdict} />)

    expect(screen.getByText('48.20 / 100')).toBeInTheDocument()
    expect(screen.getByText(/displayed score is provisional/i)).toBeInTheDocument()
    expect(screen.queryByText(/not scored because/i)).not.toBeInTheDocument()
  })

  it('applies a suggested change and opens the successfully created new version', async () => {
    const user = userEvent.setup()
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(
      <MemoryRouter initialEntries={['/runs/run_90']}>
        <Routes><Route path="/runs/:id" element={<VerdictPage />} /></Routes>
      </MemoryRouter>,
    )

    await user.click(await screen.findByRole('button', { name: 'Apply as version 2' }))

    expect(await screen.findByText(/idea_5 · v2/)).toBeInTheDocument()
    expect(screen.getByText('73.50 / 100')).toBeInTheDocument()
  })

  it('does not claim a new version when applying a what-if fails', async () => {
    const user = userEvent.setup()
    server.use(http.post('*/ideas/:id/whatif', () => HttpResponse.json({ error: 'failed' }, { status: 503 })))
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(
      <MemoryRouter initialEntries={['/runs/run_90']}>
        <Routes><Route path="/runs/:id" element={<VerdictPage />} /></Routes>
      </MemoryRouter>,
    )

    await user.click(await screen.findByRole('button', { name: 'Apply as version 2' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Request failed (503)')
    expect(screen.getByText(/idea_5 · v1/)).toBeInTheDocument()
    expect(screen.queryByText(/idea_5 · v2/)).not.toBeInTheDocument()
  })

  it('submits a claim challenge and renders the returned verdict and evidence decision', async () => {
    const user = userEvent.setup()
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(
      <MemoryRouter initialEntries={['/runs/run_90']}>
        <Routes><Route path="/runs/:id" element={<VerdictPage />} /></Routes>
      </MemoryRouter>,
    )

    await user.click((await screen.findAllByRole('button', { name: 'Challenge this claim' }))[0])

    expect(await screen.findByRole('status')).toHaveTextContent(/Challenge removed/i)
    expect(screen.getByText('PIVOT')).toBeInTheDocument()
    expect(screen.getByText(/idea_5 · v2/)).toBeInTheDocument()
  })
})
