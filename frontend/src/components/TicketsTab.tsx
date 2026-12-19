import { useEffect, useState } from 'react'
import { api, type Ticket } from '../api'
import { ResolveForm } from './ResolveForm'

interface Props {
  refreshKey: number
  onChanged: () => void
}

export function TicketsTab({ refreshKey, onChanged }: Props) {
  const [tickets, setTickets] = useState<Ticket[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [resolving, setResolving] = useState<string | null>(null)

  useEffect(() => {
    api
      .listTickets()
      .then((t) => {
        setTickets(t)
        setError(null)
      })
      .catch((err: Error) => setError(err.message))
  }, [refreshKey])

  if (error) return <p className="error">{error}</p>
  if (tickets === null) return <p className="muted">Loading…</p>
  if (tickets.length === 0) {
    return (
      <div className="tab-body">
        <p className="muted">No tickets created yet in this session. Create one on the New ticket tab.</p>
      </div>
    )
  }

  return (
    <div className="tab-body">
      <p className="intro">Tickets created in this session. Resolve one to make it searchable for the next agent.</p>
      <ul className="ticket-list">
        {tickets.map((t) => (
          <li key={t.ticket_id} className="ticket-row">
            <div className="ticket-row-head">
              <span className="ticket-id">{t.ticket_id}</span>
              <span className="ticket-subject">{t.subject || t.description}</span>
              <span className={`status status-${t.status}`}>{t.status}</span>
              {t.status === 'open' && (
                <button type="button" onClick={() => setResolving(resolving === t.ticket_id ? null : t.ticket_id)}>
                  {resolving === t.ticket_id ? 'Cancel' : 'Resolve'}
                </button>
              )}
            </div>
            {t.status === 'resolved' && t.resolution_notes && <p className="row-notes">{t.resolution_notes}</p>}
            {resolving === t.ticket_id && (
              <ResolveForm
                ticket={t}
                onResolved={() => {
                  setResolving(null)
                  onChanged()
                }}
              />
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}
