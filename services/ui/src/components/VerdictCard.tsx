import { useState } from 'react'
import { applyWhatIf, challengeClaim } from '../api/client'
import type { Dimension, Verdict } from '../api/types'

const gateLabels: Record<string, string> = {
  evidence: 'Evidence',
  feasibility: 'Feasibility',
  risk: 'Risk',
  duplicate: 'Duplicate',
}

const dimensionLabels: Record<string, string> = {
  demand_pain: 'Demand and pain',
  competition: 'Competition',
  differentiation: 'Differentiation',
  feasibility: 'Feasibility',
  risk: 'Risk',
  learning: 'Learning value',
}

function titleCase(value: string): string {
  return value.replaceAll('_', ' ').replace(/\b\w/g, (letter) => letter.toUpperCase())
}

export function VerdictCard({
  verdict,
  onVerdictChange,
  onWhatIfCreated,
}: {
  verdict: Verdict
  onVerdictChange?: (value: Verdict) => void
  onWhatIfCreated?: (runId: string) => void
}) {
  const insufficient = verdict.verdict === 'INSUFFICIENT_EVIDENCE'
  const [pendingChallenge, setPendingChallenge] = useState<string | null>(null)
  const [pendingSuggestion, setPendingSuggestion] = useState<number | null>(null)
  const [actionMessage, setActionMessage] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)

  async function submitChallenge(dimension: string, claim: string) {
    setPendingChallenge(dimension)
    setActionError(null)
    setActionMessage(null)
    try {
      const response = await challengeClaim(verdict.idea_id, {
        version: verdict.version,
        dimension: dimension as Dimension,
        claim,
      })
      onVerdictChange?.(response.verdict)
      setActionMessage(
        `Challenge ${response.outcome}: ${response.reason}${response.evidence_ids?.length ? ` Evidence: ${response.evidence_ids.join(', ')}` : ''}`,
      )
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : 'Could not check this challenge.')
    } finally {
      setPendingChallenge(null)
    }
  }

  async function applySuggestion(index: number) {
    setPendingSuggestion(index)
    setActionError(null)
    setActionMessage(null)
    try {
      const created = await applyWhatIf(verdict.idea_id, {
        version: verdict.version,
        suggestion_index: index,
      })
      setActionMessage(`Version ${verdict.version + 1} run created: ${created.run_id}`)
      onWhatIfCreated?.(created.run_id)
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : 'Could not apply this change.')
    } finally {
      setPendingSuggestion(null)
    }
  }

  return (
    <article className="verdict-card" aria-labelledby="verdict-title">
      <div className="verdict-heading">
        <div>
          <p className="eyebrow">Idea validation · {verdict.idea_id} · v{verdict.version}</p>
          <h1 id="verdict-title">Your verdict</h1>
        </div>
        <div className={`verdict-pill verdict-${verdict.verdict.toLowerCase().replaceAll('_', '-')}`}>
          {verdict.verdict}
          {verdict.stability && <span> · {verdict.stability}</span>}
        </div>
      </div>

      <div className="headline-metrics">
        <div className="metric">
          <span className="metric-label">Weighted score</span>
          <strong>{verdict.score === null ? 'Not scored' : `${verdict.score.toFixed(2)} / 100`}</strong>
        </div>
        <div className="metric">
          <span className="metric-label">Confidence</span>
          <strong>{(verdict.confidence * 100).toFixed(1)}%</strong>
        </div>
        <div className="metric">
          <span className="metric-label">Weakest dimension</span>
          <strong>{verdict.weakest_dimension ? dimensionLabels[verdict.weakest_dimension] : '—'}</strong>
        </div>
      </div>

      {insufficient && verdict.missing && verdict.missing.length > 0 && (
        <section className="missing-panel" aria-labelledby="missing-title">
          <h2 id="missing-title">What is missing</h2>
          <p>{verdict.score === null
            ? 'This verdict is not scored because the available evidence is insufficient. The system has not guessed a score.'
            : 'The available evidence is insufficient for a confident verdict. The displayed score is provisional.'}</p>
          <ul>{verdict.missing.map((item) => <li key={item}>{item}</li>)}</ul>
        </section>
      )}

      <section aria-labelledby="gate-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Decision path</p>
            <h2 id="gate-title">Hard gates</h2>
          </div>
          {verdict.deciding_gate && <span className="subtle">Decided by {gateLabels[verdict.deciding_gate]}</span>}
        </div>
        <ul className="gate-list">
          {Object.entries(verdict.gates).map(([gate, result]) => (
            <li className="gate-row" key={gate}>
              <span className={`status-dot status-${result.status}`} aria-hidden="true" />
              <span className="gate-name">{gateLabels[gate] ?? titleCase(gate)}</span>
              <span className={`gate-status gate-status-${result.status}`}>{result.status}</span>
              {result.detail && <p className="gate-detail">{result.detail}</p>}
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="scores-title">
        <div className="section-heading">
          <div>
            <p className="eyebrow">Six dimensions</p>
            <h2 id="scores-title">Scores and evidence</h2>
          </div>
        </div>
        <div className="score-list">
          {verdict.scores.map((item) => (
            <article className="score-row" key={item.dimension}>
              <div className="score-row-title">
                <div>
                  <h3>{dimensionLabels[item.dimension] ?? titleCase(item.dimension)}</h3>
                  <p>{item.reason || item.abstain_reason || 'No scoring explanation provided.'}</p>
                </div>
                <strong>{item.score === null ? 'Abstained' : `${item.score.toFixed(1)} / 5`}</strong>
              </div>
              <div className="score-row-meta">
                <span>Confidence {(item.confidence * 100).toFixed(0)}%</span>
                <span>Weight {verdict.weights[item.dimension]}%</span>
                <span className="evidence-refs">
                  Evidence: {item.evidence_ids?.length ? item.evidence_ids.join(', ') : 'none'}
                </span>
              </div>
              {item.score !== null && item.reason && (
                <button
                  className="secondary-button"
                  type="button"
                  disabled={pendingChallenge !== null}
                  onClick={() => void submitChallenge(item.dimension, item.reason ?? '')}
                >
                  {pendingChallenge === item.dimension ? 'Checking claim…' : 'Challenge this claim'}
                </button>
              )}
            </article>
          ))}
        </div>
      </section>

      {verdict.sensitivity && (
        <section className="sensitivity-panel" aria-labelledby="sensitivity-title">
          <div className="section-heading">
            <div>
              <p className="eyebrow">Stability check</p>
              <h2 id="sensitivity-title">Small changes can move the result</h2>
            </div>
            <span className="subtle">{verdict.sensitivity.flipped} of {verdict.sensitivity.runs} runs changed the verdict</span>
          </div>
          {(verdict.sensitivity.flips?.length ?? 0) > 0 && (
            <ul className="flip-list">
              {(verdict.sensitivity.flips ?? []).map((flip) => (
                <li key={flip.description}>
                  <span>{flip.description}</span>
                  <strong>{flip.new_score.toFixed(2)} · {flip.new_verdict}</strong>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {verdict.what_would_make_go && verdict.what_would_make_go.length > 0 && (
        <section className="whatif-panel" aria-labelledby="whatif-title">
          <p className="eyebrow">Next experiment</p>
          <h2 id="whatif-title">What would make this GO?</h2>
          <ul>
            {verdict.what_would_make_go.map((suggestion) => (
              <li key={suggestion.change}>
                <span>{suggestion.change}</span>
                <div className="suggestion-action">
                  {typeof suggestion.new_score === 'number' && (
                    <strong>{suggestion.new_score.toFixed(2)} · {suggestion.new_stability ?? 'Unconfirmed'}</strong>
                  )}
                  <button
                    className="secondary-button"
                    type="button"
                    disabled={pendingSuggestion !== null}
                    onClick={() => void applySuggestion(verdict.what_would_make_go!.indexOf(suggestion))}
                  >
                    {pendingSuggestion === verdict.what_would_make_go!.indexOf(suggestion) ? 'Applying…' : `Apply as version ${verdict.version + 1}`}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {actionError && <p className="form-message" role="alert">{actionError}</p>}
      {actionMessage && <p className="form-message" role="status">{actionMessage}</p>}

      {Object.keys(verdict.weights).length > 0 && (
        <details className="weights-panel">
          <summary>Scoring weights and thresholds</summary>
          <p>
            T_go {verdict.thresholds.T_go} · T_no {verdict.thresholds.T_no} ·
            {' '}floor {verdict.thresholds.floor} / 5
          </p>
          <p>Rule config: {verdict.versions.config}; rubric set: {verdict.versions.rubrics}</p>
        </details>
      )}
    </article>
  )
}
