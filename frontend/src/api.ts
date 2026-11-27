export type SourceTag =
  | 'document'
  | 'website'
  | 'brand_guideline'
  | 'correction'

export type Sourced<T> = { value: T; source: SourceTag; updated_at: string }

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
  url: string
  label: string
  alt_text: string
}

export type BrandSource = {
  kind: 'document' | 'website' | 'brand_guideline'
  ref: string
  learned_at: string
  status: 'learned' | 'failed'
  error: string | null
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
  kind: 'source' | 'turn'
  brand_id: string
  session_id: string | null
  ref: string
  outcome: 'learned' | 'completed' | 'stopped' | 'failed'
  model: string
  cost: Cost
}

export type CostReport = { total: Cost; entries: CostEntry[] }

export type LearningEvent =
  | {
      type: 'source_started'
      ref: string
      kind: BrandSource['kind']
      index: number
      total: number
    }
  | { type: 'step'; ref: string; message: string }
  | {
      type: 'source_learned'
      ref: string
      notes: string
      warnings: string[]
      changed: string[]
      cost: Cost
    }
  | { type: 'source_failed'; ref: string; error: string; cost: Cost }
  | {
      type: 'done'
      brand: Brand
      learned: number
      failed: number
      cost: Cost
    }
  | { type: 'error'; message: string }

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
  return json(await fetch('/api/config'))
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
  return json(await fetch(`/api/costs?${query}`))
}

const brandUrl = (id: string) => `/api/brands/${encodeURIComponent(id)}`

export async function listBrands(): Promise<Brand[]> {
  return json(await fetch('/api/brands'))
}

export async function getBrand(id: string): Promise<Brand> {
  return json(await fetch(brandUrl(id)))
}

export async function createBrand(name: string): Promise<Brand> {
  return json(
    await fetch('/api/brands', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  )
}

export type ProgressEvent = Exclude<LearningEvent, { type: 'error' }>
export type DoneEvent = Extract<LearningEvent, { type: 'done' }>

export type NewSources = { url: string; files: File[]; guidelines: Set<string> }

export async function learn(
  brandId: string,
  sources: NewSources,
  onEvent: (event: ProgressEvent) => void,
): Promise<DoneEvent> {
  let finished: DoneEvent | null = null
  let failure: string | null = null
  const form = new FormData()
  if (sources.url.trim()) form.append('url', sources.url.trim())
  for (const file of sources.files) {
    form.append('files', file)
    if (sources.guidelines.has(file.name)) form.append('guidelines', file.name)
  }
  const response = await fetch(`${brandUrl(brandId)}/learn`, {
    method: 'POST',
    body: form,
  })
  await readEvents<LearningEvent>(response, (event) => {
    if (event.type === 'error') failure = event.message
    else {
      if (event.type === 'done') finished = event
      onEvent(event)
    }
  })
  if (finished) return finished
  throw new Error(
    failure ??
      'Learning stopped before it finished; sources learned so far are saved.',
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

export type Turn = {
  id: string
  started_at: string
  message: string
  comments: SectionComment[]
  reply: string
  status: 'completed' | 'stopped' | 'failed'
  error: string | null
  revision: number | null
  cost: Cost
}

export type SessionSummary = {
  id: string
  brand_id: string
  title: string
  created_at: string
  turns: number
}

export type Session = {
  id: string
  brand_id: string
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
  | { type: 'done'; turn: Turn; revision: number | null; title: string }
  | { type: 'error'; message: string; turn?: Turn }

const sessionUrl = (id: string) => `/api/sessions/${encodeURIComponent(id)}`

export async function listSessions(brandId: string): Promise<SessionSummary[]> {
  return json(await fetch(`${brandUrl(brandId)}/sessions`))
}

export async function createSession(brandId: string): Promise<Session> {
  return json(await fetch(`${brandUrl(brandId)}/sessions`, { method: 'POST' }))
}

export async function getSession(id: string): Promise<Session> {
  return json(await fetch(sessionUrl(id)))
}

export function emailHtmlUrl(sessionId: string): string {
  return `${sessionUrl(sessionId)}/email.html`
}

export async function stopTurn(sessionId: string): Promise<void> {
  await fetch(`${sessionUrl(sessionId)}/stop`, { method: 'POST' })
}

export async function sendTurn(
  sessionId: string,
  body: { message: string; comments: SectionComment[] },
  onEvent: (event: TurnEvent) => void,
): Promise<void> {
  const response = await fetch(`${sessionUrl(sessionId)}/turns`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  await readEvents<TurnEvent>(response, onEvent)
}
