# obeg

obeg learns a brand once, then writes on-brand marketing emails from a chat prompt.

## Brand

**Brand**:
An e-commerce company whose look and voice obeg learns.
_Avoid_: client, customer, store

**Brand source**:
A website URL or uploaded document that obeg reads to learn a Brand. An uploaded document that is not a Brand guideline, such as a past email, ranks below the website.
_Avoid_: input, asset, upload

**Brand guideline**:
A Brand source in which the Brand states its own rules (colours, fonts, voice); it outranks the website.
_Avoid_: brand book, style guide

**Design system**:
The structured description of how a Brand looks and sounds; the only thing email writing reads about the Brand. A Brand has exactly one.
_Avoid_: brand kit, brand profile, style guide

**Colour role**:
The job a colour does in an Email: background, text, primary, accent, button background or button text. A Design system holds at most one colour per Colour role, plus any extra named colours.
_Avoid_: colour slot, palette entry

**Brand details**:
Facts about the Brand that an Email's footer needs, such as company name, postal address and social links; not part of the Design system.
_Avoid_: brand info, company profile

**Brand image**:
An image found on the Brand's website, such as the logo or a lifestyle photo, that an Email may show.
_Avoid_: asset, media, picture

**Learning**:
Turning Brand sources into a Design system, done by the Learning agent, which explores the sources and decides what to read; each new source updates the existing Design system instead of rebuilding it.
_Avoid_: extraction, ingestion, onboarding, re-learn

**Correction**:
A change the user makes to the Design system, by editing a field or by asking in the Setup chat; it outranks every Brand source and is never overwritten by one.
_Avoid_: override, manual edit

## Email

**User**:
A person using obeg, picked by name in the header; a User owns Sessions. Users share Brands.
_Avoid_: account, login, profile

**Session**:
One Studio chat about one Email for one Brand, owned by one User.
_Avoid_: conversation, thread, chat

**Email**:
The marketing email built during a Session, ready to send as HTML.
_Avoid_: template, newsletter, campaign

**Memory**:
A Brand's lasting email preferences (rules such as "no emojis" or "always mention free shipping"), learned in Studio and shared by all Users; it refines the Design system for Emails without changing it.
_Avoid_: preferences, notes, history

**Turn**:
One user message in a Session or the Setup chat, and the agent's answer to it.
_Avoid_: exchange, round

**Revision**:
One state of the Email, produced by a Turn that changed it; each follow-up builds on the previous Revision.
_Avoid_: version, draft, edit

**Email style**:
How one Email departs from its Brand's Design system, on the user's request: theme, fonts, button style, logo and footer wording.
_Avoid_: overrides, theme, settings

**Section**:
One part of an Email, such as the subject line, hero or call to action.
_Avoid_: block, component, part

**Rationale**:
The short, user-facing explanation of why a Section looks or reads the way it does.
_Avoid_: reasoning, explanation, thoughts

**Cost**:
The tokens, dollars and seconds one model-backed step took: one Turn (Learn, Setup chat or Studio).
_Avoid_: usage, spend, price

## Screens

**Setup**:
The screen where the user gives Brand sources and reviews the learned Design system.
_Avoid_: onboarding, brand page

**Setup chat**:
The single chat per Brand between the users and the Learning agent; each Learn run and each message is a Turn in it, and a message is a Correction.
_Avoid_: learning chat, brand chat

**Studio**:
The screen with the Session chat on the left and the live Email preview on the right.
_Avoid_: editor, composer
