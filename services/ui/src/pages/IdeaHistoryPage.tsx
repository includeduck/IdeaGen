import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { listIdeaVersions } from '../api/client'
import type { IdeaVersionOut } from '../api/types'

export function IdeaHistoryPage() {
  const { id = '' } = useParams()
  const [result, setResult] = useState<{ id: string; versions?: IdeaVersionOut[]; error?: string }>({ id })

  useEffect(() => {
    let active = true
    void listIdeaVersions(id).then((value) => {
      if (active) setResult({ id, versions: value })
    }).catch((cause: unknown) => {
      if (active) setResult({ id, error: cause instanceof Error ? cause.message : 'Could not load idea versions.' })
    })
    return () => { active = false }
  }, [id])

  const current = result.id === id ? result : { id }
  const versions = current.versions
  const error = current.error
  if (error) return <p className="notice" role="alert">{error}</p>
  if (!versions) return <p className="notice" role="status">Loading versions…</p>

  return (
    <section className="history-card" aria-labelledby="versions-title">
      <p className="eyebrow">Saved idea · {id}</p>
      <h1 id="versions-title">Versions</h1>
      <ul className="version-list">
        {versions.map((version) => (
          <li key={`${version.idea_id}:${version.version}`}>
            <div>
              <h2>Version {version.version}</h2>
              <p>{version.change_note || 'Original idea'}</p>
              <p>{version.text}</p>
              <time dateTime={version.created_at}>{new Date(version.created_at).toLocaleString()}</time>
            </div>
            {version.verdict && <Link to={`/runs/${encodeURIComponent(version.verdict.run_id)}`}>View verdict</Link>}
          </li>
        ))}
      </ul>
      <Link className="secondary-link" to="/ideas">Back to all ideas</Link>
    </section>
  )
}
