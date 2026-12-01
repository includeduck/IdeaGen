import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { login, register } from '../api/client'

type AuthMode = 'login' | 'register'

export function AuthPage({ mode }: { mode: AuthMode }) {
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const isLogin = mode === 'login'

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const data = new FormData(event.currentTarget)
    setBusy(true)
    setMessage('')
    try {
      const action = isLogin ? login : register
      const result = await action(String(data.get('email')), String(data.get('password')))
      setMessage(`Signed ${isLogin ? 'in' : 'up'} successfully. Session ${result.user_id} is ready.`)
    } catch {
      setMessage('We could not complete that request. Try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="auth-card">
      <p className="eyebrow">Your project workspace</p>
      <h1>{isLogin ? 'Welcome back' : 'Create your account'}</h1>
      <p className="form-intro">Save your profile and keep each idea decision tied to its evidence.</p>
      <form onSubmit={submit}>
        <label htmlFor={`${mode}-email`}>Email</label>
        <input id={`${mode}-email`} name="email" type="email" autoComplete="email" required />
        <label htmlFor={`${mode}-password`}>Password</label>
        <input
          id={`${mode}-password`}
          name="password"
          type="password"
          autoComplete={isLogin ? 'current-password' : 'new-password'}
          minLength={isLogin ? 1 : 8}
          maxLength={128}
          required
        />
        <button className="primary-button" type="submit" disabled={busy}>
          {busy ? 'Working…' : isLogin ? 'Sign in' : 'Create account'}
        </button>
      </form>
      {message && <p role="status" className="form-message">{message}</p>}
      <p className="form-switch">
        {isLogin ? 'New to IdeaGen?' : 'Already have an account?'}{' '}
        <Link to={isLogin ? '/register' : '/login'}>{isLogin ? 'Create an account' : 'Sign in'}</Link>
      </p>
    </section>
  )
}
