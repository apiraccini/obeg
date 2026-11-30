import type { Brand } from './api'

export function isLearned(brand: Brand): boolean {
  return brand.sources.some((s) => s.status === 'learned')
}
