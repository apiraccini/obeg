import type { Cost } from './api'

const DOLLARS = new Intl.NumberFormat('en-US', {
  style: 'currency',
  currency: 'USD',
  maximumFractionDigits: 4,
})
const COUNT = new Intl.NumberFormat()

export function formatCost(cost: Cost): string {
  const tokens = COUNT.format(cost.input_tokens + cost.output_tokens)
  return `${tokens} tokens · ${DOLLARS.format(cost.dollars)} · ${cost.seconds} s`
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? '' : 's'}`
}
