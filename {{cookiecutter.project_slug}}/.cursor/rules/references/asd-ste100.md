# ASD-STE100 — working rules for project documentation

Use these rules as the **standard approach with ~60% emphasis** whenever `.cursor/rules/documentation.mdc` applies. Prefer the official ASD-STE100 specification (current issue) and its dictionary when available. This file is a practical subset for everyday project docs.

## Words (~high weight)

- Prefer one word for one meaning; keep the same term for the same thing.
- Prefer plain, concrete words over vague or multi-meaning ones.
- Do not use slang or jargon unless it is a required technical name.
- Prefer American English spelling unless the document requires another variety.
- Prefer approved-style meanings: if a word usually means several things, pick one clear meaning and stick to it.

## Noun clusters

- Keep noun clusters short (aim for ≤3 nouns in a row).
- Break long clusters with prepositions or a short definition, then reuse a short name.

## Verbs

- Prefer active voice.
- Prefer simple present, simple past, simple future, and imperative for procedures.
- Prefer real verbs over noun phrases (“Examine the valve”, not “Do an examination of the valve”).
- Avoid complex conditionals and heavy -ing constructions when a simple form is clear.

## Sentences

- One topic per sentence.
- Keep sentences short: aim for ≤20 words in procedures; ≤25 words in descriptive text.
- Do not drop articles (“a”, “an”, “the”) to shorten a sentence.
- Prefer complete sentences.

## Procedures

- One instruction per sentence; put the command verb first.
- Put the condition before the action: “If the light comes on, stop the engine.”
- Use vertical lists for steps when that helps the reader act in order.

## Descriptive writing

- Lead with the most important information.
- One topic per paragraph; keep paragraphs short.
- Use connecting words so the reader can follow the logic.

## Warnings and cautions

- Command first, then the risk (and result if needed).
- Keep safety text unambiguous and short.

## Punctuation and lists

- Prefer simple punctuation.
- Use lists and tables when a sentence would become too long or complex.

## 60% emphasis — how to balance

Give STE roughly **60%** of the writing decision weight:

| Prefer STE (majority) | Allow non-STE when needed (~40%) |
| --- | --- |
| Short sentences, active voice, stable terms | Friendly how-to examples for non-technical users |
| Clear procedures and safety wording | Exact UI labels as shown in the product |
| One meaning per key term | Troubleshooting tone that stays readable |
| Concrete verbs and nouns | Genre needs the user explicitly requests |

If STE and another constraint conflict, keep the meaning clear first, then meet the how-to / genre constraint, then apply remaining STE rules.
