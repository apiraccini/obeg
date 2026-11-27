import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { type FormEvent, useEffect, useState } from 'react'
import { createUser } from './api'
import { usersQuery } from './queries'
import { DEMO_USER_ID, setUserId, useUserId, useWorking } from './user'

const NEW = '__new__'

type Props = { onSwitch: () => void }

export function UserPicker({ onSwitch }: Props) {
  const userId = useUserId()
  const working = useWorking()
  const users = useQuery(usersQuery)
  const queryClient = useQueryClient()
  const [adding, setAdding] = useState(false)
  const [name, setName] = useState('')

  const known = users.data?.some((u) => u.id === userId)
  useEffect(() => {
    if (known === false) {
      setUserId(DEMO_USER_ID)
      onSwitch()
    }
  }, [known, onSwitch])

  function pick(id: string) {
    setUserId(id)
    onSwitch()
  }

  const create = useMutation({
    mutationFn: createUser,
    onSuccess: (user) => {
      queryClient.setQueryData(usersQuery.queryKey, (list = []) =>
        [...list, user].sort((a, b) => a.name.localeCompare(b.name)),
      )
      setAdding(false)
      setName('')
      pick(user.id)
    },
  })

  function submit(event: FormEvent) {
    event.preventDefault()
    create.mutate(name)
  }

  function cancel() {
    setAdding(false)
    setName('')
    create.reset()
  }

  return (
    <div className="user-picker">
      {adding ? (
        <form className="inline-form" onSubmit={submit}>
          <label className="user-field">
            <span>New user</span>
            <input
              name="user-name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => e.key === 'Escape' && cancel()}
              placeholder="Name…"
              autoComplete="off"
              maxLength={40}
              // biome-ignore lint/a11y/noAutofocus: opened by the user's own choice
              autoFocus
            />
          </label>
          <button type="submit" disabled={create.isPending || !name.trim()}>
            Add
          </button>
          <button type="button" className="link" onClick={cancel}>
            Cancel
          </button>
        </form>
      ) : (
        <label className="user-field">
          <span>Working as</span>
          <select
            value={userId}
            disabled={working}
            title={working ? 'Wait for the agent to finish' : undefined}
            onChange={(e) =>
              e.target.value === NEW ? setAdding(true) : pick(e.target.value)
            }
          >
            {(users.data ?? []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.name}
              </option>
            ))}
            {known === false ? <option value={userId}>{userId}</option> : null}
            <option value={NEW}>New user…</option>
          </select>
        </label>
      )}
      {create.error ? (
        <p className="error" role="alert">
          {create.error.message}
        </p>
      ) : null}
    </div>
  )
}
