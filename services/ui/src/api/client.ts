import type { AnswerRequest, ApproveRequest, DiscoverRequest, ProfileUpdate, Run, RunCreated, RunEvent, StudentProfile, TokenResponse } from './types'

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

export function startDiscover(input: DiscoverRequest): Promise<RunCreated> {
  return request('/discover', { method: 'POST', body: JSON.stringify(input) })
}

export function answerQuestion(runId: string, input: AnswerRequest): Promise<Run> {
  return request(`/runs/${encodeURIComponent(runId)}/answer`, {
    method: 'POST', body: JSON.stringify(input),
  })
}

export function submitApproval(runId: string, input: ApproveRequest): Promise<Run> {
  return request(`/runs/${encodeURIComponent(runId)}/approve`, {
    method: 'POST', body: JSON.stringify(input),
  })
}

export function subscribeToRun(
  runId: string,
  onEvent: (event: RunEvent) => void,
  onError: () => void,
): () => void {
  const source = new EventSource(apiUrl(`/runs/${encodeURIComponent(runId)}/events`))
  source.onmessage = (message) => {
    try { onEvent(JSON.parse(message.data) as RunEvent) } catch { onError() }
  }
  const eventTypes = [
    'run_started', 'agent_started', 'agent_finished', 'tool_call', 'llm_call', 'decision',
    'cache_hit', 'question', 'approval_required', 'idea_proposed', 'idea_dropped', 'verdict',
    'error', 'run_finished',
  ]
  for (const type of eventTypes) {
    source.addEventListener(type, (message) => {
      try { onEvent(JSON.parse((message as MessageEvent).data) as RunEvent) } catch { onError() }
    })
  }
  source.onerror = onError
  return () => source.close()
}
