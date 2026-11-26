import { type FormEvent, useState } from 'react'
import { type Brand, createBrand } from '../api'

type Props = {
  brands: Brand[]
  selectedId: string | null
  disabled: boolean
  onSelect: (id: string) => void
  onCreated: (brand: Brand) => void
}

export function BrandPicker({
  brands,
  selectedId,
  disabled,
  onSelect,
  onCreated,
}: Props) {
  const [name, setName] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [creating, setCreating] = useState(false)

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setCreating(true)
    try {
      onCreated(await createBrand(name))
      setName('')
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setCreating(false)
    }
  }

  return (
    <div className="brand-picker">
      <h2>Brand</h2>
      {brands.length > 0 ? (
        <label className="field">
          <span className="visually-hidden">Brand</span>
          <select
            value={selectedId ?? ''}
            disabled={disabled}
            onChange={(e) => onSelect(e.target.value)}
          >
            {brands.map((b) => (
              <option key={b.id} value={b.id}>
                {b.name}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <form className="inline-form" onSubmit={submit}>
        <label className="field grow">
          <span>New Brand</span>
          <input
            name="brand-name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Liquid Death…"
            autoComplete="off"
            disabled={disabled}
          />
        </label>
        <button type="submit" disabled={disabled || creating || !name.trim()}>
          Create
        </button>
      </form>
      {error ? (
        <p className="error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  )
}
