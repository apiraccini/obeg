import { type DragEvent, type FormEvent, useId, useState } from 'react'
import type { NewSources, PublicConfig } from '../api'

type Props = {
  limits: PublicConfig
  sources: NewSources
  disabled: boolean
  onChange: (sources: NewSources) => void
  onLearn: () => void
}

export function SourcesForm({
  limits,
  sources,
  disabled,
  onChange,
  onLearn,
}: Props) {
  const [dragging, setDragging] = useState(false)
  const [skipped, setSkipped] = useState<string | null>(null)
  const tipId = useId()
  const canLearn =
    !disabled && (sources.url.trim() !== '' || sources.files.length > 0)

  function addFiles(list: FileList | null) {
    if (!list) return
    const names = new Set(sources.files.map((f) => f.name))
    const added = [...list].filter(
      (f) => !names.has(f.name) && names.add(f.name),
    )
    const files = [...sources.files, ...added].slice(0, limits.max_files)
    const notes = []
    if (added.length < list.length)
      notes.push('a file with the same name is already added')
    if (files.length < sources.files.length + added.length)
      notes.push(`at most ${limits.max_files} files`)
    setSkipped(
      notes.length ? `Some files were skipped: ${notes.join('; ')}.` : null,
    )
    onChange({ ...sources, files })
  }

  function removeFile(name: string) {
    const guidelines = new Set(sources.guidelines)
    guidelines.delete(name)
    onChange({
      ...sources,
      files: sources.files.filter((f) => f.name !== name),
      guidelines,
    })
  }

  function toggleGuideline(name: string, on: boolean) {
    const guidelines = new Set(sources.guidelines)
    if (on) guidelines.add(name)
    else guidelines.delete(name)
    onChange({ ...sources, guidelines })
  }

  function drop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    if (!disabled) addFiles(event.dataTransfer.files)
  }

  function submit(event: FormEvent) {
    event.preventDefault()
    if (canLearn) onLearn()
  }

  return (
    <form className="sources" onSubmit={submit}>
      <h2>Sources</h2>
      <label className="field">
        <span>Website</span>
        <input
          type="text"
          name="website"
          inputMode="url"
          autoComplete="url"
          spellCheck={false}
          placeholder="https://www.example.com…"
          value={sources.url}
          disabled={disabled}
          onChange={(e) => onChange({ ...sources, url: e.target.value })}
        />
      </label>

      <label
        className={`drop-zone${dragging ? ' dragging' : ''}`}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={drop}
      >
        <input
          type="file"
          multiple
          accept={limits.upload_suffixes.join(',')}
          disabled={disabled}
          className="visually-hidden"
          onChange={(e) => {
            addFiles(e.target.files)
            e.target.value = ''
          }}
        />
        <span>
          Drop documents here or <u>choose files</u>
        </span>
        <span className="muted small">
          PDF, image, Word, PowerPoint or a past email as HTML · up to{' '}
          {limits.max_files}
        </span>
      </label>

      {sources.files.length > 0 ? (
        <ul className="file-list">
          {sources.files.map((file) => (
            <li key={file.name}>
              <span className="file-name" title={file.name}>
                {file.name}
              </span>
              <label className="checkbox">
                <input
                  type="checkbox"
                  checked={sources.guidelines.has(file.name)}
                  disabled={disabled}
                  aria-describedby={tipId}
                  onChange={(e) => toggleGuideline(file.name, e.target.checked)}
                />
                Brand guideline
              </label>
              <button
                type="button"
                className="link"
                disabled={disabled}
                aria-label={`Remove ${file.name}`}
                onClick={() => removeFile(file.name)}
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      ) : null}

      {skipped ? (
        <p className="warning small" role="status">
          {skipped}
        </p>
      ) : null}

      <p className="tip">
        <span className="info" aria-hidden="true">
          i
        </span>
        <span id={tipId}>
          Tick “Brand guideline” for the Brand’s own rules (a brand book). Where
          sources disagree, a guideline wins over the website, and the website
          wins over other documents such as past emails.
        </span>
      </p>

      <button type="submit" className="primary" disabled={!canLearn}>
        {disabled ? 'Learning…' : 'Learn'}
      </button>
    </form>
  )
}
