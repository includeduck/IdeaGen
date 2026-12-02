import type {
  AnswerRequest,
  ApproveRequest,
  ChallengeRequest,
  ChallengeResponse,
  CompareResponse,
  DiscoverRequest,
  IdeaSummary,
  IdeaVersionOut,
  ProfileUpdate,
  Run,
  RunCreated,
  RunEvent,
  StudentProfile,
  TokenResponse,
  ValidateRequest,
  WhatIfApplyRequest,
} from './types'

let accessToken: string | null = null

function storedToken(): string | null {
  if (accessToken) return accessToken
  try { accessToken = window.sessionStorage.getItem('ideagen_access_token') } catch { return null }
  return accessToken
}

function saveToken(token: string): void {
  accessToken = token
  try { window.sessionStorage.setItem('ideagen_access_token', token) } catch { /* memory token remains available */ }
}

function clearToken(): void {
  accessToken = null
  try { window.sessionStorage.removeItem('ideagen_access_token') } catch { /* already unauthenticated */ }
}

export function logout(): void {
  clearToken()
}

function apiUrl(path: string): string {
  const base = window.__CONFIG__?.apiBaseUrl?.trim()
  if (!base) return path
  return `${base.replace(/\/$/, '')}/${path.replace(/^\//, '')}`
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = storedToken()
  const response = await fetch(apiUrl(path), {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  })
  if (response.status === 401) {
    clearToken()
    window.dispatchEvent(new Event('ideagen:unauthorized'))
  }
  if (!response.ok) {
    throw new Error(`Request failed (${response.status})`)
  }
  return (await response.json()) as T
}

export function login(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  }).then((result) => { saveToken(result.access_token); return result })
}

export function register(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>('/auth/register', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  }).then((result) => { saveToken(result.access_token); return result })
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

export function challengeClaim(ideaId: string, input: ChallengeRequest): Promise<ChallengeResponse> {
  return request(`/ideas/${encodeURIComponent(ideaId)}/challenge`, {
    method: 'POST', body: JSON.stringify(input),
  })
}

export function applyWhatIf(ideaId: string, input: WhatIfApplyRequest): Promise<RunCreated> {
  return request(`/ideas/${encodeURIComponent(ideaId)}/whatif`, {
    method: 'POST', body: JSON.stringify(input),
  })
}

export function listIdeas(): Promise<IdeaSummary[]> {
  return request('/ideas')
}

export function listIdeaVersions(ideaId: string): Promise<IdeaVersionOut[]> {
  return request(`/ideas/${encodeURIComponent(ideaId)}/versions`)
}

export function compareIdeas(
  a: { ideaId: string; version: number },
  b: { ideaId: string; version: number },
): Promise<CompareResponse> {
  const query = new URLSearchParams({ a: `${a.ideaId}:${a.version}`, b: `${b.ideaId}:${b.version}` })
  return request(`/compare?${query.toString()}`)
}

export function startDiscover(input: DiscoverRequest): Promise<RunCreated> {
  return request('/discover', { method: 'POST', body: JSON.stringify(input) })
}

export function startValidate(input: ValidateRequest): Promise<RunCreated> {
  return request('/validate', { method: 'POST', body: JSON.stringify(input) })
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
  const eventsUrl = new URL(apiUrl(`/runs/${encodeURIComponent(runId)}/events`), window.location.origin)
  const token = storedToken()
  if (token) eventsUrl.searchParams.set('access_token', token)
  const source = new EventSource(eventsUrl)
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
