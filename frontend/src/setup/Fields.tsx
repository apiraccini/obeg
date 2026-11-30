import type { Brand, ButtonStyle, Colour, Font, PunctuationEmoji } from '../api'
import type { Editor } from './editors'

const BUTTON: Record<keyof ButtonStyle, readonly string[]> = {
  corner: ['square', 'rounded', 'pill'],
  fill: ['solid', 'outline'],
  text_case: ['uppercase', 'as_written'],
}
const EMOJI = ['never', 'sometimes', 'often'] as const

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

export function Fields({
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
