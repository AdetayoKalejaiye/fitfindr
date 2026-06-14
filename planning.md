# FitFindr — planning.md

## Overview / A Complete Interaction

FitFindr is a multi-tool agent that takes a natural-language thrifting request,
finds a matching secondhand listing, suggests how to wear it against the user's
wardrobe, and writes a shareable caption for the outfit. `search_listings` is
triggered first by the parsed query; if it finds at least one item, that item
flows into `suggest_outfit`, whose result flows into `create_fit_card`. If
`search_listings` returns nothing, the agent reports what failed and stops —
it never calls the styling tools with empty input.

---

## Tools

### Tool 1 — `search_listings(description, size, max_price)`
- **What it does:** Filters the mock listings dataset and ranks matches by
  relevance to the description.
- **Inputs:**
  - `description` (str): free text, e.g. `"vintage graphic tee"`. Matched
    (word overlap) against each listing's title, description, style_tags,
    category, and brand.
  - `size` (str | None): exact size filter, e.g. `"M"`. `None` = any size.
  - `max_price` (float | None): inclusive upper bound. `None` = any price.
- **Returns:** `list[dict]` of full listing records, sorted by descending word
  overlap then ascending price. Each dict has: `id, title, description,
  category, style_tags, size, condition, price, colors, brand, platform`.
- **Failure mode:** returns `[]` (never raises) when nothing matches. The
  planning loop branches on this.

### Tool 2 — `suggest_outfit(new_item, wardrobe)`
- **What it does:** Asks the LLM to build one complete, wearable outfit around
  `new_item`, naming the user's existing pieces.
- **Inputs:**
  - `new_item` (dict): a listing record (the item chosen by the agent).
  - `wardrobe` (dict): `{"style_summary": str, "items": list[dict]}`.
- **Returns:** `str` — a 2–3 sentence outfit suggestion.
- **Failure mode:** if the wardrobe is empty/minimal, returns general styling
  advice for the item alone (does not invent owned pieces, does not crash). If
  the LLM call fails, a deterministic local generator produces a usable string.

### Tool 3 — `create_fit_card(outfit, new_item)`
- **What it does:** Writes a casual, first-person social caption for the outfit.
- **Inputs:**
  - `outfit` (str): the suggestion text from `suggest_outfit`.
  - `new_item` (dict): the listing record, for price/platform/title.
- **Returns:** `str` — a short caption. Varies on repeated calls (high LLM
  temperature; the fallback randomizes opener/emoji/tail).
- **Failure mode:** if `outfit` is empty/blank, returns an error-message string
  (`"[fit card unavailable] ..."`) rather than raising.

---

## Planning Loop (conditional logic)

1. **Parse** the query into `(description, size, max_price)` and store in
   `session["search_params"]`.
2. `results = search_listings(description, size, max_price)`.
   - **If `results` is empty:** set `session["error"]` to a message naming the
     failed query and the constraints tried, leave `selected_item`,
     `outfit_suggestion`, and `fit_card` as `None`, and **return early**.
   - **Else:** set `session["selected_item"] = results[0]` and continue.
3. `session["outfit_suggestion"] = suggest_outfit(selected_item, wardrobe)`.
4. `session["fit_card"] = create_fit_card(outfit_suggestion, selected_item)`.
5. Return `session`.

The branch in step 2 is what makes the agent context-driven rather than a fixed
three-call pipeline: the LLM tools only run on the success path.

---

## Architecture

```
User query + wardrobe
    │
    ▼
parse_query ──► (description, size, max_price)  ──► session["search_params"]
    │
    ▼
Planning Loop ───────────────────────────────────────────────┐
    │                                                         │
    ├─► search_listings(description, size, max_price)         │
    │       │ results == []                                   │
    │       ├──► session["error"] = "No listings..." ─► return┤ (error path
    │       │                                                 │  ends here)
    │       │ results == [item, ...]                          │
    │       ▼                                                 │
    │   session["selected_item"] = results[0]                 │
    │       │                                                 │
    ├─► suggest_outfit(selected_item, wardrobe)               │
    │       │  (empty wardrobe → general advice, still a str) │
    │   session["outfit_suggestion"] = "..."                  │
    │       │                                                 │
    └─► create_fit_card(outfit_suggestion, selected_item)     │
            │  (empty outfit → error string, never raises)    │
        session["fit_card"] = "..."                           │
            │                                                 │
            ▼                                                 │
        Return session  ◄─────────────────────────────────────┘
```

