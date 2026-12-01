import { BrowserRouter, Link, Navigate, Route, Routes } from 'react-router-dom'
import { LoginPage } from './pages/LoginPage'
import { ProfilePage } from './pages/ProfilePage'
import { RegisterPage } from './pages/RegisterPage'
import { VerdictPage } from './pages/VerdictPage'
import './App.css'

function Shell() {
  return (
    <BrowserRouter>
      <div className="app-shell">
        <header className="topbar">
          <Link className="brand" to="/runs/run_90" aria-label="IdeaGen home">
            <span className="brand-mark" aria-hidden="true">I</span>
            <span>IdeaGen</span>
          </Link>
          <nav aria-label="Main navigation">
            <Link to="/profile">Profile</Link>
            <Link to="/runs/run_90">Verdict</Link>
            <Link to="/login">Sign in</Link>
          </nav>
        </header>
        <main>
          <Routes>
            <Route path="/" element={<Navigate to="/runs/run_90" replace />} />
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/runs/:id" element={<VerdictPage />} />
            <Route path="*" element={<p className="notice">Page not found.</p>} />
          </Routes>
        </main>
        <footer>Evidence first. Decisions by deterministic rules.</footer>
      </div>
    </BrowserRouter>
  )
}

export default Shell
