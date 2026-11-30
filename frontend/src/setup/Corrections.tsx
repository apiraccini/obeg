import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useContext,
  useState,
} from 'react'
import { type Brand, correctDesignSystem } from '../api'
import { brandsQuery } from '../queries'
import { type Editor, editorFor, finalValue, initialDraft } from './editors'
import { Fields } from './Fields'

type Scope = { brand: Brand; locked: boolean }

/** Pencils show only inside a scope; `locked` while the Brand is learning. */
export const CorrectionScope = createContext<Scope | null>(null)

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
