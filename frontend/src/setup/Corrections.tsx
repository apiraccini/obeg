import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useContext,
  useState,
} from 'react'
import {
  type Brand,
  type ButtonStyle,
  type Colour,
  correctDesignSystem,
  type Font,
  type PunctuationEmoji,
} from '../api'
import { brandsQuery } from '../queries'

type Editor =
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

function editorFor(path: string): Editor {
  return /^(extra_)?colours\./.test(path) ? { kind: 'colour' } : EDITORS[path]
}

type Scope = { brand: Brand; locked: boolean }

/** Pencils show only inside a scope; `locked` while the Brand is learning. */
export const CorrectionScope = createContext<Scope | null>(null)

const BUTTON: Record<keyof ButtonStyle, readonly string[]> = {
  corner: ['square', 'rounded', 'pill'],
  fill: ['solid', 'outline'],
  text_case: ['uppercase', 'as_written'],
}
const EMOJI = ['never', 'sometimes', 'often'] as const

type Props = {
  path: string
  label: string
  value: unknown
  children: ReactNode
}

export function Correctable({ path, label, value, children }: Props) {
  const scope = useContext(CorrectionScope)
  const [editing, setEditing] = useState(false)
  const [warnings, setWarnings] = useState<string[]>([])
  if (!scope) return children
  return (
    <>
      {editing ? (
        <CorrectionForm
          scope={scope}
          path={path}
          label={label}
          editor={editorFor(path)}
          value={value}
          onDone={(saved) => {
            setEditing(false)
            if (saved) setWarnings(saved)
          }}
        />
      ) : (
        <span className="correctable">
          {children}
          <button
            type="button"
            className="pencil"
            aria-label={`Correct ${label}`}
            title={`Correct ${label}`}
            disabled={scope.locked}
            onClick={() => {
              setWarnings([])
              setEditing(true)
            }}
          >
            ✎
          </button>
        </span>
      )}
      {warnings.map((w) => (
        <span key={w} className="warning small correction-warning">
          {w}
        </span>
      ))}
    </>
  )
}

type FormProps = {
  scope: Scope
  path: string
  label: string
  editor: Editor
  value: unknown
  onDone: (warnings: string[] | null) => void
}

