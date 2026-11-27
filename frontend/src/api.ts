import { getUserId } from './user'

export type SourceTag =
  | 'document'
  | 'website'
  | 'brand_guideline'
  | 'correction'

export type Sourced<T> = {
  value: T
  source: SourceTag
  ref?: string | null
  updated_at: string
}

export type Colour = { hex: string; usage_note: string }
export type Font = { family: string; fallback: string }
export type ButtonStyle = {
  corner: 'square' | 'rounded' | 'pill'
  fill: 'solid' | 'outline'
  text_case: 'uppercase' | 'as_written'
}
export type PunctuationEmoji = {
  habits: string
  emoji: 'never' | 'sometimes' | 'often'
}

export type Voice = {
  tone_words: Sourced<string[]> | null
  description: Sourced<string> | null
  dos: Sourced<string[]> | null
  donts: Sourced<string[]> | null
  person: Sourced<string> | null
  formality: Sourced<'formal' | 'neutral' | 'casual'> | null
  sentence_style: Sourced<string> | null
  words_used: Sourced<string[]> | null
  words_avoided: Sourced<string[]> | null
  punctuation_emoji: Sourced<PunctuationEmoji> | null
  example_phrases: Sourced<string[]> | null
  cta_examples: Sourced<string[]> | null
  language: Sourced<string> | null
}

export const COLOUR_ROLES = [
  'background',
  'text',
  'primary',
  'accent',
  'button_background',
  'button_text',
] as const
export type ColourRole = (typeof COLOUR_ROLES)[number]

export type DesignSystem = {
  theme: Sourced<'light' | 'dark'> | null
  colours: Partial<Record<ColourRole, Sourced<Colour>>>
  extra_colours: Record<string, Sourced<Colour>>
  heading_font: Sourced<Font> | null
  body_font: Sourced<Font> | null
  logo: Sourced<string> | null
  button_style: Sourced<ButtonStyle> | null
  imagery_note: Sourced<string> | null
  voice: Voice
}

export type BrandDetails = {
  company_name: Sourced<string> | null
  postal_address: Sourced<string> | null
  website_url: Sourced<string> | null
  social_links: Sourced<string[]> | null
  footer_note: Sourced<string> | null
  unsubscribe_label: Sourced<string> | null
}

export type BrandImage = {
  id: string
  url: string | null
  origin: 'website' | 'crop'
  label: string
  alt_text: string
  ref?: string | null
}

export type BrandSource = {
  kind: 'document' | 'website' | 'brand_guideline'
  ref: string
  learned_at: string
  status: 'learned' | 'failed'
  error: string | null
  pages?: number | null
}

export type Brand = {
  id: string
  name: string
  created_at: string
  details: BrandDetails
  images: BrandImage[]
  sources: BrandSource[]
  design_system: DesignSystem
}

export type Cost = {
  input_tokens: number
  output_tokens: number
  dollars: number
  seconds: number
  seconds_to_first_section: number | null
  lower_bound: boolean
}

export type CostEntry = {
  at: string
  kind: 'source' | 'turn' | 'setup'
  brand_id: string
  session_id: string | null
  ref: string
  outcome: 'learned' | 'completed' | 'stopped' | 'failed'
  model: string
  cost: Cost
}

export type CostReport = { total: Cost; entries: CostEntry[] }

export type SetupTurn = {
  id: string
  started_at: string
  user_id: string | null
  message: string
  sources: string[]
  steps: string[]
  reply: string
  status: 'completed' | 'stopped' | 'failed'
  error: string | null
  changed: string[]
  cost: Cost
}

export type SetupEvent =
  | { type: 'text'; text: string }
  | { type: 'step'; label: string }
  | { type: 'design_system'; brand: Brand }
  | { type: 'done'; turn: SetupTurn; brand: Brand }
  | { type: 'error'; message: string; turn?: SetupTurn; brand?: Brand }

function request(url: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('x-obeg-user', getUserId())
  return fetch(url, { ...init, headers })
}

async function errorMessage(response: Response): Promise<string> {
  const body = await response.json().catch(() => null)
  const detail: unknown = body?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((item: { msg?: string }) => item.msg ?? '').join(' ')
  }
  return `The server answered ${response.status}.`
}

async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(await errorMessage(response))
  return (await response.json()) as T
}

export type PublicConfig = {
  max_files: number
  max_file_bytes: number
  upload_suffixes: string[]
  max_message_chars: number
}

export async function getConfig(): Promise<PublicConfig> {
  return json(await request('/api/config'))
}

export type CostFilter = {
  brand_id?: string
  session_id?: string
  kind?: CostEntry['kind']
}

export async function getCosts(params: CostFilter): Promise<CostReport> {
  const query = new URLSearchParams(
    Object.entries(params).filter((entry): entry is [string, string] =>
      Boolean(entry[1]),
    ),
  )
  return json(await request(`/api/costs?${query}`))
}

export type User = { id: string; name: string; created_at: string }

export async function listUsers(): Promise<User[]> {
  return json(await request('/api/users'))
}

export async function createUser(name: string): Promise<User> {
  return json(
    await request('/api/users', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  )
}

const brandUrl = (id: string) => `/api/brands/${encodeURIComponent(id)}`

export async function listBrands(): Promise<Brand[]> {
  return json(await request('/api/brands'))
}

export async function createBrand(name: string): Promise<Brand> {
  return json(
    await request('/api/brands', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  )
}

export function imageSrc(brandId: string, image: BrandImage): string {
  return image.url ?? `${brandUrl(brandId)}/images/${image.id}.png`
}

export async function getSetupChat(brandId: string): Promise<SetupTurn[]> {
  return json(await request(`${brandUrl(brandId)}/setup`))
}

export async function stopLearning(brandId: string): Promise<void> {
  await request(`${brandUrl(brandId)}/learn/stop`, { method: 'POST' })
}

export type Corrected = { brand: Brand; warnings: string[] }

export async function correctDesignSystem(
  brandId: string,
  changes: Record<string, unknown>,
): Promise<Corrected> {
  return json(
    await request(`${brandUrl(brandId)}/design-system`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ changes }),
    }),
  )
}

