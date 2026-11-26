import { useMutation, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useState } from 'react'
import { type Brand, createBrand } from '../api'
import { brandsQuery } from '../queries'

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
  const queryClient = useQueryClient()
  const create = useMutation({
    mutationFn: createBrand,
    onSuccess: (brand) => {
      queryClient.setQueryData(brandsQuery.queryKey, (list = []) => [
        ...list,
        brand,
      ])
      setName('')
      onCreated(brand)
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    create.mutate(name)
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
            {selectedId ? null : (
              <option value="" disabled>
                Pick a Brand…
              </option>
            )}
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
        <button
          type="submit"
          disabled={disabled || create.isPending || !name.trim()}
        >
          Create
        </button>
      </form>
      {create.error ? (
        <p className="error" role="alert">
          {create.error.message}
        </p>
      ) : null}
    </div>
  )
}
