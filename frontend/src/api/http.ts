import { getUserId } from '../user'

export function request(
  url: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers)
  headers.set('x-obeg-user', getUserId())
  return fetch(url, { ...init, headers })
}

export async function errorMessage(response: Response): Promise<string> {
  const body = await response.json().catch(() => null)
  const detail: unknown = body?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail.map((item: { msg?: string }) => item.msg ?? '').join(' ')
  }
  return `The server answered ${response.status}.`
}

export async function json<T>(response: Response): Promise<T> {
  if (!response.ok) throw new Error(await errorMessage(response))
  return (await response.json()) as T
}
