import { useEffect, useState, type FormEvent } from 'react'
import { getProfile, saveProfile } from '../api/client'
import type { ProfileUpdate } from '../api/types'

const emptyProfile: ProfileUpdate = {
  skills: [],
  hours_per_week: 8,
  weeks_available: 8,
  team_size: 1,
  compute: 'laptop',
  goal: 'portfolio',
  interests: [],
}

export function ProfilePage() {
  const [profile, setProfile] = useState<ProfileUpdate>(emptyProfile)
  const [message, setMessage] = useState('Loading your profile…')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    void getProfile()
      .then(({ user_id: _userId, profile_version: _version, ...saved }) => {
        if (active) {
          setProfile(saved)
          setMessage('Profile loaded.')
        }
      })
      .catch(() => { if (active) setMessage('A profile could not be loaded yet. You can still start a new one.') })
    return () => { active = false }
  }, [])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    try {
      await saveProfile(profile)
      setMessage('Profile saved.')
    } catch {
      setMessage('We could not save this profile. Try again.')
    } finally {
      setBusy(false)
    }
  }

  function update<Key extends keyof ProfileUpdate>(key: Key, value: ProfileUpdate[Key]) {
    setProfile((current) => ({ ...current, [key]: value }))
  }

  return (
    <section className="profile-card">
      <p className="eyebrow">Personalize your recommendations</p>
      <h1>Your project profile</h1>
      <p className="form-intro">Tell IdeaGen what you can build with the time, skills, and compute you have.</p>
      <form onSubmit={submit}>
        <label htmlFor="skills">Skills</label>
        <input
          id="skills"
          value={profile.skills?.join(', ') ?? ''}
          onChange={(event) => update('skills', event.target.value.split(',').map((item) => item.trim()).filter(Boolean))}
          placeholder="Python, design, data analysis"
        />
        <div className="form-grid">
          <div>
            <label htmlFor="hours">Hours per week</label>
            <input id="hours" type="number" min="0.5" max="168" step="0.5" value={profile.hours_per_week}
              onChange={(event) => update('hours_per_week', Number(event.target.value))} required />
          </div>
          <div>
            <label htmlFor="weeks">Weeks available</label>
            <input id="weeks" type="number" min="1" max="104" value={profile.weeks_available}
              onChange={(event) => update('weeks_available', Number(event.target.value))} required />
          </div>
          <div>
            <label htmlFor="team">Team size</label>
            <input id="team" type="number" min="1" max="10" value={profile.team_size ?? 1}
              onChange={(event) => update('team_size', Number(event.target.value))} required />
          </div>
          <div>
            <label htmlFor="compute">Compute</label>
            <select id="compute" value={profile.compute ?? 'laptop'}
              onChange={(event) => update('compute', event.target.value as ProfileUpdate['compute'])}>
              <option value="laptop">Laptop</option>
              <option value="free_gpu">Free GPU</option>
              <option value="paid">Paid compute</option>
            </select>
          </div>
        </div>
        <label htmlFor="goal">Goal</label>
        <select id="goal" value={profile.goal} onChange={(event) => update('goal', event.target.value as ProfileUpdate['goal'])}>
          <option value="startup">Startup</option>
          <option value="portfolio">Portfolio</option>
          <option value="course_project">Course project</option>
        </select>
        <label htmlFor="interests">Interests</label>
        <input id="interests" value={profile.interests?.join(', ') ?? ''}
          onChange={(event) => update('interests', event.target.value.split(',').map((item) => item.trim()).filter(Boolean))}
          placeholder="Education, climate, health" />
        <button className="primary-button" type="submit" disabled={busy}>
          {busy ? 'Saving…' : 'Save profile'}
        </button>
      </form>
      <p role="status" className="form-message">{message}</p>
    </section>
  )
}
