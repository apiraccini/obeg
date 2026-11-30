import type { Cost } from './api'

const DOLLARS = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 4,
})
const COUNT = new Intl.NumberFormat()

export function formatCost(cost: Cost): string {
  const tokens = COUNT.format(cost.input_tokens + cost.output_tokens)
  const atLeast = cost.lower_bound ? '≥ ' : ''
  return `${atLeast}${tokens} tokens · ${atLeast}${DOLLARS.format(cost.dollars)} · ${cost.seconds.toFixed(1)} s`
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}

const PLACEHOLDER = /\[[A-Z][A-Z0-9 _/-]*\](?!\()/g

/** Placeholders such as [CODE] left in `texts`, as the renderer marks them. */
export function placeholdersIn(texts: string[]): string[] {
  return [...new Set(texts.flatMap((text) => text.match(PLACEHOLDER) ?? []))]
}

export function withPlaceholders(text: string): (string | { mark: string })[] {
  return text
    .split(new RegExp(`(${PLACEHOLDER.source})`))
    .filter(Boolean)
    .map((part) => (part.match(PLACEHOLDER) ? { mark: part } : part))
}