export type NewSources = { url: string; files: File[]; guidelines: Set<string> }

/** One Setup Turn: new sources and/or a message; resolves with the last event. */
export async function learn(
  brandId: string,
  turn: { sources?: NewSources; message?: string },
  onEvent: (event: SetupEvent) => void,
): Promise<Extract<SetupEvent, { type: 'done' | 'error' }>> {
  let last: Extract<SetupEvent, { type: 'done' | 'error' }> | null = null
  const form = new FormData()
  const sources = turn.sources
  if (sources?.url.trim()) form.append('url', sources.url.trim())
  for (const file of sources?.files ?? []) {
    form.append('files', file)
    if (sources?.guidelines.has(file.name)) form.append('guidelines', file.name)
  }
  if (turn.message?.trim()) form.append('message', turn.message.trim())
  const response = await request(`${brandUrl(brandId)}/learn`, {
    method: 'POST',
    body: form,
  })
  await readEvents<SetupEvent>(response, (event) => {
    if (event.type === 'done' || event.type === 'error') last = event
    onEvent(event)
  })
  if (last) return last
  throw new Error(
    'Learning stopped before it finished; the Design system was not changed.',
  )
}

/** Reads a Server-Sent Events response to its end, one `{type, ...data}` per event. */
async function readEvents<E extends { type: string }>(
  response: Response,
  onEvent: (event: E) => void,
): Promise<void> {
  if (!response.ok || !response.body)
    throw new Error(await errorMessage(response))
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    buffer = (buffer + (value ?? '')).replaceAll('\r\n', '\n')
    if (done) buffer += '\n\n'
    let end = buffer.indexOf('\n\n')
    while (end !== -1) {
      const event = parseEvent<E>(buffer.slice(0, end))
      if (event) onEvent(event)
      buffer = buffer.slice(end + 2)
      end = buffer.indexOf('\n\n')
    }
    if (done) return
  }
}

function parseEvent<E>(message: string): E | null {
  const data = message
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n')
  const type = message.match(/^event: ?(.*)$/m)?.[1]
  if (!data || !type) return null
  return { type, ...(JSON.parse(data) as object) } as E
}

export type SectionKind =
  | 'subject'
  | 'preheader'
  | 'hero'
  | 'text'
  | 'button'
  | 'offer'
  | 'image'

export type Section = {
  id: string
  kind: SectionKind
  rationale: string
  fields: Record<string, unknown>
}

export type Email = {
  style_rationale: string | null
  sections: Section[]
}

export type SectionComment = { section_id: string; text: string }

export type MemoryEdit = { old: string; new: string }

export type Memory = { text: string; max_chars: number }

export type Turn = {
  id: string
  started_at: string
  message: string
  comments: SectionComment[]
  reply: string
  status: 'completed' | 'stopped' | 'failed'
  error: string | null
  revision: number | null
  memory_edits: MemoryEdit[]
  cost: Cost
}

export type SessionSummary = {
  id: string
  brand_id: string
  user_id: string
  title: string
  created_at: string
  turns: number
}

export type Session = {
  id: string
  brand_id: string
  user_id: string
  title: string
  created_at: string
  turns: Turn[]
  current: { number: number; email: Email } | null
  preview_html: string
}

export type TurnEvent =
  | { type: 'text'; text: string }
  | {
      type: 'section_streaming'
      section_id: string
      kind: SectionKind
      position: number | null
      rationale: string
      fields: Record<string, unknown>
      html: string
    }
  | {
      type: 'section_applied'
      section_id: string
      kind: SectionKind
      rationale: string
      fields: Record<string, unknown>
      html: string
      order: string[]
    }
  | { type: 'section_removed'; section_id: string; order: string[] }
  | { type: 'style'; rationale: string; html: string }
  | { type: 'inspecting' }
  | { type: 'memory_updated'; edit: MemoryEdit; memory: string }
  | { type: 'done'; turn: Turn; revision: number | null; title: string }
  | { type: 'error'; message: string; turn?: Turn }

export async function getMemory(brandId: string): Promise<Memory> {
  return json(await request(`${brandUrl(brandId)}/memory`))
}

export async function putMemory(
  brandId: string,
  text: string,
): Promise<Memory> {
  return json(
    await request(`${brandUrl(brandId)}/memory`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text }),
    }),
  )
}

const sessionUrl = (id: string) => `/api/sessions/${encodeURIComponent(id)}`

export async function listSessions(brandId: string): Promise<SessionSummary[]> {
  return json(await request(`${brandUrl(brandId)}/sessions`))
}

export async function createSession(brandId: string): Promise<Session> {
  return json(
    await request(`${brandUrl(brandId)}/sessions`, { method: 'POST' }),
  )
}

export async function getSession(id: string): Promise<Session> {
  return json(await request(sessionUrl(id)))
}

export function emailHtmlUrl(sessionId: string): string {
  return `${sessionUrl(sessionId)}/email.html`
}

export async function stopTurn(sessionId: string): Promise<void> {
  await request(`${sessionUrl(sessionId)}/stop`, { method: 'POST' })
}

export async function sendTurn(
  sessionId: string,
  body: { message: string; comments: SectionComment[] },
  onEvent: (event: TurnEvent) => void,
): Promise<void> {
  const response = await request(`${sessionUrl(sessionId)}/turns`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  await readEvents<TurnEvent>(response, onEvent)
}
