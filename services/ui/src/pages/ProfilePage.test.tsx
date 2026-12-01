import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { ProfilePage } from './ProfilePage'

describe('ProfilePage', () => {
  it('loads and saves the frozen profile fields through the API client', async () => {
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(<ProfilePage />)

    expect(await screen.findByText('Profile loaded.')).toBeInTheDocument()
    expect(screen.getByLabelText('Hours per week')).toHaveValue(10)
    fireEvent.change(screen.getByLabelText('Hours per week'), { target: { value: '12' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Save profile' }).closest('form')!)
    expect(await screen.findByText('Profile saved.')).toBeInTheDocument()
  })
})
