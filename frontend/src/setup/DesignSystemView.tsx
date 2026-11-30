import type { ReactNode } from 'react'
import {
  type Brand,
  COLOUR_ROLES,
  type Colour,
  type ColourRole,
  type Font,
  imageSrc,
  type Sourced,
  type SourceTag,
} from '../api'
import { MemoryView } from '../memory'
import { Correctable, CorrectionScope } from './Corrections'

const SOURCE_LABELS: Record<SourceTag, string> = {
  document: 'Document',
  website: 'Website',
  brand_guideline: 'Guideline',
  correction: 'Correction',
}

const ROLE_LABELS: Record<ColourRole, string> = {
  background: 'Background',
  text: 'Text',
  primary: 'Primary',
  accent: 'Accent',
  button_background: 'Button',
  button_text: 'Button text',
}

/** The page path or document page a value came from; nothing for a Correction. */
function shortRef(ref: string): string {
  const page = ref.match(/ p\.(\d+)$/)
  if (page) return `p.${page[1]}`
  if (!URL.canParse(ref)) return ''
  return new URL(ref).pathname.replace(/\/$/, '') || '/'
}

function Badge({
  source,
  sourceRef,
}: {
  source: SourceTag
  sourceRef?: string | null
}) {
  const where = sourceRef && source !== 'correction' ? shortRef(sourceRef) : ''
  const title =
    source === 'correction'
      ? 'Set by you'
      : `From ${sourceRef ?? `the ${SOURCE_LABELS[source]}`}`
  return (
    <span className={`badge badge-${source}`} title={title}>
      {SOURCE_LABELS[source]}
      {where ? <span className="badge-ref"> · {where}</span> : null}
    </span>
  )
}

function Row<T>({
  label,
  item,
  path,
  render = String,
}: {
  label: string
  item: Sourced<T> | null | undefined
  path: string
  render?: (value: T) => ReactNode
}) {
  return (
    <div className="row">
      <dt>{label}</dt>
      <dd>
        <Correctable path={path} label={label} value={item?.value}>
          {item ? (
            <>
              <span className="value">{render(item.value)}</span>
              <Badge source={item.source} sourceRef={item.ref} />
            </>
          ) : (
            <span className="muted">Not found</span>
          )}
        </Correctable>
      </dd>
    </div>
  )
}

function Swatch({
  name,
  item,
  path,
}: {
  name: string
  item: Sourced<Colour> | undefined
  path: string
}) {
  return (
    <li className="swatch">
      <span
        className={`chip${item ? '' : ' empty'}`}
        style={item ? { background: item.value.hex } : undefined}
      />
      <span className="swatch-name">{name}</span>
      <Correctable path={path} label={name} value={item?.value}>
        {item ? (
          <>
            <code translate="no">{item.value.hex}</code>
            <span className="small muted">{item.value.usage_note}</span>
            <Badge source={item.source} sourceRef={item.ref} />
          </>
        ) : (
          <span className="small muted">Not found</span>
        )}
      </Correctable>
    </li>
  )
}

function FontSample({ font }: { font: Font }) {
  return (
    <span style={{ fontFamily: `"${font.family}", ${font.fallback}` }}>
      {font.family} <span className="muted small">→ {font.fallback}</span>
    </span>
  )
}

const list = (items: string[]) => items.join(' · ')

function webUrl(text: string): URL | null {
  if (!URL.canParse(text)) return null
  const url = new URL(text)
  return url.protocol === 'http:' || url.protocol === 'https:' ? url : null
}

function shortUrl({ hostname, pathname }: URL): string {
  return `${hostname.replace(/^www\./, '')}${pathname.replace(/\/$/, '')}`
}

