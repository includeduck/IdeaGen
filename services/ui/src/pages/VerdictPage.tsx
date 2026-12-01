import { useEffect, useState } from 'react'
import { useParams } from 'react-router-dom'
import { getRun } from '../api/client'
import type { Run } from '../api/types'
import { VerdictCard } from '../components/VerdictCard'

export function VerdictPage() {
  const { id = '' } = useParams()
  const [result, setResult] = useState<{ id: string; run?: Run; error?: string }>({ id })

  useEffect(() => {
    let active = true
    void getRun(id)
      .then((value) => { if (active) setResult({ id, run: value }) })
      .catch((cause: unknown) => {
        if (active) setResult({ id, error: cause instanceof Error ? cause.message : 'Could not load this run.' })
      })
    return () => { active = false }
  }, [id])

  const current = result.id === id ? result : { id }
  const run = current.run
  const error = current.error
  if (error) return <p className="notice" role="alert">{error}</p>
  if (!run) return <p className="notice" role="status">Loading verdict…</p>
  if (!run.verdict) return <p className="notice">This run does not have a verdict yet.</p>
  return <VerdictCard verdict={run.verdict} />
}
