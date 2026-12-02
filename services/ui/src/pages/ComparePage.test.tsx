import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { ComparePage } from './ComparePage'

describe('ComparePage', () => {
  it('compares schema-aligned idea versions across all six dimensions', async () => {
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(<MemoryRouter><ComparePage /></MemoryRouter>)

    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))

    expect(await screen.findByRole('table', { name: 'Idea comparison across six dimensions' })).toBeInTheDocument()
    for (const label of ['Demand and pain', 'Competition', 'Differentiation', 'Feasibility', 'Risk', 'Learning value']) {
      expect(screen.getByRole('row', { name: new RegExp(label) })).toBeInTheDocument()
    }
    expect(screen.getByRole('heading', { name: /Campus Marketplace · v1/ })).toHaveTextContent('GO')
  })

  it('validates both idea version references before making a request', async () => {
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(<MemoryRouter><ComparePage /></MemoryRouter>)
    fireEvent.change(screen.getByRole('textbox', { name: 'Idea A' }), { target: { value: 'not-a-version' } })
    fireEvent.click(screen.getByRole('button', { name: 'Compare' }))

    expect(screen.getByRole('alert')).toHaveTextContent('idea_id:version')
  })
})
