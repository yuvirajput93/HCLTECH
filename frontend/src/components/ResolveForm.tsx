import { useState, type FormEvent } from 'react'
import { api, type Ticket } from '../api'

interface Props {
  ticket: Ticket
  onResolved: (ticket: Ticket, indexSize: number) => void
}

export function ResolveForm({ ticket, onResolved }: Props) {
  const [notes, setNotes] = useState('')
  const [tags, setTags] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!notes.trim()) {
      setError('Describe how the ticket was resolved.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      const tagList = tags.split(',').map((t) => t.trim()).filter(Boolean)
      const res = await api.resolve(ticket.ticket_id, notes, tagList)
      onResolved(res.ticket, res.index_size)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="resolve-form" onSubmit={submit} noValidate>
      <label>
        Resolution notes for {ticket.ticket_id}
        <textarea
          rows={3}
          value={notes}
          placeholder="What fixed it? This is what the next agent will see."
          onChange={(e) => setNotes(e.target.value)}
        />
      </label>
      <label>
        Tags <span className="muted">(optional, comma-separated)</span>
        <input value={tags} placeholder="snowflake, integration" onChange={(e) => setTags(e.target.value)} />
      </label>
      {error && <p className="error">{error}</p>}
      <div className="actions">
        <button type="submit" className="primary" disabled={busy}>
          {busy ? 'Resolving…' : 'Resolve and add to history'}
        </button>
      </div>
    </form>
  )
}
