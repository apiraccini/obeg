/** Patches the preview iframe Section by Section (ADR 0007): the server sends each Section's
HTML as a table row marked with `data-section-id`, inside `tbody#obeg-sections`. */

function rows(doc: Document): HTMLElement | null {
  return doc.getElementById('obeg-sections')
}

function row(doc: Document, id: string): HTMLElement | null {
  return (
    rows(doc)?.querySelector<HTMLElement>(
      `[data-section-id="${CSS.escape(id)}"]`,
    ) ?? null
  )
}

function parseRow(doc: Document, html: string): HTMLElement | null {
  const template = doc.createElement('template')
  template.innerHTML = html.trim()
  return template.content.firstElementChild as HTMLElement | null
}

export function showSection(
  doc: Document,
  id: string,
  html: string,
  position: number | null,
  streaming: boolean,
) {
  const body = rows(doc)
  const fresh = parseRow(doc, html)
  if (!body || !fresh) return
  fresh.classList.toggle('obeg-streaming', streaming)
  const existing = row(doc, id)
  if (existing) existing.replaceWith(fresh)
  else
    body.insertBefore(
      fresh,
      body.children[position ?? body.children.length] ?? null,
    )
  if (streaming) {
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches
    fresh.scrollIntoView({
      block: 'nearest',
      behavior: reduce ? 'auto' : 'smooth',
    })
  }
}

/** Puts the rows in `order` and drops any row not in it, such as a refused attempt. */
export function arrange(doc: Document, order: string[]) {
  const body = rows(doc)
  if (!body) return
  for (const element of [...body.children]) {
    const id = (element as HTMLElement).dataset.sectionId
    if (!id || !order.includes(id)) element.remove()
  }
  for (const id of order) {
    const element = row(doc, id)
    if (element) body.appendChild(element)
  }
}

/** Synchronous, unlike a new `srcDoc`: later patches find the new rows, and listeners stay. */
export function replaceDocument(doc: Document, html: string) {
  const parsed = new DOMParser().parseFromString(html, 'text/html')
  doc.replaceChild(
    doc.importNode(parsed.documentElement, true),
    doc.documentElement,
  )
}

export function select(doc: Document, id: string | null) {
  for (const element of doc.querySelectorAll('.obeg-selected')) {
    element.classList.remove('obeg-selected')
  }
  if (id) row(doc, id)?.classList.add('obeg-selected')
}
