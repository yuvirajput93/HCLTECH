import { useState, type FormEvent, type ReactNode } from 'react'

export interface TicketFormValues {
  subject: string
  description: string
}

interface Props {
  submitLabel: string
  busy: boolean
  onSubmit: (values: TicketFormValues) => void
  values: TicketFormValues
  onChange: (values: TicketFormValues) => void
  extraActions?: ReactNode
}

export function TicketForm({ submitLabel, busy, onSubmit, values, onChange, extraActions }: Props) {
  const [touched, setTouched] = useState(false)
  const empty = !values.subject.trim() && !values.description.trim()

  function submit(e: FormEvent) {
    e.preventDefault()
    setTouched(true)
    if (!empty) onSubmit(values)
  }

  return (
    <form className="ticket-form" onSubmit={submit} noValidate>
      <label>
        Subject
        <input
          value={values.subject}
          maxLength={5000}
          placeholder="e.g. Getting charged twice this month"
          onChange={(e) => onChange({ ...values, subject: e.target.value })}
        />
      </label>
      <label>
        Description
        <textarea
          rows={4}
          value={values.description}
          maxLength={5000}
          placeholder="What the customer reported"
          onChange={(e) => onChange({ ...values, description: e.target.value })}
        />
      </label>
      {touched && empty && <p className="error">Enter a subject or a description.</p>}
      <div className="actions">
        {extraActions}
        <button type="submit" className="primary" disabled={busy}>
          {busy ? 'Working…' : submitLabel}
        </button>
      </div>
    </form>
  )
}
