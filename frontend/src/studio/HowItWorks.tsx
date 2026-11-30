export function HowItWorks() {
  return (
    <>
      <button
        type="button"
        className="how-it-works"
        popoverTarget="how-it-works"
        aria-label="How it works"
        title="How it works"
      >
        ⓘ
      </button>
      <div id="how-it-works" className="how-popover" popover="auto">
        <h2>How it works</h2>
        <ul>
          <li>
            Setup learned the Brand’s Design system: colours, fonts, logo,
            images and voice.
          </li>
          <li>
            The agent writes the Email as Sections (subject, hero, text, offer,
            button, image) and explains each one: click a Section in the preview
            to read why, or to comment on it. It never writes HTML.
          </li>
          <li>
            Code renders the Sections with the Brand’s look into email-safe
            HTML, so what you see is what gets sent.
          </li>
          <li>
            Follow-ups change only what you ask. Missing facts show as
            placeholders like [CODE]: fill them in, or tell the agent.
          </li>
          <li>
            Stop keeps the chat but drops that Turn’s changes. Download gives
            the HTML with an {'{{unsubscribe_url}}'} merge tag for your email
            tool.
          </li>
        </ul>
      </div>
    </>
  )
}
