import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router'
import { type Brand, createSession, type Session } from '../api'
import { sessionsQuery } from '../queries'
import { MemoryPopover } from './MemoryPopover'

const DATE = new Intl.DateTimeFormat(undefined, {
  month: 'short',
  day: 'numeric',
  hour: '2-digit',
  minute: '2-digit',
})

type Props = { brands: Brand[]; brand: Brand; session: Session; busy: boolean }

export function StudioHeader({ brands, brand, session, busy }: Props) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const sessions = useQuery(sessionsQuery(brand.id))
  const create = useMutation({
    mutationFn: () => createSession(brand.id),
    onSuccess: async (created) => {
      await queryClient.invalidateQueries(sessionsQuery(brand.id))
      navigate(`/studio/${brand.id}/${created.id}`)
    },
  })
  const listed = sessions.data ?? []
  const options = listed.some((s) => s.id === session.id)
    ? listed
    : [
        {
          id: session.id,
          title: session.title,
          created_at: session.created_at,
        },
        ...listed,
      ]

  return (
    <div className="studio-header">
      <label className="field brand-field">
        <span>Brand</span>
        <select
          value={brand.id}
          disabled={busy}
          onChange={(e) => navigate(`/studio/${e.target.value}`)}
        >
          {brands.map((b) => (
            <option key={b.id} value={b.id}>
              {b.name}
            </option>
          ))}
        </select>
      </label>
      <label className="field email-field">
        <span>Email</span>
        <select
          value={session.id}
          disabled={busy}
          onChange={(e) => navigate(`/studio/${brand.id}/${e.target.value}`)}
        >
          {options.map((s) => (
            <option key={s.id} value={s.id}>
              {s.title} · {DATE.format(new Date(s.created_at))}
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="new-email"
        disabled={busy || create.isPending}
        onClick={() => create.mutate()}
      >
        New email
      </button>
      <MemoryPopover brandId={brand.id} busy={busy} />
      {create.error ? (
        <p className="error" role="alert">
          {create.error.message}
        </p>
      ) : null}
    </div>
  )
}
