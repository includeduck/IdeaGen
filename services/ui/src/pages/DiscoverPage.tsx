import { useEffect, useState } from 'react'
import { answerQuestion, startDiscover, submitApproval, subscribeToRun } from '../api/client'
import type { RunEvent } from '../api/types'

export function DiscoverPage() {
  const [niche, setNiche] = useState('')
  const [runId, setRunId] = useState('')
  const [events, setEvents] = useState<RunEvent[]>([])
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const latest = events.at(-1)
  const question = [...events].reverse().find((event) => event.question)?.question
  const approval = [...events].reverse().find((event) => event.approval)?.approval

  useEffect(() => {
    if (!runId) return
    return subscribeToRun(runId, (event) => {
      setEvents((current) => current.some((item) => item.seq === event.seq) ? current : [...current, event])
    }, () => setError('The live progress stream disconnected.'))
  }, [runId])

  async function discover(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    setEvents([])
    try {
      const created = await startDiscover({ niche: niche.trim() || undefined, count: 5 })
      setRunId(created.run_id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start Discover.')
    }
  }

  async function sendAnswer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question || !runId) return
    try {
      await answerQuestion(runId, { question_id: question.question_id, answer })
      setAnswer('')
      setEvents((current) => current.filter((item) => item.question?.question_id !== question.question_id))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not submit your answer.') }
  }

  async function decideApproval(approve: boolean) {
    if (!approval || !runId) return
    try {
      await submitApproval(runId, { approval_id: approval.approval_id, approve })
      setEvents((current) => current.filter((item) => item.approval?.approval_id !== approval.approval_id))
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not record approval.') }
  }

  return <section className="discover-page">
    <h1>Discover ideas</h1>
    <form onSubmit={discover}>
      <label htmlFor="niche">What area are you curious about?</label>
      <input id="niche" value={niche} onChange={(event) => setNiche(event.target.value)} placeholder="For example, student wellbeing" />
      <button type="submit">Find ideas</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {runId && <section aria-label="Run progress" aria-live="polite">
      <h2>Progress <small>{latest?.status ?? 'connecting'}</small></h2>
      <ol>{events.map((event) => <li key={event.seq}>
        {event.agent && <strong>{event.agent}: </strong>}{event.tool && <strong>{event.tool}: </strong>}
        {event.message || event.type.replaceAll('_', ' ')}
        {event.step_cost_usd ? ` · $${event.step_cost_usd.toFixed(4)}` : ''}
        {event.spent_usd !== undefined && event.budget_usd != null ? ` · $${event.spent_usd.toFixed(4)} / $${event.budget_usd.toFixed(2)}` : ''}
      </li>)}</ol>
    </section>}
    {question && <form onSubmit={sendAnswer} aria-label="Clarifying question">
      <h2>{question.text}</h2>
      {question.options?.map((option) => <label key={option}><input type="radio" name="answer" value={option} checked={answer === option} onChange={() => setAnswer(option)} />{option}</label>)}
      {!question.options?.length && <input aria-label="Your answer" value={answer} onChange={(event) => setAnswer(event.target.value)} />}
      <button type="submit" disabled={!answer}>Answer</button>
    </form>}
    {approval && <section aria-label="Approval required">
      <h2>Approval required</h2><p>{approval.message}</p>
      <p>{approval.action} · projected ${ (approval.spent_usd + approval.estimated_cost_usd).toFixed(2)} / ${approval.budget_usd.toFixed(2)}</p>
      <button onClick={() => void decideApproval(true)}>Approve</button>
      <button onClick={() => void decideApproval(false)}>Stop here</button>
    </section>}
  </section>
}
