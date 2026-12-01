import { fireEvent, render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'
import { http, HttpResponse } from 'msw'
import { getProfile, login, logout } from '../api/client'
import { server } from '../test/server'
import studentProfileFixture from '../../../../schemas/examples/student_profile.json'
import type { StudentProfile } from '../api/types'
import { LoginPage } from './LoginPage'
import { RegisterPage } from './RegisterPage'

describe('auth page paths', () => {
  it('submits login through the runtime-configured API client', async () => {
    window.__CONFIG__ = { apiBaseUrl: '' }
    render(<MemoryRouter><LoginPage /></MemoryRouter>)
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'student@example.test' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'valid-password' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText(/Signed in successfully/)).toBeInTheDocument()
  })

  it('shows the register path with the contract minimum password length', () => {
    render(<MemoryRouter><RegisterPage /></MemoryRouter>)
    expect(screen.getByRole('heading', { name: 'Create your account' })).toBeInTheDocument()
    expect(screen.getByLabelText('Password', { selector: '#register-password' })).toHaveAttribute('minLength', '8')
  })

  it('stores the login token and preserves the runtime API path prefix on authorized calls', async () => {
    logout()
    window.__CONFIG__ = { apiBaseUrl: 'https://api.example.test/api' }
    const profile = studentProfileFixture as StudentProfile
    let requestUrl = ''
    server.use(http.get('https://api.example.test/api/profile', ({ request }) => {
      requestUrl = request.url
      expect(request.headers.get('authorization')).toBe('Bearer mock-access-token')
      return HttpResponse.json(profile)
    }))

    await login('student@example.test', 'valid-password')
    const result = await getProfile()
    expect(result.user_id).toBe(profile.user_id)
    expect(requestUrl).toBe('https://api.example.test/api/profile')
    expect(window.sessionStorage.getItem('ideagen_access_token')).toBe('mock-access-token')
    logout()
  })

  it('clears expired credentials and emits the sign-in redirect event on 401', async () => {
    logout()
    window.__CONFIG__ = { apiBaseUrl: 'https://api.example.test/api' }
    await login('student@example.test', 'valid-password')
    server.use(http.get('https://api.example.test/api/profile', () => new HttpResponse(null, { status: 401 })))
    const unauthorized = vi.fn()
    window.addEventListener('ideagen:unauthorized', unauthorized)
    await expect(getProfile()).rejects.toThrow('Request failed (401)')
    expect(unauthorized).toHaveBeenCalledOnce()
    expect(window.sessionStorage.getItem('ideagen_access_token')).toBeNull()
    window.removeEventListener('ideagen:unauthorized', unauthorized)
  })
})
