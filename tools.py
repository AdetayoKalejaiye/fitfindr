"""FitFindr tools.

Four tools with explicit interfaces:

    search_listings(description, size, max_price)       -> list[dict]
    suggest_outfit(new_item, wardrobe)                  -> str
    create_fit_card(outfit, new_item)                   -> str
    get_comparable_prices(target_item, n)               -> list[dict]

Each tool owns its failure mode (documented in planning.md):
    - search_listings returns [] when nothing matches (never raises).
    - suggest_outfit returns general styling advice when the wardrobe is empty.
    - create_fit_card returns an error-message string when given an empty outfit.
    - get_comparable_prices returns [] when nothing comparable exists (never raises).

The two LLM tools call Groq's llama-3.3-70b-versatile. The Groq import and
client construction are lazy and guarded so that (a) the module imports without
the SDK installed and (b) if the API key or network is unavailable, the tools
fall back to a deterministic local generator instead of crashing. The fallback
is part of the error-handling strategy, not a replacement for the LLM path.
"""

import os
import random
import re

from utils.data_loader import load_listings

MODEL = "llama-3.3-70b-versatile"

# ---------------------------------------------------------------------------
# LLM plumbing (lazy + guarded)
# ---------------------------------------------------------------------------

_GROQ_CLIENT = None


def _get_groq_client():
    """Return a cached Groq client, or None if unavailable.

    Never raises on import/auth problems — callers treat None as 'use fallback'.
    """
    global _GROQ_CLIENT
    if _GROQ_CLIENT is not None:
        return _GROQ_CLIENT
    try:
        from dotenv import load_dotenv
        load_dotenv()
    except Exception:
        pass
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        return None
    try:
        from groq import Groq  # imported lazily so the module loads without it
        _GROQ_CLIENT = Groq(api_key=api_key)
        return _GROQ_CLIENT
    except Exception:
        return None


def _call_llm(system, user, temperature):
    """Call the LLM and return its text, or None if the call fails.

    Returning None (rather than raising) lets each tool decide its own fallback.
    """
    client = _get_groq_client()
    if client is None:
        return None
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        )
        text = resp.choices[0].message.content
        return text.strip() if text else None
    except Exception:
        return None


def _stem(word):
    """Minimal suffix-stripping stemmer for fashion vocabulary.

    Rules applied in order (first match wins):
      - "ies" ending on words longer than 4 chars: accessories -> accessory
      - trailing "s" on words longer than 3 chars: tees -> tee, boots -> boot,
        jeans -> jean, jackets -> jacket. Skips short words like "as", "is".

    Deliberately avoids the "es" rule because it is lossy for fashion terms
    (shoes -> shoe is fine, but the same rule turns "goes" -> "go").
    The plain-s rule covers all the common plural cases.
    """
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("s") and len(word) > 3:
        return word[:-1]
    return word


def _tokenize(text):
    """Lowercase, stemmed word tokens used for relevance scoring.

    Both query tokens and haystack tokens are stemmed before comparison so that
    plurals match their singular forms: tees -> tee, boots -> boot, etc.
    """
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower())]


# ---------------------------------------------------------------------------
# Tool 1: search_listings  (pure logic, no LLM)
# ---------------------------------------------------------------------------

def search_listings(description, size=None, max_price=None):
    """Search the mock listings dataset.

    Args:
        description (str): free-text description of the desired item, e.g.
            "vintage graphic tee". Matched against each listing's title,
            description, style_tags, category, and brand.
        size (str | None): exact size filter, e.g. "M". None means any size.
        max_price (float | None): inclusive upper price bound. None means any.

    Returns:
        list[dict]: matching listings sorted by relevance (descending word
        overlap), then by ascending price. Each dict is a full listing record
        (id, title, description, category, style_tags, size, condition, price,
        colors, brand, platform). Returns an empty list [] when nothing matches
        — this is the documented failure mode and never raises.
    """
    try:
        listings = load_listings()
    except Exception:
        # If the dataset can't be read we degrade to "no results" rather than
        # crashing the agent.
        return []

    query_words = set(_tokenize(description))
    norm_size = size.upper().strip() if isinstance(size, str) and size.strip() else None

    scored = []
    for item in listings:
        if norm_size is not None and str(item.get("size", "")).upper() != norm_size:
            continue
        if max_price is not None and float(item.get("price", float("inf"))) > float(max_price):
            continue

        haystack = " ".join([
            str(item.get("title", "")),
            str(item.get("description", "")),
            " ".join(item.get("style_tags", []) or []),
            str(item.get("category", "")),
            str(item.get("brand", "")),
        ])
        overlap = len(query_words & set(_tokenize(haystack)))

        # Keep an item if it overlaps the query, or if no query words were given
        # (in which case the filters alone define the result set).
        if overlap > 0 or not query_words:
            scored.append((overlap, float(item.get("price", 0)), item))

    scored.sort(key=lambda t: (-t[0], t[1]))
    return [item for _, _, item in scored]


