import type { Brand } from '../api'

export type Editor =
  | { kind: 'text' }
  | { kind: 'longtext' }
  | { kind: 'list' }
  | { kind: 'colour' }
  | { kind: 'font' }
  | { kind: 'choice'; options: readonly string[] }
  | { kind: 'button' }
  | { kind: 'punctuation' }
  | { kind: 'logo' }

const TEXT: Editor = { kind: 'text' }
const LONG: Editor = { kind: 'longtext' }
const LIST: Editor = { kind: 'list' }
const FONT: Editor = { kind: 'font' }

const EDITORS: Record<string, Editor> = {
  theme: { kind: 'choice', options: ['light', 'dark'] },
  heading_font: FONT,
  body_font: FONT,
  logo: { kind: 'logo' },
  button_style: { kind: 'button' },
  imagery_note: LONG,
  'voice.tone_words': LIST,
  'voice.description': LONG,
  'voice.dos': LIST,
  'voice.donts': LIST,
  'voice.person': TEXT,
  'voice.formality': {
    kind: 'choice',
    options: ['formal', 'neutral', 'casual'],
  },
  'voice.sentence_style': LONG,
  'voice.words_used': LIST,
  'voice.words_avoided': LIST,
  'voice.punctuation_emoji': { kind: 'punctuation' },
  'voice.example_phrases': LIST,
  'voice.cta_examples': LIST,
  'voice.language': TEXT,
  'details.company_name': TEXT,
  'details.postal_address': LONG,
  'details.website_url': TEXT,
  'details.social_links': LIST,
  'details.footer_note': TEXT,
  'details.unsubscribe_label': TEXT,
}

export function editorFor(path: string): Editor {
  return /^(extra_)?colours\./.test(path) ? { kind: 'colour' } : EDITORS[path]
}

export function initialDraft(
  editor: Editor,
  value: unknown,
  brand: Brand,
): unknown {
  switch (editor.kind) {
    case 'text':
    case 'longtext':
      return value ?? ''
    case 'list':
      return ((value as string[] | null) ?? []).join('\n')
    case 'colour':
      return value ?? { hex: '#000000', usage_note: '' }
    case 'font':
      return value ?? { family: '', fallback: 'Arial, sans-serif' }
    case 'choice':
      return value ?? editor.options[0]
    case 'button':
      return (
        value ?? { corner: 'rounded', fill: 'solid', text_case: 'as_written' }
      )
    case 'punctuation':
      return value ?? { habits: '', emoji: 'never' }
    case 'logo':
      return value ?? brand.images[0]?.id ?? ''
  }
}

export function finalValue(editor: Editor, draft: unknown): unknown {
  if (editor.kind === 'list') {
    return (draft as string)
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
  }
  return typeof draft === 'string' ? draft.trim() : draft
}
