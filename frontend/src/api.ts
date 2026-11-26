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

export type Usage = {
  input_tokens: number
  output_tokens: number
  cost_usd: number
}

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
      usage: Usage
      seconds: number
    }
  | { type: 'source_failed'; ref: string; error: string; usage: Usage }
  | {
      type: 'done'
      brand: Brand
      learned: number
      failed: number
      usage: Usage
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

export async function listBrands(): Promise<Brand[]> {
  return json(await fetch('/api/brands'))
}

export async function getBrand(id: string): Promise<Brand> {
  return json(await fetch(`/api/brands/${encodeURIComponent(id)}`))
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
  const handle = (event: LearningEvent) => {
    if (event.type === 'error') failure = event.message
    else {
      if (event.type === 'done') finished = event
      onEvent(event)
    }
  }
  const form = new FormData()
  if (sources.url.trim()) form.append('url', sources.url.trim())
  for (const file of sources.files) {
    form.append('files', file)
    if (sources.guidelines.has(file.name)) form.append('guidelines', file.name)
  }
  const response = await fetch(
    `/api/brands/${encodeURIComponent(brandId)}/learn`,
    {
      method: 'POST',
      body: form,
    },
  )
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
      dispatch(buffer.slice(0, end), handle)
      buffer = buffer.slice(end + 2)
      end = buffer.indexOf('\n\n')
    }
    if (!done) continue
    if (finished) return finished
    throw new Error(
      failure ??
        'Learning stopped before it finished; sources learned so far are saved.',
    )
  }
}

function dispatch(message: string, onEvent: (event: LearningEvent) => void) {
  const data = message
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n')
  const event = message.match(/^event: ?(.*)$/m)?.[1]
  if (data && event) {
    const payload = JSON.parse(data) as Record<string, unknown>
    onEvent({ type: event, ...payload } as LearningEvent)
  }
}
