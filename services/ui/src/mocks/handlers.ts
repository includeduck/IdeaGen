import { http, HttpResponse } from 'msw'
import runDoneFixture from '../../../../schemas/examples/run_done.json'
import studentProfileFixture from '../../../../schemas/examples/student_profile.json'
import insufficientVerdictFixture from '../../../../schemas/examples/verdict_insufficient_evidence.json'
import type { ProfileUpdate, Run, StudentProfile, TokenResponse, Verdict } from '../api/types'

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
