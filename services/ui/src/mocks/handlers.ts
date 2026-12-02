import { http, HttpResponse } from 'msw'
import runDoneFixture from '../../../../schemas/examples/run_done.json'
import runEventsFixture from '../../../../schemas/examples/run_events.json'
import studentProfileFixture from '../../../../schemas/examples/student_profile.json'
import insufficientVerdictFixture from '../../../../schemas/examples/verdict_insufficient_evidence.json'
import type { ApproveRequest, ChallengeResponse, CompareResponse, IdeaSummary, IdeaVersionOut, ProfileUpdate, Run, RunCreated, RunEvent, StudentProfile, TokenResponse, ValidateRequest, Verdict } from '../api/types'

const runDone = runDoneFixture as Run
const insufficientVerdict = insufficientVerdictFixture as Verdict
const studentProfile = studentProfileFixture as StudentProfile
const dimensions = ['demand_pain', 'competition', 'differentiation', 'feasibility', 'risk', 'learning'] as const
const ideaSummaries: IdeaSummary[] = [
  {
    idea_id: 'idea_5', title: 'Campus Marketplace', origin: 'own', latest_version: 1,
    latest_verdict: 'GO', latest_score: 70.5, updated_at: '2026-12-01T09:00:00Z',
  },
  {
    idea_id: 'idea_6', title: 'Study Planner', origin: 'generated', latest_version: 1,
    latest_verdict: 'INSUFFICIENT_EVIDENCE', latest_score: null, updated_at: '2026-12-01T10:00:00Z',
  },
]
const versions: IdeaVersionOut[] = [
  {
    idea_id: 'idea_5', version: 1, text: 'A marketplace for campus services.',
    change_note: 'Original idea', created_at: '2026-12-01T09:00:00Z', verdict: runDone.verdict,
  },
]
const comparison: CompareResponse = {
  a: { idea_id: 'idea_5', version: 1, title: 'Campus Marketplace', verdict: 'GO', score: 70.5 },
  b: { idea_id: 'idea_6', version: 1, title: 'Study Planner', verdict: 'INSUFFICIENT_EVIDENCE', score: null },
  rows: dimensions.map((dimension, index) => ({
    dimension,
    a_score: index === 1 ? 2 : 3.5,
    b_score: index === 2 ? null : 3,
    a_confidence: 0.7,
    b_confidence: 0.55,
  })) as CompareResponse['rows'],
}

const tokenResponse: TokenResponse = {
  access_token: 'mock-access-token',
  token_type: 'bearer',
  expires_in: 3600,
  user_id: studentProfile.user_id,
}

export const handlers = [
  http.post('*/auth/login', () => HttpResponse.json(tokenResponse)),
  http.post('*/auth/register', () => HttpResponse.json(tokenResponse, { status: 201 })),
  http.get('*/profile', () => HttpResponse.json(studentProfile)),
  http.put('*/profile', async ({ request }) => {
    const update = (await request.json()) as ProfileUpdate
    return HttpResponse.json({ ...studentProfile, ...update })
  }),
  http.post('*/discover', () => HttpResponse.json<RunCreated>({ run_id: 'run_90', status: 'running' })),
  http.post('*/validate', async ({ request }) => {
    const input = await request.json() as ValidateRequest
    if (input.title.length < 3 || input.description.length < 10) return HttpResponse.json({ error: 'validation_error' }, { status: 422 })
    return HttpResponse.json<RunCreated>({ run_id: 'run_90', status: 'running' }, { status: 202 })
  }),
  http.post('*/runs/:id/answer', () => HttpResponse.json(runDone)),
  http.post('*/runs/:id/approve', ({ request }) => request.json().then((body) => {
    const input = body as ApproveRequest
    return HttpResponse.json({ ...runDone, status: input.approve ? 'running' : 'stopped_budget' })
  })),
  http.post('*/ideas/:id/whatif', () => HttpResponse.json<RunCreated>({ run_id: 'run_92', status: 'running' }, { status: 202 })),
  http.post('*/ideas/:id/challenge', () => {
    const verdict = runDone.verdict!
    return HttpResponse.json<ChallengeResponse>({
      outcome: 'removed',
      reason: 'The cited evidence does not support the claim.',
      evidence_ids: ['card_8f21#c2'],
      verdict: { ...verdict, version: 2, run_id: 'run_92', verdict: 'PIVOT', score: 69 },
    })
  }),
  http.get('*/ideas', () => HttpResponse.json(ideaSummaries)),
  http.get('*/ideas/:id/versions', ({ params }) => {
    if (params.id === 'idea_5') return HttpResponse.json(versions)
    return HttpResponse.json([])
  }),
  http.get('*/compare', () => HttpResponse.json(comparison)),
  http.get('*/runs/:id/events', () => {
    const body = (runEventsFixture as RunEvent[]).map((event) =>
      `id: ${event.seq}\nevent: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`,
    ).join('')
    return new HttpResponse(body, { headers: { 'Content-Type': 'text/event-stream' } })
  }),
  http.get('*/runs/:id', ({ params }) => {
    if (params.id === 'run_91') {
      return HttpResponse.json({
        ...runDone,
        run_id: 'run_91',
        idea_id: 'idea_6',
        verdict: { ...insufficientVerdict, run_id: 'run_91', idea_id: 'idea_6' },
      })
    }
    if (params.id === 'run_92') {
      return HttpResponse.json({
        ...runDone,
        run_id: 'run_92',
        verdict: { ...runDone.verdict!, version: 2, run_id: 'run_92', score: 73.5, stability: 'STABLE' },
      })
    }
    return HttpResponse.json(runDone)
  }),
]
