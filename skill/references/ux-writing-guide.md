# UX writing guide

Contents: 1 Principles · 2 Voice from personas · 3 Message formulas · 4 Component copy states · 5 Copy table rules · 6 Terminology · 7 Locale and script rules · 8 Channel templates (SMS/email/push/bot) · 9 Review checklist

## 1. Principles (outcome-driven)

Copy exists to move a specific persona to a specific outcome with the least reading. Concretely:

- **Say the outcome, not the mechanism.** "Your order is confirmed and arrives in 20 minutes" beats "Order created successfully". The user wants to know what happens to them next.
- **One idea per line.** Titles ≤ 6 words, body ≤ 2 short sentences, buttons 1–3 words.
- **Verb-first CTAs that name the result**: "Pay 45.00", "Send code", "Save changes" — never "Confirm", "OK", "Continue" alone when a specific verb exists.
- **Errors: what happened + why (if useful) + what to do now.** Never blame; never expose internals; always leave an action. "The code is incorrect. Try again or request a new code." not "Invalid OTP".
- **Confirmations describe the consequence**, not "are you sure?": "This item will also be removed for customers. Delete it?" with buttons "Delete" / "Keep".
- **Empty states orient and offer one action**: what this place is for, what will appear here, one button that creates the first item.
- **Success confirms the outcome and points to the next step**; don't celebrate ("🎉 Awesome!!!") — inform.
- **Loading says what is happening** when it takes > 1 s ("Checking your payment…"); use skeletons for < 1 s.
- **Reversible beats confirm**: prefer "done + Undo" for reversible actions; reserve dialogs for irreversible or costly ones.
- **Consistency over cleverness**: one word per concept across the product (glossary), same sentence shape for the same kind of message.
- **Numbers, dates, money, phone numbers are formatted by rule**, never ad hoc (see §7).
- **No filler**: "Dear user", "Please note that", "Oops!", "Successfully" add reading and no meaning.
- **Write for the stressed reader**: the person seeing an error is already frustrated; the person paying is anxious. Short, calm, concrete.

## 2. Voice from personas

Derive voice per persona from the persona sheet, then write a tone matrix.

| Persona trait (from section 5) | Copy consequence |
|---|---|
| Low tech comfort / reads slowly | Shorter lines, plain words, one action per screen, explicit next steps, no icons without labels |
| Expert / high frequency | Terse labels, keyboard hints, fewer confirmations, dense tables allowed |
| Under time pressure (shop floor, driving) | Front-load the key fact, large targets, minimal choices |
| Anxious about money or data | Show amounts and consequences before the action, explicit "nothing was charged" on failure, receipts |
| Formal expectation (B2B, older, official) | Formal register and forms of address in the product language, no jokes, no emoji |
| Casual expectation (young consumers, community) | Warmer, lighter, still respectful; emoji only if the design direction allows and never in errors |
| Screen-reader user | Every icon has text, every state change is announced, no meaning by color alone |

Tone matrix (write it in the blueprint):

```
| Moment | P1 <name> | P2 <name> | P3 <name> |
| First run | … | … | … |
| Core task success | … | … | … |
| Validation error | … | … | … |
| System failure | … | … | … |
| Money moments | … | … | … |
| Destructive action | … | … | … |
| Notifications | … | … | … |
```

## 3. Message formulas

- **Validation error (inline):** `<what is wrong in the field> + <how to fix>` — "The number must have 11 digits and start with 09."
- **Operation failure:** `<what didn't happen> + <state of their data/money> + <action>` — "Payment did not go through. Nothing was charged. Try again."
- **Empty state:** `<what lives here> + <what to do first>` — "No orders yet. Add the first menu item so customers can order." + button "Add item".
- **Success:** `<outcome> + <next>` — "Menu published. Customers can see it now by scanning the QR code."
- **Destructive confirm:** `<consequence, incl. who else is affected> + <question>` + buttons `<verb>` / `<keep>`.
- **Permission/limit:** `<limit reached> + <how to proceed>` — "You have requested 5 codes today. Try again in 10 minutes."
- **Offline:** `<you're offline> + <what is saved> + <what happens when back>`.
- **Session expired:** `<what happened> + <nothing lost> + <action>`.

## 4. Component copy states

Every component that shows text has these states specified when applicable: label, placeholder (an example, not a repeat of the label), helper text, inline error(s) — one per failure reason, disabled reason (tooltip or helper), loading, success, empty, counter/limit text. A button has: default, loading ("Sending…"), done, disabled-with-reason. A list has: loading, empty (first use), empty (filtered — "no results for …"), error with retry, end-of-list.

## 5. Copy table rules

