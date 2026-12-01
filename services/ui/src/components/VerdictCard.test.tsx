import { render, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import insufficientFixture from '../../../../schemas/examples/verdict_insufficient_evidence.json'
import verdictFixture from '../../../../schemas/examples/verdict_5_4.json'
import type { Verdict } from '../api/types'
import { VerdictCard } from './VerdictCard'

describe('VerdictCard', () => {
  it('renders the verdict, gate results, dimension scores, evidence ids, and sensitivity', () => {
    render(<VerdictCard verdict={verdictFixture as Verdict} />)

    expect(screen.getByText('GO')).toBeInTheDocument()
    expect(screen.getByText('GO').closest('.verdict-pill')).toHaveTextContent(/GO.*BORDERLINE/)
    expect(screen.getByText('70.50 / 100')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Hard gates' })).toBeInTheDocument()
    expect(screen.getAllByText('Competition').length).toBeGreaterThan(0)
    expect(screen.getAllByText(/card_8f21#c2/).length).toBeGreaterThan(0)
    expect(screen.getByText('4 of 14 runs changed the verdict')).toBeInTheDocument()
    expect(screen.getByText(/Raise competition from 2.0 to 3.0/)).toBeInTheDocument()
  })

  it('shows missing evidence without displaying a guessed score', () => {
    render(<VerdictCard verdict={insufficientFixture as Verdict} />)

    expect(screen.getByText('INSUFFICIENT_EVIDENCE')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'What is missing' })).toBeInTheDocument()
    expect(screen.getByText('2 more independent sources')).toBeInTheDocument()
    expect(screen.getByText('Not scored')).toBeInTheDocument()
    const missingPanel = screen.getByRole('heading', { name: 'What is missing' }).parentElement!
    expect(within(missingPanel).getByText(/2 more independent sources/)).toBeInTheDocument()
  })
})