# ---------------------------------------------------------------------------
# Tool 2: suggest_outfit  (LLM, with empty-wardrobe handling)
# ---------------------------------------------------------------------------

def _describe_item(item):
    if not isinstance(item, dict):
        return str(item)
    bits = [item.get("title") or item.get("description") or "the item"]
    if item.get("colors"):
        bits.append("(" + ", ".join(item["colors"]) + ")")
    if item.get("style_tags"):
        bits.append("[" + ", ".join(item["style_tags"]) + "]")
    return " ".join(bits)


def _wardrobe_lines(wardrobe):
    items = (wardrobe or {}).get("items", []) if isinstance(wardrobe, dict) else []
    return [f"- {it.get('description', '?')} ({it.get('category', '?')})" for it in items]


def suggest_outfit(new_item, wardrobe):
    """Suggest a complete outfit built around a new item.

    Args:
        new_item (dict): the listing the user is considering (a record returned
            by search_listings).
        wardrobe (dict): {"style_summary": str, "items": list[dict]} describing
            what the user already owns. May be empty.

    Returns:
        str: a short outfit suggestion. If the wardrobe is empty or minimal,
        returns general styling advice based on the item alone (the documented
        failure mode) rather than crashing or returning an empty string.
    """
    item_desc = _describe_item(new_item)
    lines = _wardrobe_lines(wardrobe)
    style_summary = (wardrobe or {}).get("style_summary", "") if isinstance(wardrobe, dict) else ""
    has_wardrobe = len(lines) > 0

    if has_wardrobe:
        system = (
            "You are a sharp, friendly personal stylist. Suggest ONE complete, "
            "wearable outfit built around the new item, using the user's existing "
            "wardrobe pieces by name. Be concrete: mention specific pieces and one "
            "styling tip (how to tuck, cuff, layer). 2-3 sentences, no preamble."
        )
        user = (
            f"New item: {item_desc}\n"
            f"User's style: {style_summary or 'unspecified'}\n"
            f"Their wardrobe:\n" + "\n".join(lines)
        )
    else:
        system = (
            "You are a sharp, friendly personal stylist. The user has not listed "
            "any wardrobe pieces, so give general styling advice for the new item: "
            "what types of pieces pair well with it and one concrete way to wear it. "
            "2-3 sentences, no preamble. Do not invent specific items they own."
        )
        user = f"New item: {item_desc}\nUser's style: {style_summary or 'unspecified'}"

    text = _call_llm(system, user, temperature=0.7)
    if text:
        return text

    # --- Deterministic fallback (no LLM available) ---
    if has_wardrobe:
        pieces = ", ".join(it.get("description", "a piece") for it in wardrobe["items"][:2])
        return (
            f"Style your {item_desc.split('[')[0].strip()} with {pieces} for a look that "
            f"leans into your {style_summary or 'everyday'} vibe. Cuff or tuck the front "
            f"slightly to define the shape, then finish with a simple accessory."
        )
    return (
        f"Even without your wardrobe on hand, this {item_desc.split('[')[0].strip()} is easy "
        f"to build around: pair it with relaxed denim and clean footwear, then add one "
        f"contrasting layer (a jacket or cardigan) so it reads styled rather than basic."
    )


# ---------------------------------------------------------------------------
# Tool 3: create_fit_card  (LLM, varies per call, guards empty outfit)
# ---------------------------------------------------------------------------

_FALLBACK_EMOJI = ["🖤", "✨", "🤎", "🌙", "🔥", "🫶", "👟", "🧥", "💫"]
_FALLBACK_OPENERS = [
    "thrifted this {title} for ${price} off {platform} and i'm obsessed",
    "found this {title} secondhand (${price}!) and it was made for my closet",
    "${price} {platform} win: this {title} is staying forever",
    "couldn't leave this {title} behind — ${price} on {platform}",
]
_FALLBACK_TAILS = [
    "full look in my stories",
    "styling it all week fr",
    "rate the fit /10",
    "ootd loading",
    "no thoughts just this fit",
]


