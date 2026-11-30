import type { Section, SectionKind, Session } from '../api'

/** A Section as the Studio shows it: its id is the key of `Known`. */
export type KnownSection = Omit<Section, 'id'>

export type Known = Record<string, KnownSection>

export function knownOf(session: Session): Known {
  const sections = session.current?.email.sections ?? []
  return Object.fromEntries(
    sections.map((s) => [
      s.id,
      { kind: s.kind, rationale: s.rationale, fields: s.fields },
    ]),
  )
}

export function lineOf(known: Known, kind: 'subject' | 'preheader'): string {
  return String(known[kind]?.fields.text ?? '')
}

export type Streaming = { id: string; kind: SectionKind; rationale: string }
