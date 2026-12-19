import { useCallback, useEffect, useState } from 'react'
import { api, type Health } from './api'
import { NewTicketTab } from './components/NewTicketTab'
import { SearchTab } from './components/SearchTab'
import { TicketsTab } from './components/TicketsTab'

type Tab = 'new' | 'search' | 'tickets'

export default function App() {
  const [tab, setTab] = useState<Tab>('new')
  const [health, setHealth] = useState<Health | null>(null)
  const [healthError, setHealthError] = useState(false)
  const [refreshKey, setRefreshKey] = useState(0)

  const refresh = useCallback(() => setRefreshKey((k) => k + 1), [])

  useEffect(() => {
    api
      .health()
      .then((h) => {
        setHealth(h)
        setHealthError(false)
      })
      .catch(() => setHealthError(true))
  }, [refreshKey])

  const tabs: { id: Tab; label: string }[] = [
    { id: 'new', label: 'New ticket' },
    { id: 'search', label: 'Search history' },
    { id: 'tickets', label: `Tickets${health ? ` (${health.created_tickets})` : ''}` },
  ]

  return (
    <div className="app">
      <header className="top">
        <div>
          <h1>Ticket Similarity Assistant</h1>
          <p className="subtitle">Solari Analytics support · see how we solved it before</p>
        </div>
        <div className="health">
          {healthError && <span className="pill pill-error">API unreachable</span>}
          {health && (
            <>
              <span className={`pill pill-mode`} title={health.mode !== health.requested_mode ? 'Embedding model unavailable: fell back to keywords' : ''}>
                {health.mode === 'hybrid' ? 'Hybrid (keywords + AI)' : 'Keywords only'}
              </span>
              <span className="muted">{health.index_size} resolved tickets indexed</span>
            </>
          )}
        </div>
      </header>

      <nav className="tabs" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            role="tab"
            aria-selected={tab === t.id}
            className={tab === t.id ? 'tab active' : 'tab'}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <main>
        {/* Keep tabs mounted so switching doesn't lose what the agent typed. */}
        <div hidden={tab !== 'new'}><NewTicketTab onChanged={refresh} /></div>
        <div hidden={tab !== 'search'}><SearchTab /></div>
        <div hidden={tab !== 'tickets'}><TicketsTab refreshKey={refreshKey} onChanged={refresh} /></div>
      </main>
    </div>
  )
}
