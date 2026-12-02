import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { answerQuestion, startValidate, subscribeToRun } from '../api/client'
import type { RunEvent } from '../api/types'

export function ValidatePage() {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [runId, setRunId] = useState('')
  const [events, setEvents] = useState<RunEvent[]>([])
  const [answer, setAnswer] = useState('')
  const [error, setError] = useState('')
  const question = [...events].reverse().find((event) => event.question)?.question

  useEffect(() => {
    if (!runId) return
    return subscribeToRun(runId, (event) => {
      setEvents((current) => current.some((item) => item.seq === event.seq) ? current : [...current, event])
    }, () => setError('The validation progress stream disconnected.'))
  }, [runId])

  async function validate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    try {
      const created = await startValidate({ title: title.trim(), description: description.trim() })
      setRunId(created.run_id)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not start validation.')
    }
  }

  async function sendAnswer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!question || !runId) return
    try {
      await answerQuestion(runId, { question_id: question.question_id, answer })
      setAnswer('')
      setEvents((current) => current.filter((item) => item.question?.question_id !== question.question_id))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not submit your answer.')
    }
  }

  return (
    <section className="history-card" aria-labelledby="validate-title">
      <p className="eyebrow">U5 · Your idea</p>
      <h1 id="validate-title">Validate an idea</h1>
      {!runId && (
        <form onSubmit={(event) => void validate(event)}>
          <label htmlFor="idea-title">Idea title</label>
          <input id="idea-title" minLength={3} maxLength={200} required value={title} onChange={(event) => setTitle(event.target.value)} />
          <label htmlFor="idea-description">Describe the idea</label>
          <textarea id="idea-description" minLength={10} maxLength={5000} required rows={5} value={description} onChange={(event) => setDescription(event.target.value)} />
          <button className="primary-button" type="submit">Start validation</button>
        </form>
      )}
      {error && <p className="form-message" role="alert">{error}</p>}
      {runId && (
        <>
          <section aria-label="Run progress" aria-live="polite">
            <h2>Validation progress</h2>
            <ol>{events.map((event) => <li key={event.seq}>{event.message || event.type.replaceAll('_', ' ')}</li>)}</ol>
          </section>
          <Link className="secondary-link" to={`/runs/${encodeURIComponent(runId)}`}>Open validation result</Link>
        </>
      )}
      {question && (
        <form className="clarification-form" onSubmit={(event) => void sendAnswer(event)} aria-label="Clarifying question">
          <h2>{question.text}</h2>
          {question.options?.length ? question.options.map((option) => (
            <label key={option}><input type="radio" name="answer" value={option} checked={answer === option} onChange={() => setAnswer(option)} />{option}</label>
          )) : <input aria-label="Your answer" value={answer} onChange={(event) => setAnswer(event.target.value)} />}
          <button className="primary-button" type="submit" disabled={!answer}>Answer</button>
        </form>
      )}
    </section>
  )
}
