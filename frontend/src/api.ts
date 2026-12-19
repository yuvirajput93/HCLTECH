// Typed client for the FastAPI backend. Relative URLs: same origin in production,
// proxied by Vite in development.

export type Band = 'strong' | 'possible'
export type Banner = 'strong_match' | 'no_confident_match'
export type Mode = 'hybrid' | 'lexical'

export interface Ticket {
  ticket_id: string
  subject: string
  description: string
  resolution_notes: string | null
  category: string | null
  tags: string[]
  created_at: string
  status: string
  source: 'history' | 'created'
}

export interface RelatedTicket {
  ticket_id: string
  subject: string
  score: number
  created_at: string
}

export interface SimilarResult {
  ticket_id: string
  subject: string
  description: string
  category: string | null
  resolution_notes: string | null
  tags: string[]
  created_at: string
  score: number
  lexical: number
  semantic: number | null
  band: Band
  matched_terms: string[]
  group_size: number
  same_fix_tickets: RelatedTicket[]
}

export interface SimilarResponse {
  banner: Banner
  mode: Mode
  thresholds: { strong: number; possible: number }
  results: SimilarResult[]
  tie_extended: boolean
  more_available: number
}

export interface CreateTicketResponse {
  ticket: Ticket
  similar: SimilarResponse
}

export interface ResolveTicketResponse {
  ticket: Ticket
  index_size: number
}

export interface ExampleTicket {
  ticket_id: string
  subject: string
  description: string
}

export interface Health {
  status: 'ok'
  mode: Mode
  requested_mode: Mode
  index_size: number
  open_tickets: number
  created_tickets: number
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

// FastAPI errors: {detail: "text"} or {detail: [{msg: "Value error, ..."}]}
function errorMessage(body: unknown, fallback: string): string {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail.length > 0) {
    return detail
      .map((d) => {
        const msg = String((d as { msg?: string }).msg ?? '').replace(/^Value error, /, '')
        const field = (d as { loc?: unknown[] }).loc?.slice(1).join('.')
        return field && !msg.includes('subject or a description') ? `${field}: ${msg}` : msg
      })
      .join('; ')
  }
  return fallback
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) {
    throw new ApiError(response.status, errorMessage(body, `Request failed (${response.status})`))
  }
  return body as T
}

const post = <T>(path: string, data: unknown) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(data) })

export const api = {
  health: () => request<Health>('/healthz'),
  examples: () => request<ExampleTicket[]>('/api/examples'),
  createTicket: (subject: string, description: string, top_k = 3) =>
    post<CreateTicketResponse>('/api/tickets', { subject, description, top_k }),
  search: (subject: string, description: string, top_k = 3) =>
    post<SimilarResponse>('/api/similar', { subject, description, top_k }),
  listTickets: (status?: 'open' | 'resolved') =>
    request<Ticket[]>(`/api/tickets${status ? `?status=${status}` : ''}`),
  resolve: (ticketId: string, resolution_notes: string, tags: string[]) =>
    post<ResolveTicketResponse>(`/api/tickets/${encodeURIComponent(ticketId)}/resolve`, {
      resolution_notes,
      tags,
    }),
}