export function DesignSystemView({
  brand,
  locked = false,
}: {
  brand: Brand
  locked?: boolean
}) {
  const ds = brand.design_system
  const voice = ds.voice
  const logo = brand.images.find((image) => image.id === ds.logo?.value)
  const buttonColour = ds.colours.button_background?.value.hex ?? '#222222'
  const buttonText = ds.colours.button_text?.value.hex ?? '#ffffff'

  return (
    <CorrectionScope value={{ brand, locked }}>
      <div className="design-system">
        <header className="ds-header">
          <h1 translate="no">{brand.name}</h1>
          {brand.sources.length === 0 ? (
            <p className="muted">
              Nothing learned yet: add a website or documents, then Learn.
            </p>
          ) : null}
        </header>

        <h2>Look</h2>
        <ul className="swatches">
          {COLOUR_ROLES.map((role) => (
            <Swatch
              key={role}
              name={ROLE_LABELS[role]}
              item={ds.colours[role]}
              path={`colours.${role}`}
            />
          ))}
          {Object.entries(ds.extra_colours).map(([name, item]) => (
            <Swatch
              key={name}
              name={name}
              item={item}
              path={`extra_colours.${name}`}
            />
          ))}
        </ul>
        <dl className="rows">
          <Row label="Theme" item={ds.theme} path="theme" />
          <Row
            label="Heading font"
            item={ds.heading_font}
            path="heading_font"
            render={(v) => <FontSample font={v} />}
          />
          <Row
            label="Body font"
            item={ds.body_font}
            path="body_font"
            render={(v) => <FontSample font={v} />}
          />
          <Row
            label="Logo"
            item={ds.logo}
            path="logo"
            render={() =>
              logo ? (
                <img
                  className="logo"
                  src={imageSrc(brand.id, logo)}
                  alt={logo.alt_text}
                  width={160}
                  height={40}
                />
              ) : (
                'image missing'
              )
            }
          />
          <Row
            label="Button"
            item={ds.button_style}
            path="button_style"
            render={(v) => (
              <span
                className={`button-sample corner-${v.corner}`}
                style={
                  v.fill === 'solid'
                    ? { background: buttonColour, color: buttonText }
                    : {
                        border: `2px solid ${buttonColour}`,
                        color: buttonColour,
                      }
                }
              >
                {v.text_case === 'uppercase' ? 'SHOP NOW' : 'Shop now'}
              </span>
            )}
          />
          <Row label="Imagery" item={ds.imagery_note} path="imagery_note" />
        </dl>

        <h2>Voice</h2>
        <dl className="rows">
          <Row
            label="Tone"
            item={voice.tone_words}
            path="voice.tone_words"
            render={list}
          />
          <Row
            label="Description"
            item={voice.description}
            path="voice.description"
          />
          <Row label="Do" item={voice.dos} path="voice.dos" render={list} />
          <Row
            label="Don’t"
            item={voice.donts}
            path="voice.donts"
            render={list}
          />
          <Row label="Person" item={voice.person} path="voice.person" />
          <Row
            label="Formality"
            item={voice.formality}
            path="voice.formality"
          />
          <Row
            label="Sentences"
            item={voice.sentence_style}
            path="voice.sentence_style"
          />
          <Row
            label="Words used"
            item={voice.words_used}
            path="voice.words_used"
            render={list}
          />
          <Row
            label="Words avoided"
            item={voice.words_avoided}
            path="voice.words_avoided"
            render={list}
          />
          <Row
            label="Punctuation"
            item={voice.punctuation_emoji}
            path="voice.punctuation_emoji"
            render={(v) => `${v.habits} Emoji: ${v.emoji}.`}
          />
          <Row
            label="Example phrases"
            item={voice.example_phrases}
            path="voice.example_phrases"
            render={(v) => (
              <span className="quotes">
                {v.map((phrase, i) => (
                  // biome-ignore lint/suspicious/noArrayIndexKey: phrases may repeat; the list is fixed
                  <q key={`${i}-${phrase}`}>{phrase}</q>
                ))}
              </span>
            )}
          />
          <Row
            label="Button labels"
            item={voice.cta_examples}
            path="voice.cta_examples"
            render={list}
          />
          <Row label="Language" item={voice.language} path="voice.language" />
        </dl>

        <h2>Brand details</h2>
        <dl className="rows">
          <Row
            label="Company"
            item={brand.details.company_name}
            path="details.company_name"
          />
          <Row
            label="Address"
            item={brand.details.postal_address}
            path="details.postal_address"
          />
          <Row
            label="Website"
            item={brand.details.website_url}
            path="details.website_url"
          />
          <Row
            label="Social"
            item={brand.details.social_links}
            path="details.social_links"
            render={(v) => (
              <span className="links">
                {v.map((text) => {
                  const url = webUrl(text)
                  return url ? (
                    <a
                      key={text}
                      href={url.href}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {shortUrl(url)}
                    </a>
                  ) : (
                    <span key={text}>{text}</span>
                  )
                })}
              </span>
            )}
          />
          {brand.details.footer_note ? (
            <Row
              label="Footer line"
              item={brand.details.footer_note}
              path="details.footer_note"
            />
          ) : null}
          {brand.details.unsubscribe_label ? (
            <Row
              label="Unsubscribe"
              item={brand.details.unsubscribe_label}
              path="details.unsubscribe_label"
            />
          ) : null}
        </dl>

        <MemoryView brandId={brand.id} />

        {brand.images.length > 0 ? (
          <>
            <h2>Brand images</h2>
            <ul className="images">
              {brand.images.map((image) => (
                <li key={image.id}>
                  <img
                    className={
                      image.id === ds.logo?.value ? 'contain' : undefined
                    }
                    src={imageSrc(brand.id, image)}
                    alt={image.alt_text}
                    loading="lazy"
                    width={160}
                    height={120}
                  />
                  <span className="small">{image.label}</span>
                </li>
              ))}
            </ul>
          </>
        ) : null}

        {brand.sources.length > 0 ? (
          <>
            <h2>Sources</h2>
            <ul className="sources-list">
              {brand.sources.map((source) => (
                <li key={`${source.kind}:${source.ref}`}>
                  <Badge source={source.kind} />{' '}
                  <span className="file-name">{source.ref}</span>{' '}
                  {source.status === 'failed' ? (
                    <span className="error small">failed: {source.error}</span>
                  ) : (
                    <span className="muted small">
                      learned {new Date(source.learned_at).toLocaleString()}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </>
        ) : null}
      </div>
    </CorrectionScope>
  )
}