def create_fit_card(outfit, new_item):
    """Generate a short, shareable caption for a complete outfit.

    Args:
        outfit (str): the outfit suggestion text (output of suggest_outfit).
        new_item (dict): the listing the outfit is built around.

    Returns:
        str: a casual, Instagram-caption-style line. Produces different output
        on repeated calls for the same input. If `outfit` is empty/blank,
        returns a descriptive error-message string (the documented failure mode)
        rather than raising.
    """
    if not outfit or not str(outfit).strip():
        return ("[fit card unavailable] No outfit was provided to caption. "
                "Generate an outfit suggestion first, then try again.")

    item = new_item if isinstance(new_item, dict) else {}
    title = (item.get("title") or "thrifted piece").lower()
    price = item.get("price", "?")
    platform = item.get("platform", "depop")

    system = (
        "You write short, casual, first-person social captions for a thrifted "
        "outfit — the kind someone posts with an OOTD photo. One or two lines, "
        "lowercase-friendly, a little playful, can use 1-2 emoji. Reference the "
        "vibe of the outfit and the new item. NOT a product description. Output "
        "only the caption."
    )
    user = f"New item: {title} (${price}, {platform})\nOutfit: {outfit}"

    # High temperature so repeated calls vary.
    text = _call_llm(system, user, temperature=1.0)
    if text:
        return text

    # --- Deterministic-but-varied fallback (no LLM available) ---
    opener = random.choice(_FALLBACK_OPENERS).format(title=title, price=price, platform=platform)
    return f"{opener} {random.choice(_FALLBACK_EMOJI)} {random.choice(_FALLBACK_TAILS)}"


# ---------------------------------------------------------------------------
# Tool 4: get_comparable_prices  (pure logic, no LLM)
# ---------------------------------------------------------------------------

# Style families used to widen the search beyond exact brand match.
# If the target item belongs to any family, ALL brands in that family
# are treated as comparable — so a Gucci item pulls in LV, Prada, etc.
_LUXURY_BRANDS = {"gucci", "louis vuitton", "lv", "prada", "chanel", "dior",
                  "balenciaga", "versace", "burberry", "saint laurent", "ysl",
                  "givenchy", "bottega veneta", "fendi", "celine"}
_STREETWEAR_BRANDS = {"supreme", "palace", "stussy", "bape", "off-white",
                      "fear of god", "essentials", "kith", "noah"}
_HERITAGE_BRANDS = {"levi's", "levis", "carhartt", "wrangler", "dickies",
                    "timberland", "dr. martens", "doc martens", "vans",
                    "converse", "new balance", "nike", "adidas", "reebok"}

_BRAND_FAMILIES = [_LUXURY_BRANDS, _STREETWEAR_BRANDS, _HERITAGE_BRANDS]


def _brand_family(brand):
    """Return the family set that contains the brand, or None."""
    b = (brand or "").lower().strip()
    for family in _BRAND_FAMILIES:
        if b in family:
            return family
    return None


def get_comparable_prices(target_item, n=5):
    """Find secondhand listings with prices closest to the target item's price.

    The search is deliberately wider than search_listings:
      - Same category is preferred but not required when the dataset is small.
      - If the target belongs to a known brand family (e.g. luxury houses,
        streetwear), any brand in that family is treated as comparable, so a
        Gucci item pulls in LV/Prada/etc.
      - Results are ranked by ABS(price - target_price) ascending, then by
        condition quality descending.
      - The target item itself is excluded from results.

    Args:
        target_item (dict): a listing record (must have at least "price").
        n (int): number of comparable listings to return (default 5).

    Returns:
        list[dict]: up to n comparable listings, each the full record plus an
        extra key "price_delta" (float, how far from target_price). Returns []
        if no comparables exist — never raises.
    """
    if not isinstance(target_item, dict):
        return []

    try:
        target_price = float(target_item.get("price", 0))
    except (TypeError, ValueError):
        return []

    target_id = target_item.get("id")
    target_category = (target_item.get("category") or "").lower()
    target_brand = (target_item.get("brand") or "").lower()
    family = _brand_family(target_brand)

    condition_rank = {"like new": 4, "very good": 3, "good": 2, "fair": 1}

    try:
        listings = load_listings()
    except Exception:
        return []

    candidates = []
    for item in listings:
        if item.get("id") == target_id:
            continue  # exclude the item itself

        brand = (item.get("brand") or "").lower()
        category = (item.get("category") or "").lower()

        # Score comparability:  same-family brand > same category > anything.
        # We keep all items but rank the more comparable ones first via the
        # secondary sort key.
        in_family = family is not None and brand in family
        same_cat = category == target_category

        try:
            price = float(item.get("price", 0))
        except (TypeError, ValueError):
            continue

        delta = abs(price - target_price)
        cond_score = condition_rank.get((item.get("condition") or "").lower(), 0)

        # Tier: 0 = same brand family (best), 1 = same category, 2 = anything
        tier = 0 if in_family else (1 if same_cat else 2)

        candidates.append((tier, delta, -cond_score, {**item, "price_delta": round(delta, 2)}))

    candidates.sort(key=lambda t: (t[0], t[1], t[2]))
    return [item for _, _, _, item in candidates[:n]]
