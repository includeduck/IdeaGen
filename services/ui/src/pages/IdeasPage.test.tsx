import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { describe, expect, it } from 'vitest'
import { IdeasPage } from './IdeasPage'
import { IdeaHistoryPage } from './IdeaHistoryPage'

describe('idea history', () => {
  it('lists saved ideas and shows their version history', async () => {
    const user = userEvent.setup()
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(
      <MemoryRouter initialEntries={['/ideas']}>
        <Routes>
          <Route path="/ideas" element={<IdeasPage />} />
          <Route path="/ideas/:id" element={<IdeaHistoryPage />} />
        </Routes>
      </MemoryRouter>,
    )

    await user.click(await screen.findByRole('link', { name: /Campus Marketplace/ }))

    expect(await screen.findByRole('heading', { name: 'Versions' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Version 1' })).toBeInTheDocument()
    expect(screen.getByText('Original idea')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'View verdict' })).toHaveAttribute('href', '/runs/run_90')
  })
})
