import type { ProfileUpdate, Run, StudentProfile, TokenResponse } from './types'

function apiUrl(path: string): URL {
  const base = window.__CONFIG__?.apiBaseUrl || window.location.origin
  return new URL(path, base)
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiUrl(path), {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`)
  }
  return (await response.json()) as T
}

export function login(email: string, password: string): Promise<TokenResponse> {
  return request('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function register(email: string, password: string): Promise<TokenResponse> {
  return request('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
}

export function getProfile(): Promise<StudentProfile> {
  return request('/profile')
}

export function saveProfile(update: ProfileUpdate): Promise<StudentProfile> {
  return request('/profile', { method: 'PUT', body: JSON.stringify(update) })
}

export function getRun(id: string): Promise<Run> {
  return request(`/runs/${encodeURIComponent(id)}`)
}
