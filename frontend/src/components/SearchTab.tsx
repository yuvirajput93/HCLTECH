import { useState } from 'react'
import { api, type SimilarResponse } from '../api'
import { ResultsPanel } from './ResultsPanel'
import { TicketForm, type TicketFormValues } from './TicketForm'

export function SearchTab() {
  const [values, setValues] = useState<TicketFormValues>({ subject: '', description: '' })
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [response, setResponse] = useState<SimilarResponse | null>(null)
  const [query, setQuery] = useState<TicketFormValues | null>(null)
  const [loadingMore, setLoadingMore] = useState(false)

  async function search(v: TicketFormValues) {
    setBusy(true)
    setError(null)
    try {
      setResponse(await api.search(v.subject, v.description))
      setQuery(v)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function showMore() {
    if (!query) return
    setLoadingMore(true)
    try {
      setResponse(await api.search(query.subject, query.description, 10))
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoadingMore(false)
    }
  }

  return (
    <div className="tab-body">
      <p className="intro">Search the resolved history without creating a ticket. Nothing is saved.</p>
      <TicketForm submitLabel="Search history" busy={busy} values={values} onChange={setValues} onSubmit={search} />
      {error && <p className="error">{error}</p>}
      {response && <ResultsPanel response={response} onShowMore={showMore} loadingMore={loadingMore} />}
    </div>
  )
}