function initialDraft(editor: Editor, value: unknown, brand: Brand): unknown {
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

function finalValue(editor: Editor, draft: unknown): unknown {
  if (editor.kind === 'list') {
    return (draft as string)
      .split('\n')
      .map((line) => line.trim())
      .filter(Boolean)
  }
  return typeof draft === 'string' ? draft.trim() : draft
}

function CorrectionForm({
  scope,
  path,
  label,
  editor,
  value,
  onDone,
}: FormProps) {
  const queryClient = useQueryClient()
  const [draft, setDraft] = useState(() =>
    initialDraft(editor, value, scope.brand),
  )
  const save = useMutation({
    mutationFn: () =>
      correctDesignSystem(scope.brand.id, {
        [path]: finalValue(editor, draft),
      }),
    onSuccess: ({ brand, warnings }) => {
      queryClient.setQueryData(brandsQuery.queryKey, (list = []) =>
        list.map((b) => (b.id === brand.id ? brand : b)),
      )
      onDone(warnings)
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    save.mutate()
  }

  return (
    <form
      className="correction-form"
      aria-label={`Correct ${label}`}
      onSubmit={submit}
      onKeyDown={(e) => e.key === 'Escape' && onDone(null)}
    >
      <Fields
        editor={editor}
        label={label}
        draft={draft}
        brand={scope.brand}
        onChange={setDraft}
      />
      <div className="correction-actions">
        <button
          type="submit"
          className="primary"
          disabled={save.isPending || scope.locked}
        >
          Save
        </button>
        <button type="button" className="link" onClick={() => onDone(null)}>
          Cancel
        </button>
      </div>
      {save.error ? (
        <p className="error small" role="alert">
          {save.error.message}
        </p>
      ) : null}
    </form>
  )
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: string
  options: readonly { value: string; label: string }[]
  onChange: (value: string) => void
}) {
  return (
    <label className="correction-field">
      <span>{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  )
}

const asOptions = (values: readonly string[]) =>
  values.map((value) => ({ value, label: value.replace('_', ' ') }))

function Fields({
  editor,
  label,
  draft,
  brand,
  onChange,
}: {
  editor: Editor
  label: string
  draft: unknown
  brand: Brand
  onChange: (draft: unknown) => void
}) {
  switch (editor.kind) {
    case 'text':
      return (
        <label className="correction-field">
          <span className="visually-hidden">{label}</span>
          <input
            className="correction-input"
            name={label}
            autoComplete="off"
            // biome-ignore lint/a11y/noAutofocus: opened by the user's own click
            autoFocus
            value={draft as string}
            onChange={(e) => onChange(e.target.value)}
          />
        </label>
      )
    case 'longtext':
    case 'list':
      return (
        <label className="correction-field">
          <span
            className={
              editor.kind === 'list' ? 'small muted' : 'visually-hidden'
            }
          >
            {editor.kind === 'list' ? 'One per line' : label}
          </span>
          <textarea
            className="correction-input"
            name={label}
            rows={editor.kind === 'list' ? 4 : 3}
            // biome-ignore lint/a11y/noAutofocus: opened by the user's own click
            autoFocus
            value={draft as string}
            onChange={(e) => onChange(e.target.value)}
          />
        </label>
      )
    case 'colour': {
      const colour = draft as Colour
      const set = (change: Partial<Colour>) =>
        onChange({ ...colour, ...change })
      const valid = /^#[0-9a-f]{6}$/i.test(colour.hex)
      return (
        <>
          <div className="correction-row">
            <input
              type="color"
              aria-label={`${label} colour`}
              value={valid ? colour.hex.toLowerCase() : '#000000'}
              onChange={(e) => set({ hex: e.target.value })}
            />
            <label className="correction-field">
              <span>Hex</span>
              <input
                className="correction-input"
                name="hex"
                autoComplete="off"
                spellCheck={false}
                value={colour.hex}
                onChange={(e) => set({ hex: e.target.value.trim() })}
              />
            </label>
          </div>
          <label className="correction-field">
            <span>Where it is used</span>
            <input
              className="correction-input"
              name="usage_note"
              autoComplete="off"
              value={colour.usage_note}
              onChange={(e) => set({ usage_note: e.target.value })}
            />
          </label>
        </>
      )
    }
    case 'font': {
      const font = draft as Font
      return (
        <div className="correction-row">
          <label className="correction-field">
            <span>Family</span>
            <input
              className="correction-input"
              name="family"
              autoComplete="off"
              // biome-ignore lint/a11y/noAutofocus: opened by the user's own click
              autoFocus
              value={font.family}
              onChange={(e) => onChange({ ...font, family: e.target.value })}
            />
          </label>
          <label className="correction-field">
            <span>Fallback</span>
            <input
              className="correction-input"
              name="fallback"
              autoComplete="off"
              value={font.fallback}
              onChange={(e) => onChange({ ...font, fallback: e.target.value })}
            />
          </label>
        </div>
      )
    }
    case 'choice':
      return (
        <Select
          label={label}
          value={draft as string}
          options={asOptions(editor.options)}
          onChange={onChange}
        />
      )
    case 'button': {
      const style = draft as ButtonStyle
      return (
        <div className="correction-row">
          {(Object.keys(BUTTON) as (keyof ButtonStyle)[]).map((key) => (
            <Select
              key={key}
              label={key.replace('_', ' ')}
              value={style[key]}
              options={asOptions(BUTTON[key])}
              onChange={(v) => onChange({ ...style, [key]: v })}
            />
          ))}
        </div>
      )
    }
    case 'punctuation': {
      const habits = draft as PunctuationEmoji
      return (
        <>
          <label className="correction-field">
            <span>Habits</span>
            <input
              className="correction-input"
              name="habits"
              autoComplete="off"
              value={habits.habits}
              onChange={(e) => onChange({ ...habits, habits: e.target.value })}
            />
          </label>
          <Select
            label="Emoji"
            value={habits.emoji}
            options={asOptions(EMOJI)}
            onChange={(v) => onChange({ ...habits, emoji: v })}
          />
        </>
      )
    }
    case 'logo':
      return (
        <Select
          label={label}
          value={draft as string}
          options={brand.images.map((i) => ({ value: i.id, label: i.label }))}
          onChange={onChange}
        />
      )
  }
}
