import type { SectionKind } from './api'

export const config = {
  themeStorageKey: 'obeg-theme',
  queryStaleMs: 30_000,
  examplePrompts: [
    'A Black Friday email: 30% off everything for 48 hours.',
    'A welcome email for new subscribers, with 10% off the first order.',
    'Announce our newest product with a short story and one call to action.',
  ],
  copiedNoticeMs: 2000,
  liveSecondsTickMs: 100,
} as const

export const KIND_LABELS: Record<SectionKind, string> = {
  subject: 'Subject',
  preheader: 'Preheader',
  hero: 'Hero',
  text: 'Text',
  button: 'Button',
  offer: 'Offer',
  image: 'Image',
}
