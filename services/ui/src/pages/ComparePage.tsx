import { useState, type FormEvent } from 'react'
import { compareIdeas } from '../api/client'
import type { CompareResponse, Dimension } from '../api/types'

const dimensions: Record<Dimension, string> = {
  demand_pain: 'Demand and pain',
  competition: 'Competition',
  differentiation: 'Differentiation',
  feasibility: 'Feasibility',
  risk: 'Risk',
  learning: 'Learning value',
}

function parseVersionRef(value: string): { ideaId: string; version: number } | null {
  const match = /^(.+):([1-9]\d*)$/.exec(value.trim())
  return match ? { ideaId: match[1], version: Number(match[2]) } : null
}

export function ComparePage() {
  const [a, setA] = useState('idea_5:1')
  const [b, setB] = useState('idea_6:1')
  const [result, setResult] = useState<CompareResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const refA = parseVersionRef(a)
    const refB = parseVersionRef(b)
    if (!refA || !refB) {
      setError('Enter each idea as idea_id:version, for example idea_5:1.')
      setResult(null)
      return
    }
    setLoading(true)
    setError(null)
    try {
      setResult(await compareIdeas(refA, refB))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not compare these ideas.')
      setResult(null)
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="history-card" aria-labelledby="compare-title">
      <p className="eyebrow">U9 · Six dimensions</p>
      <h1 id="compare-title">Compare ideas</h1>
      <form className="compare-form" onSubmit={(event) => void submit(event)}>
        <label>Idea A · idea_id:version<input aria-label="Idea A" value={a} onChange={(event) => setA(event.target.value)} /></label>
        <label>Idea B · idea_id:version<input aria-label="Idea B" value={b} onChange={(event) => setB(event.target.value)} /></label>
        <button className="primary-button" type="submit" disabled={loading}>{loading ? 'Comparing…' : 'Compare'}</button>
      </form>
      {error && <p className="form-message" role="alert">{error}</p>}
      {result && (
        <div className="comparison-result" aria-live="polite">
          <div className="comparison-headings">
            <h2>{result.a.title} · v{result.a.version}<span>{result.a.verdict} · {result.a.score == null ? 'Not scored' : `${result.a.score.toFixed(1)} / 100`}</span></h2>
            <h2>{result.b.title} · v{result.b.version}<span>{result.b.verdict} · {result.b.score == null ? 'Not scored' : `${result.b.score.toFixed(1)} / 100`}</span></h2>
          </div>
          <table aria-label="Idea comparison across six dimensions">
            <thead><tr><th>Dimension</th><th>{result.a.title}</th><th>{result.b.title}</th></tr></thead>
            <tbody>
              {result.rows.map((row) => (
                <tr key={row.dimension}>
                  <th scope="row">{dimensions[row.dimension]}</th>
                  <td>{row.a_score == null ? 'Abstained' : `${row.a_score.toFixed(1)} / 5`} · {Math.round(row.a_confidence * 100)}% confidence</td>
                  <td>{row.b_score == null ? 'Abstained' : `${row.b_score.toFixed(1)} / 5`} · {Math.round(row.b_confidence * 100)}% confidence</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
