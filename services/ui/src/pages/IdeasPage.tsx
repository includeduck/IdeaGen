import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { listIdeas } from '../api/client'
import type { IdeaSummary } from '../api/types'

export function IdeasPage() {
  const [ideas, setIdeas] = useState<IdeaSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    void listIdeas().then((value) => {
      if (active) setIdeas(value)
    }).catch((cause: unknown) => {
      if (active) setError(cause instanceof Error ? cause.message : 'Could not load idea history.')
    })
    return () => { active = false }
  }, [])

  if (error) return <p className="notice" role="alert">{error}</p>
  if (!ideas) return <p className="notice" role="status">Loading idea history…</p>

  return (
    <section className="history-card" aria-labelledby="ideas-title">
      <div className="section-heading">
        <div>
          <p className="eyebrow">Your workspace</p>
          <h1 id="ideas-title">Idea history</h1>
        </div>
        <Link className="secondary-link" to="/compare">Compare ideas</Link>
      </div>
      {ideas.length === 0 ? <p>No saved ideas yet.</p> : (
        <ul className="idea-history-list">
          {ideas.map((idea) => (
            <li key={idea.idea_id}>
              <Link to={`/ideas/${encodeURIComponent(idea.idea_id)}`}>
                <strong>{idea.title}</strong>
                <span>{idea.latest_verdict ?? 'No verdict'} · v{idea.latest_version}</span>
                <span>{idea.latest_score == null ? 'Not scored' : `${idea.latest_score.toFixed(1)} / 100`}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
