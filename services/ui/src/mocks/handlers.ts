import { http, HttpResponse } from 'msw'
import runDoneFixture from '../../../../schemas/examples/run_done.json'
import runEventsFixture from '../../../../schemas/examples/run_events.json'
import studentProfileFixture from '../../../../schemas/examples/student_profile.json'
import insufficientVerdictFixture from '../../../../schemas/examples/verdict_insufficient_evidence.json'
import type { ApproveRequest, ProfileUpdate, Run, RunCreated, RunEvent, StudentProfile, TokenResponse, Verdict } from '../api/types'

const runDone = runDoneFixture as Run
const insufficientVerdict = insufficientVerdictFixture as Verdict
const studentProfile = studentProfileFixture as StudentProfile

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
  http.post('*/runs/:id/answer', () => HttpResponse.json(runDone)),
  http.post('*/runs/:id/approve', ({ request }) => request.json().then((body) => {
    const input = body as ApproveRequest
    return HttpResponse.json({ ...runDone, status: input.approve ? 'running' : 'stopped_budget' })
  })),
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
    return HttpResponse.json(runDone)
  }),
]
