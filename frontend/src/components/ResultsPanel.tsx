import { useState } from 'react'
import type { SimilarResponse, SimilarResult } from '../api'

const MAX_RESULTS = 10 // the API's top_k limit

function BannerBox({ response }: { response: SimilarResponse }) {
  const strong = response.banner === 'strong_match'
  const count = response.results.length
  let detail: string
  if (strong) {
    detail = 'We have solved this before. Check the resolution below before replying.'
  } else if (count > 0) {
    detail = 'This looks new. The tickets below are only loosely related, so treat them as hints, not answers.'
  } else {
    detail = 'Nothing similar in the resolved history. This looks like a new kind of issue.'
  }
  return (
    <div className={`banner ${strong ? 'banner-strong' : 'banner-none'}`} role="status">
      <strong>{strong ? 'Strong match found' : 'No confident match'}</strong>
      <span>{detail}</span>
    </div>
  )
}

function Notices({ response }: { response: SimilarResponse }) {
  const strongFixes = response.results.filter((r) => r.band === 'strong').length
  return (
    <>
      {strongFixes >= 2 && (
        <div className="notice notice-warn">
          <strong>{strongFixes} different fixes</strong> have been used for this problem. Check which one fits
          before replying, so every customer gets the same answer.
        </div>
      )}
      {response.tie_extended && (
        <div className="notice">
          Showing {response.results.length} fixes because they scored the same. Nothing tied was hidden.
        </div>
      )}
    </>
  )
}

function SameFixList({ result }: { result: SimilarResult }) {
  const [open, setOpen] = useState(false)
  if (result.group_size <= 1) return null
  return (
    <div className="same-fix">
      <button type="button" className="link" onClick={() => setOpen(!open)}>
        Fix used in {result.group_size} tickets {open ? '▴' : '▾'}
      </button>
      {open && (
        <ul>
          {result.same_fix_tickets.map((t) => (
            <li key={t.ticket_id}>
              <span className="ticket-id">{t.ticket_id}</span> {t.subject}{' '}
              <span className="muted">
                · {t.created_at} · score {t.score.toFixed(2)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ResultCard({ result, rank }: { result: SimilarResult; rank: number }) {
  const [open, setOpen] = useState(false)
  const pct = Math.round(result.score * 100)
  return (
    <article className={`card card-${result.band}`}>
      <header className="card-head">
        <span className="rank">#{rank}</span>
        <span className="ticket-id">{result.ticket_id}</span>
        <h3>{result.subject}</h3>
        {result.group_size > 1 && <span className="pill pill-group">×{result.group_size}</span>}
        <span className={`pill pill-${result.band}`}>
          {result.band === 'strong' ? 'Strong' : 'Possible (loosely related)'}
        </span>
      </header>

      <div className="resolution">
        <span className="label">How it was resolved</span>
        <p>{result.resolution_notes ?? 'No resolution notes recorded.'}</p>
      </div>

      <SameFixList result={result} />

      <div className="meta">
        <span
          className="score"
          title={`keywords ${result.lexical}${result.semantic === null ? '' : ` · meaning ${result.semantic}`}`}
        >
          <span className="score-bar">
            <span style={{ width: `${Math.min(pct, 100)}%` }} />
          </span>
          score {result.score.toFixed(2)}
        </span>
        {result.matched_terms.length > 0 && (
          <span className="terms">
            matched on{' '}
            {result.matched_terms.map((t) => (
              <code key={t}>{t}</code>
            ))}
          </span>
        )}
      </div>

      <footer className="card-foot">
        {result.category && <span className="tag tag-cat">{result.category}</span>}
        {result.tags.map((t) => (
          <span className="tag" key={t}>
            {t}
          </span>
        ))}
        <span className="date">{result.created_at}</span>
        <button type="button" className="link" onClick={() => setOpen(!open)}>
          {open ? 'Hide original ticket' : 'Show original ticket'}
        </button>
      </footer>
      {open && <p className="original">{result.description}</p>}
    </article>
  )
}

interface Props {
  response: SimilarResponse
  onShowMore?: () => void
  loadingMore?: boolean
}

export function ResultsPanel({ response, onShowMore, loadingMore }: Props) {
  return (
    <section className="results" aria-live="polite">
      <BannerBox response={response} />
      <Notices response={response} />
      {response.results.map((r, i) => (
        <ResultCard key={r.ticket_id} result={r} rank={i + 1} />
      ))}
      {response.more_available > 0 && onShowMore && response.results.length < MAX_RESULTS && (
        <button type="button" className="show-more" onClick={onShowMore} disabled={loadingMore}>
          {loadingMore
            ? 'Loading…'
            : `Show ${Math.min(response.more_available, MAX_RESULTS - response.results.length)} more`}
        </button>
      )}
      {response.more_available > 0 && response.results.length >= MAX_RESULTS && (
        <p className="hint">
          {response.more_available} more weaker matches not shown. Add detail to the ticket to narrow them down.
        </p>
      )}
      <p className="hint">
        {response.mode === 'hybrid' ? 'Hybrid mode (keywords + meaning)' : 'Keyword mode (no AI model)'} · Strong ≥{' '}
        {response.thresholds.strong} · Possible ≥ {response.thresholds.possible} · one card per distinct fix
      </p>
    </section>
  )
}