- One table per screen (`SCR-nn`) and one per channel (SMS, email, push, in-app notifications, bot). Every state in §4 for every component on the screen has a row — "error message" as a single row is not acceptable; enumerate variants.
- Columns: `ID | Element | Copy (product language) | English gloss | Persona intent | State / variant | Max length | Notes`.
- IDs `CP-SCRnn-k` are referenced from acceptance criteria; changing copy later means changing the row, not the ID.
- Max length is a number derived from the layout (button width, SMS segment, push title limit); the AC tests truncation against it.
- Persona intent is a half-line: what the reader is trying to do at that moment.
- Variables in braces `{amount}`, `{minutes}`, with their formatting rule referenced (e.g., "{amount}: 450.00 USD, localized digits, locale thousands separator").
- Pluralisation and gender: specify per language. Some languages have grammatical gender and complex plural rules; English glosses avoid gendered pronouns.
- Never leave copy to the build session; an improvised string in code is a defect (Story DoD).

## 6. Terminology

Build the product's UI glossary in section 21: one term per product language and one English term per concept, with rejected synonyms listed. Use the loanword or native word that users of that language actually use in interfaces when it is dominant in the category (benchmark shows), otherwise the native equivalent; decide once. The same rule applies to every product language.

## 7. Locale and script rules (same treatment for every language)

Direction and layout
- Set the document direction from the product language; mirror layout with logical properties (start/end), never hard-coded left/right.
- Directional icons flip; symmetric and semantic icons do not; media controls follow platform norms.
- Isolate Latin tokens (emails, URLs, codes) inside RTL text so punctuation stays in place; phone numbers and codes render as one unit.
- Test every screen with long strings in the product language and with mixed-direction content.

Characters and typography
- Use the standard letter forms of the language; normalize user input to the same forms for storage and search.
- Handle zero-width joiners and invisible characters explicitly: they are not spaces, and search treats the variants as equivalent.
- Use the language's punctuation and number separators consistently; decide once whether UI digits are localized or Latin, and never mix within one number.
- Choose a well-maintained open font with coverage for every script the product uses, self-hosted with a fallback stack; confirm line-height and any script-specific rendering in the target browsers.

Register and tone
- Follow the persona sheet: formal forms of address for formal B2B or official audiences, casual forms for consumer brands that expect them — and keep the choice consistent.
- Plain, contemporary language; avoid archaic or borrowed formal vocabulary when a common word exists.
- Drop honorific filler unless a formal B2B persona expects it.
- No exclamation stacking, no emoji in errors or money moments.

Formats (one utility, one rule per item)
- Dates: use the calendar required by the locale (Gregorian, Hijri, Jalali, or another), stored as UTC timestamps; month lengths and leap years handled by a verified library and tested for the current and next year. Relative dates follow one rule.
- Times: 24-hour or the locale's convention, in the product's time zone, DST policy verified; show the time zone only for cross-country cases.
- Money: pick the currency unit and its display once, always label it, and use the locale's separators and rounding rules.
- Phone: display per the locale convention, accept spaces, dashes and country-code forms, and store E.164.
- Addresses: field order and labels follow the target market's norm.
- National identifiers: collect only when a business rule requires them, validate them, and explain why they are needed.
- Week: the first weekday and weekend days follow the target market's convention; pickers, "this week" and scheduling copy follow it.

Messaging realities
- Non-Latin SMS is Unicode-encoded: segment length is shorter than Latin SMS (verify the provider's limits); OTP templates fit in one segment and lead with the code; include the app name; avoid links unless required.
- The messaging channels that matter come from research; write copy per channel, and fall back to SMS for critical messages when a channel is unreliable.

## 8. Channel templates

Provide rows for each channel with the same table format:

- **SMS**: OTP (code first, app name, expiry), order/status updates (what changed + next), reminders; max length = one segment.
- **Email** (if used): subject ≤ 50 chars, preheader, body, single CTA, plain-text variant.
- **Push/in-app notification**: title ≤ 40 chars, body ≤ 90 chars, deep link target `SCR-nn`, quiet-hours rule.
- **Bot messages** (any messaging platform): message text, keyboard button labels, fallback for unknown input, /start onboarding sequence.

## 9. Review checklist for every copy table

- Every state of every component on the screen has a row.
- No adjectives about the system's own quality ("easily", "quickly", "seamlessly").
- Every error names an action.
- Every destructive confirm names the consequence and uses verb buttons.
- Digits, dates, money, phone follow the format rules; variables carry a formatting reference.
- Register consistent with the tone matrix for the persona(s) on this screen.
- Max length set and realistic for the layout/channel.
- Terms match the glossary; no synonyms.
- English gloss present so the coding agent understands intent.
