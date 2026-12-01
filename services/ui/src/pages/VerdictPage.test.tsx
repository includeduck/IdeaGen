import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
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
  })
})
