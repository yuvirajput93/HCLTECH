import { useEffect, useState } from 'react'
import { api, type CreateTicketResponse, type ExampleTicket, type Ticket } from '../api'
import { ResolveForm } from './ResolveForm'
import { ResultsPanel } from './ResultsPanel'
import { TicketForm, type TicketFormValues } from './TicketForm'

interface Props {
  onChanged: () => void
}

export function NewTicketTab({ onChanged }: Props) {
  const [values, setValues] = useState<TicketFormValues>({ subject: '', description: '' })
  const [examples, setExamples] = useState<ExampleTicket[]>([])
  const [nextExample, setNextExample] = useState(0)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [created, setCreated] = useState<CreateTicketResponse | null>(null)
  const [resolved, setResolved] = useState<Ticket | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)

  useEffect(() => {
    api.examples().then(setExamples).catch(() => setExamples([]))
  }, [])

  function generateSample() {
    if (examples.length === 0) return
    const ex = examples[nextExample % examples.length]
    setValues({ subject: ex.subject, description: ex.description })
    setNextExample(nextExample + 1)
  }

  async function create(v: TicketFormValues) {
    setBusy(true)
    setError(null)
    setResolved(null)
    try {
      setCreated(await api.createTicket(v.subject, v.description))
      onChanged()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  // "Show more": re-run the search for the saved ticket's text with the maximum top_k.
  async function showMore() {
    if (!created) return
    setLoadingMore(true)
    try {
      const similar = await api.search(created.ticket.subject, created.ticket.description, 10)
      setCreated({ ...created, similar })
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoadingMore(false)
    }
  }

  function startOver() {
    setValues({ subject: '', description: '' })
    setCreated(null)
    setResolved(null)
  }

  return (
    <div className="tab-body">
      <p className="intro">
        Log the ticket the customer sent. We save it as <em>open</em> and show resolved tickets about the same problem.
      </p>
      <TicketForm
        submitLabel="Create ticket & find similar"
        busy={busy}
        values={values}
        onChange={setValues}
        onSubmit={create}
        extraActions={
          <>
            <button type="button" onClick={generateSample} disabled={examples.length === 0}>
              Generate sample
              {examples.length > 0 && <span className="muted"> ({examples[nextExample % examples.length].ticket_id})</span>}
            </button>
            {created && (
              <button type="button" onClick={startOver}>
                New ticket
              </button>
            )}
          </>
        }
      />
      {error && <p className="error">{error}</p>}

      {created && (
        <>
          <div className="created">
            <span>
              Saved as <strong>{created.ticket.ticket_id}</strong>{' '}
              <span className={`status status-${(resolved ?? created.ticket).status}`}>{(resolved ?? created.ticket).status}</span>
            </span>
          </div>
          <ResultsPanel response={created.similar} onShowMore={showMore} loadingMore={loadingMore} />
          {resolved ? (
            <p className="success">
              {resolved.ticket_id} resolved and added to history. The next similar ticket will find it.
            </p>
          ) : (
            <details className="resolve-box">
              <summary>Resolve {created.ticket.ticket_id} once it's fixed</summary>
              <ResolveForm
                ticket={created.ticket}
                onResolved={(t) => {
                  setResolved(t)
                  onChanged()
                }}
              />
            </details>
          )}
        </>
      )}
    </div>
  )
}
