import { errorMessage } from './http'

type Event = { type: string }
type Final<E extends Event> = Extract<E, { type: 'done' | 'error' }>

/** Reads a Server-Sent Events response to its end, one `{type, ...data}` per event. */
async function readEvents<E extends Event>(
  response: Response,
  onEvent: (event: E) => void,
): Promise<void> {
  if (!response.ok || !response.body)
    throw new Error(await errorMessage(response))
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    buffer = (buffer + (value ?? '')).replaceAll('\r\n', '\n')
    if (done) buffer += '\n\n'
    let end = buffer.indexOf('\n\n')
    while (end !== -1) {
      const event = parseEvent<E>(buffer.slice(0, end))
      if (event) onEvent(event)
      buffer = buffer.slice(end + 2)
      end = buffer.indexOf('\n\n')
    }
    if (done) return
  }
}

function parseEvent<E>(message: string): E | null {
  const data = message
    .split('\n')
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n')
  const type = message.match(/^event: ?(.*)$/m)?.[1]
  if (!data || !type) return null
  try {
    return { type, ...(JSON.parse(data) as object) } as E
  } catch {
    return null
  }
}

/** Streams a Turn: every event goes to `onEvent`; resolves with its final `done` or `error`
 * event, and throws `interrupted` if the stream ended without one. */
export async function readTurn<E extends Event>(
  response: Response,
  onEvent: (event: E) => void,
  interrupted: string,
): Promise<Final<E>> {
  let last: Final<E> | null = null
  await readEvents<E>(response, (event) => {
    if (event.type === 'done' || event.type === 'error')
      last = event as Final<E>
    onEvent(event)
  })
  if (last) return last
  throw new Error(interrupted)
}
