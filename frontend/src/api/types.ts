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

export type TurnStatus = 'completed' | 'stopped' | 'failed'

export type CostEntry = {
  at: string
  kind: 'turn' | 'setup'
  brand_id: string
  session_id: string | null
  ref: string
  outcome: TurnStatus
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
  status: TurnStatus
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

export type PublicConfig = {
  max_files: number
  max_file_bytes: number
  upload_suffixes: string[]
  max_message_chars: number
}

export type CostFilter = {
  brand_id?: string
  session_id?: string
  kind?: CostEntry['kind']
}

export type User = { id: string; name: string; created_at: string }

export type Corrected = { brand: Brand; warnings: string[] }

export type NewSources = { url: string; files: File[]; guidelines: Set<string> }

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
  status: TurnStatus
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
