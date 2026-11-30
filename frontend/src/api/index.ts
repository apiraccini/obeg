import { json, request } from './http'
import { readTurn } from './sse'
import type {
  Brand,
  BrandImage,
  Corrected,
  CostFilter,
  CostReport,
  Memory,
  NewSources,
  PublicConfig,
  SectionComment,
  Session,
  SessionSummary,
  SetupEvent,
  SetupTurn,
  TurnEvent,
  User,
} from './types'

export * from './types'

export async function getConfig(): Promise<PublicConfig> {
  return json(await request('/api/config'))
}

export async function getCosts(params: CostFilter): Promise<CostReport> {
  const query = new URLSearchParams(
    Object.entries(params).filter((entry): entry is [string, string] =>
      Boolean(entry[1]),
    ),
  )
  return json(await request(`/api/costs?${query}`))
}

export async function listUsers(): Promise<User[]> {
  return json(await request('/api/users'))
}

export async function createUser(name: string): Promise<User> {
  return json(
    await request('/api/users', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  )
}

const brandUrl = (id: string) => `/api/brands/${encodeURIComponent(id)}`

export async function listBrands(): Promise<Brand[]> {
  return json(await request('/api/brands'))
}

export async function createBrand(name: string): Promise<Brand> {
  return json(
    await request('/api/brands', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  )
}

export function imageSrc(brandId: string, image: BrandImage): string {
  return image.url ?? `${brandUrl(brandId)}/images/${image.id}.png`
}

export async function getSetupChat(brandId: string): Promise<SetupTurn[]> {
  return json(await request(`${brandUrl(brandId)}/setup`))
}

export async function stopLearning(brandId: string): Promise<void> {
  await request(`${brandUrl(brandId)}/learn/stop`, { method: 'POST' })
}

export async function correctDesignSystem(
  brandId: string,
  changes: Record<string, unknown>,
): Promise<Corrected> {
  return json(
    await request(`${brandUrl(brandId)}/design-system`, {
      method: 'PATCH',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ changes }),
    }),
  )
}

/** One Setup Turn: new sources and/or a message; resolves with the last event. */
export async function learn(
  brandId: string,
  turn: { sources?: NewSources; message?: string },
  onEvent: (event: SetupEvent) => void,
): Promise<Extract<SetupEvent, { type: 'done' | 'error' }>> {
  const form = new FormData()
  const sources = turn.sources
  if (sources?.url.trim()) form.append('url', sources.url.trim())
  for (const file of sources?.files ?? []) {
    form.append('files', file)
    if (sources?.guidelines.has(file.name)) form.append('guidelines', file.name)
  }
  if (turn.message?.trim()) form.append('message', turn.message.trim())
  const response = await request(`${brandUrl(brandId)}/learn`, {
    method: 'POST',
    body: form,
  })
  return readTurn<SetupEvent>(
    response,
    onEvent,
    'Learning stopped before it finished; the Design system was not changed.',
  )
}

export async function getMemory(brandId: string): Promise<Memory> {
  return json(await request(`${brandUrl(brandId)}/memory`))
}

export async function putMemory(
  brandId: string,
  text: string,
): Promise<Memory> {
  return json(
    await request(`${brandUrl(brandId)}/memory`, {
      method: 'PUT',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ text }),
    }),
  )
}

const sessionUrl = (id: string) => `/api/sessions/${encodeURIComponent(id)}`

export async function listSessions(brandId: string): Promise<SessionSummary[]> {
  return json(await request(`${brandUrl(brandId)}/sessions`))
}

export async function createSession(brandId: string): Promise<Session> {
  return json(
    await request(`${brandUrl(brandId)}/sessions`, { method: 'POST' }),
  )
}

export async function getSession(id: string): Promise<Session> {
  return json(await request(sessionUrl(id)))
}

export function emailHtmlUrl(sessionId: string): string {
  return `${sessionUrl(sessionId)}/email.html`
}

export async function stopTurn(sessionId: string): Promise<void> {
  await request(`${sessionUrl(sessionId)}/stop`, { method: 'POST' })
}

export async function sendTurn(
  sessionId: string,
  body: { message: string; comments: SectionComment[] },
  onEvent: (event: TurnEvent) => void,
): Promise<void> {
  const response = await request(`${sessionUrl(sessionId)}/turns`, {
    method: 'POST',
    headers: { 'content-type': 'application/json' },
    body: JSON.stringify(body),
  })
  await readTurn<TurnEvent>(
    response,
    onEvent,
    'The Turn stopped before it finished; the Email was not changed.',
  )
}