---

## State Management

A single `session` dict is created per query by `new_session()` and threaded
through the loop:

| key                 | set by            | used by                       |
|---------------------|-------------------|-------------------------------|
| `query`             | entry             | logging / display             |
| `search_params`     | step 1            | step 2, display               |
| `selected_item`     | step 2 (success)  | `suggest_outfit`, `create_fit_card` |
| `outfit_suggestion` | step 3            | `create_fit_card`, display    |
| `fit_card`          | step 4            | display                       |
| `error`             | step 2 (failure)  | display, early return         |
| `log`               | every step        | demo narration / debugging    |

The found item flows from `search_listings` into `suggest_outfit` via
`session["selected_item"]`, and the suggestion flows into `create_fit_card` via
`session["outfit_suggestion"]` — the user never re-enters anything.

---

## AI Tool Plan

- **Milestone 3 — `search_listings`:** Give Claude the Tool 1 block above
  (inputs, return value, failure mode) and ask it to implement the function
  using `load_listings()` from the data loader. Verify before running: it
  filters by all three parameters and returns `[]` (not an exception) on no
  match. Test with 3 queries including the impossible `designer ballgown / XXS /
  $5`.
- **Milestone 3 — `create_fit_card`:** Give Claude the Tool 3 block and ask for
  a Groq `llama-3.3-70b-versatile` call at high temperature. Verify: empty
  `outfit` returns an error string, and three calls on the same input differ.
- **Milestone 4 — planning loop:** Give Claude this whole Planning Loop section
  plus the Architecture diagram and ask it to implement `run_agent()`. Verify:
  it branches on empty `results`, stores values in `session`, and does **not**
  call all three tools unconditionally. Override anything that calls the LLM
  tools on the error path.

---

## Complete Interaction Walkthrough

Query: `"I'm looking for a vintage graphic tee under $30, size M. I mostly wear
baggy jeans and chunky sneakers."`

1. `parse_query` → `description="vintage graphic tee"`, `size="M"`,
   `max_price=30.0` (the "I mostly wear…" clause is stripped as wardrobe
   context, not search terms).
2. `search_listings("vintage graphic tee", "M", 30.0)` → graphic-tee listings in
   size M under $30, ranked. `selected_item` = the top match.
3. `suggest_outfit(selected_item, wardrobe)` → e.g. pair it with the user's
   wide-leg jeans and platform Docs, with a tuck/cuff tip.
4. `create_fit_card(outfit, selected_item)` → a caption like
   `"thrifted this graphic tee off depop and it was made for my wide-legs 🖤"`.
5. The UI shows the three panels: top match, outfit, fit card.

---

## Error Handling Table

| Tool / step        | Failure                         | What the agent does |
|--------------------|---------------------------------|---------------------|
| `search_listings`  | no listings match               | Returns `[]`; loop sets `session["error"]` naming the query + the size/price constraints tried and suggesting broader terms / higher budget / removing size, then returns early. |
| `suggest_outfit`   | empty/minimal wardrobe          | Returns general styling advice for the item alone; does not invent owned pieces. |
| `suggest_outfit`   | LLM call fails (key/network)    | Deterministic local generator returns a usable suggestion string. |
| `create_fit_card`  | empty `outfit` string           | Returns `"[fit card unavailable] ..."` explaining to generate an outfit first. |
| `create_fit_card`  | LLM call fails (key/network)    | Randomized local template returns a varied caption string. |
| dataset            | listings file unreadable        | `search_listings` returns `[]` → handled as the no-results branch. |
