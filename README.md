# FitFindr

A multi-tool AI agent that helps you find secondhand clothing and figure out how
to wear it. Give it a natural-language request; it searches mock listings,
suggests a complete outfit against your wardrobe, and writes a shareable fit
card — handling the cases where a tool returns nothing useful.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate          # Mac/Linux
# .venv\Scripts\activate           # Windows

pip install -r requirements.txt
cp .env.example .env                # then add your Groq key
```

`.env`:

```
GROQ_API_KEY=your_key_here
```

Get a free key at console.groq.com (no card). The LLM tools use Groq's
`llama-3.3-70b-versatile`. If no key/network is present, the LLM tools fall back
to a deterministic local generator so the agent still runs end-to-end.

## Run

```bash
python app.py        # launches the Gradio UI; open the URL it prints
python agent.py      # runs the happy-path + no-results test cases in the terminal
pytest tests/        # runs the tool + agent tests
```

## Tool Inventory

| Tool | Inputs | Output | Purpose |
|------|--------|--------|---------|
| `search_listings` | `description (str)`, `size (str \| None)`, `max_price (float \| None)` | `list[dict]` of listing records, ranked; `[]` if none match | Filter the dataset by relevance, size, and price |
| `suggest_outfit` | `new_item (dict)`, `wardrobe (dict)` | `str` — a 2–3 sentence outfit suggestion | Build a complete outfit around the item using owned pieces |
| `create_fit_card` | `outfit (str)`, `new_item (dict)` | `str` — a short social caption (varies per call) | Write a shareable OOTD-style caption |

Listing records contain: `id, title, description, category, style_tags, size,
condition, price, colors, brand, platform`. The wardrobe is
`{"style_summary": str, "items": [{category, description, colors, style_tags}]}`.

## How the Planning Loop Works

`run_agent(query, wardrobe)` does not run a fixed sequence. It:

1. Parses the query into `(description, size, max_price)` with
   `parse_query` (regex heuristics for size and price; the rest is the
   description, with trailing "I mostly wear…" clauses stripped).
2. Calls `search_listings`. **This is the branch point.** If the result list is
   empty, it sets `session["error"]`, leaves the styling outputs as `None`, and
   returns immediately — the LLM tools are never called. If the list is
   non-empty, it stores `results[0]` as `selected_item` and continues.
3. Calls `suggest_outfit(selected_item, wardrobe)`.
4. Calls `create_fit_card(outfit_suggestion, selected_item)`.

So the agent's behavior changes with what `search_listings` returns: a
successful search runs three tools; a failed search runs one and stops.

## State Management

One `session` dict per interaction (see `new_session`). Each step writes its
result into the dict, and later steps read from it:

- `search_listings`' top result is stored at `session["selected_item"]` and read
  by both `suggest_outfit` and `create_fit_card` — the user never re-enters it.
- `suggest_outfit`'s output is stored at `session["outfit_suggestion"]` and read
  by `create_fit_card`.
- `session["error"]` is set only on the early-return branch; `session["log"]`
  records each step for demo narration.

You can inspect the full object at the end of any run via `python agent.py`,
which prints the session and its log.

## Error Handling (per tool, with examples)

**`search_listings` — no matches.** Returns `[]`, never raises. The loop turns
this into a specific message. Triggered with `designer ballgown / XXS / $5`:

```
No listings matched 'designer ballgown' with size XXS and under $5.
Try broader search terms, a higher budget, or removing the size filter.
```

The agent does not call `suggest_outfit` or `create_fit_card` in this case;
`fit_card` stays `None`.

**`suggest_outfit` — empty wardrobe.** Returns general styling advice for the
item alone instead of crashing or returning "". Triggered with
`get_empty_wardrobe()`:

```
Even without your wardrobe on hand, this Retro Graphic Tee is easy to build
around: pair it with relaxed denim and clean footwear, then add one contrasting
layer ...
```

**`create_fit_card` — empty outfit.** Returns a descriptive error string, not an
exception. Triggered with `create_fit_card("", item)`:

```
[fit card unavailable] No outfit was provided to caption. Generate an outfit
suggestion first, then try again.
```

**LLM unavailable (both LLM tools).** If the Groq call fails or no key is set,
each LLM tool falls back to a local generator so the agent stays useful.

## Spec Reflection

- **One way the spec helped:** designing the tool interfaces and the planning
  loop branch *on paper first* meant the early-return-on-empty-results behavior
  was built in from the start, rather than patched in after noticing the agent
  called the LLM with empty input.
- **One way implementation diverged:** the spec frames the LLM tools as straight
  Groq calls. I added a deterministic fallback path so the tools never crash
  when the key or network is missing. This goes beyond the spec's error-handling
  requirements but keeps the agent runnable and testable offline; the Groq call
  is still the primary path when a key is present.

## Changes made after initial implementation

**Plural stemming in `search_listings`.** After testing I noticed that searching
"tees" returned nothing, because `_tokenize` produced the token `"tees"` which
never intersects with `"tee"` in the listing haystacks. I added a `_stem()`
function that strips a trailing `s` from words longer than 3 characters (and
`ies` → `y` for words like "accessories"). Both query tokens and haystack tokens
are now stemmed before comparison, so `"tees"` → `"tee"`, `"boots"` → `"boot"`,
`"jeans"` → `"jean"` all match correctly. I deliberately avoided an `"es"` rule
because it's lossy for fashion terms — `"shoes"` → `"shoe"` is fine but the same
rule corrupts other words. The plain-s rule covers all the common plural cases
in thrift vocabulary.

## AI Usage

1. **`create_fit_card` implementation.** I gave the AI tool the Tool 3 spec
   block (inputs, return contract, "must vary per call", "empty outfit →
   error string") and asked for a Groq `llama-3.3-70b-versatile` call. I
   **overrode** the first version, which raised on an empty outfit, to return the
   `"[fit card unavailable] ..."` string instead, and added the randomized local
   fallback so output still varies when the LLM is unavailable.
2. **Planning loop in `agent.py`.** I gave the AI tool the Planning Loop section
   and the architecture diagram from `planning.md` and asked it to implement
   `run_agent()`. The first draft called `suggest_outfit` even when results were
   empty; I **revised** it to return early on the empty-results branch and to
   thread every value through the `session` dict rather than passing values as
   function arguments between steps.
3. **Stemming in `_tokenize`.** I identified that plural queries ("tees", "boots",
   "jeans") returned no results because the tokenizer did no normalisation. I
   asked the AI tool to implement a minimal stemmer for fashion vocabulary given
   the constraint that the `"es"` rule is too lossy. I **reviewed** the output,
   confirmed `"dress"` stemming to `"dres"` was acceptable (singular "dress"
   still matches directly), and verified all three plural cases manually before
   merging.
