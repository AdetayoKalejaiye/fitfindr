"""FitFindr Gradio interface.

Run with:  python app.py
Then open the URL printed in the terminal (it may not be localhost:7860).

handle_query() calls run_agent() and maps the session dict to four output
panels: the selected listing, outfit suggestion, fit card, and comparable
prices deck (rendered as HTML).
"""

import json
import gradio as gr

from agent import run_agent
from utils.data_loader import get_example_wardrobe, get_empty_wardrobe


def _format_item(item):
    if not item:
        return ""
    return (
        f"**{item['title']}** — ${item['price']} · {item['platform']} · {item['condition']}\n\n"
        f"{item['description']}\n\n"
        f"_size {item['size']} · {', '.join(item.get('colors', []))} · "
        f"{', '.join(item.get('style_tags', []))}_"
    )


def _delta_class(delta):
    if delta <= 3:  return "ff-pill-delta-good"
    if delta <= 6:  return "ff-pill-delta-mid"
    return "ff-pill-delta-far"


def _build_comps_html(target, comps):
    """Render the comparable-prices card deck as self-contained HTML."""
    if not comps:
        return "<p style='color:var(--color-text-secondary);font-size:13px;'>No comparable listings found.</p>"

    target_price = float(target.get("price", 0))
    prices = [float(c["price"]) for c in comps]
    avg = sum(prices) / len(prices)
    mn, mx = min(prices), max(prices)
    cheaper = sum(1 for p in prices if p < target_price)
    pricier = sum(1 for p in prices if p > target_price)

    if target_price <= avg - 2:
        verdict = f"<strong>Good value.</strong> Priced below the comparable average of <strong>${avg:.0f}</strong>."
    elif target_price >= avg + 2:
        verdict = f"<strong>Slightly above average.</strong> Comparables average <strong>${avg:.0f}</strong> — you may find a better deal."
    else:
        verdict = f"<strong>Fairly priced.</strong> Sits right at the comparable average of <strong>${avg:.0f}</strong>."
    verdict += f" Range: ${mn:.0f}–${mx:.0f}. {cheaper} cheaper option{'s' if cheaper!=1 else ''} and {pricier} pricier listing{'s' if pricier!=1 else ''} found."

    cards = ""
    for c in comps:
        delta = float(c.get("price_delta", 0))
        dc = _delta_class(delta)
        dl = "same price" if delta == 0 else f"±${delta:.0f}"
        cards += f"""
        <div class="ff-card">
          <div class="ff-card-corner"></div>
          <p class="ff-card-price">${c['price']:.0f}</p>
          <p class="ff-card-title">{c['title']}</p>
          <div class="ff-card-pills">
            <span class="ff-pill ff-pill-platform">{c['platform']}</span>
            <span class="ff-pill">{c['condition']}</span>
            <span class="ff-pill {dc}">{dl}</span>
          </div>
        </div>"""

    return f"""
<style>
.ff-section-label{{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--color-text-tertiary);margin:0 0 10px}}
.ff-target{{display:flex;align-items:center;justify-content:space-between;background:var(--color-background-primary);border:.5px solid var(--color-border-secondary);border-radius:var(--border-radius-lg);padding:12px 16px;margin-bottom:22px}}
.ff-target-name{{font-size:14px;font-weight:500;color:var(--color-text-primary);margin:0 0 2px}}
.ff-target-meta{{font-size:12px;color:var(--color-text-secondary);margin:0}}
.ff-target-price{{font-family:var(--font-mono);font-size:20px;font-weight:500;color:var(--color-text-primary)}}
.ff-deck{{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:18px}}
.ff-card{{position:relative;background:var(--color-background-primary);border:.5px solid var(--color-border-tertiary);border-radius:var(--border-radius-lg);padding:12px 14px 14px;width:118px;cursor:default;transition:transform .18s ease,width .18s ease,border-color .18s ease;overflow:hidden;flex-shrink:0}}
.ff-card:hover{{transform:translateY(-6px) scale(1.03);width:148px;border-color:var(--color-border-secondary);z-index:10}}
.ff-card-corner{{position:absolute;top:0;right:0;width:0;height:0;border-style:solid;border-width:0 20px 20px 0;border-color:transparent var(--color-border-secondary) transparent transparent;border-radius:0 var(--border-radius-lg) 0 0;transition:border-width .18s ease}}
.ff-card:hover .ff-card-corner{{border-width:0 26px 26px 0}}
.ff-card-price{{font-family:var(--font-mono);font-size:18px;font-weight:500;color:var(--color-text-primary);margin:0 0 5px;line-height:1}}
.ff-card-title{{font-size:12px;font-weight:500;color:var(--color-text-primary);margin:0 0 8px;line-height:1.35;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;transition:white-space .18s ease}}
.ff-card:hover .ff-card-title{{white-space:normal}}
.ff-card-pills{{display:flex;flex-wrap:wrap;gap:4px}}
.ff-pill{{font-size:10px;padding:2px 6px;border-radius:20px;border:.5px solid var(--color-border-tertiary);color:var(--color-text-secondary);background:var(--color-background-secondary);white-space:nowrap}}
.ff-pill-platform{{border-color:#B5D4F4;color:#185FA5;background:#E6F1FB}}
.ff-pill-delta-good{{border-color:#C0DD97;color:#3B6D11;background:#EAF3DE}}
.ff-pill-delta-mid{{border-color:#FAC775;color:#854F0B;background:#FAEEDA}}
.ff-pill-delta-far{{border-color:#F5C4B3;color:#993C1D;background:#FAECE7}}
.ff-verdict{{padding:10px 14px;background:var(--color-background-secondary);border-radius:var(--border-radius-md);font-size:12px;color:var(--color-text-secondary);line-height:1.5}}
.ff-verdict strong{{color:var(--color-text-primary);font-weight:500}}
@media(prefers-color-scheme:dark){{
  .ff-pill-platform{{border-color:#0C447C;color:#B5D4F4;background:#042C53}}
  .ff-pill-delta-good{{border-color:#27500A;color:#C0DD97;background:#173404}}
  .ff-pill-delta-mid{{border-color:#633806;color:#FAC775;background:#412402}}
  .ff-pill-delta-far{{border-color:#712B13;color:#F5C4B3;background:#4A1B0C}}
}}
</style>
<div>
  <p class="ff-section-label">selected item</p>
  <div class="ff-target">
    <div>
      <p class="ff-target-name">{target.get('title','')}</p>
      <p class="ff-target-meta">{target.get('platform','')} &nbsp;·&nbsp; {target.get('condition','')} &nbsp;·&nbsp; size {target.get('size','')}</p>
    </div>
    <span class="ff-target-price">${target_price:.0f}</span>
  </div>
  <p class="ff-section-label">comparable prices &nbsp;<span style="font-weight:400;letter-spacing:0;text-transform:none;font-size:11px;color:var(--color-text-tertiary)">— hover to expand</span></p>
  <div class="ff-deck">{cards}</div>
  <div class="ff-verdict">{verdict}</div>
</div>"""


def handle_query(query, wardrobe_choice):
    """Map a user query + wardrobe choice to four output panel values.

    Returns:
        tuple[str, str, str, str]: (item_md, outfit_md, fit_card_md, comps_html).
        On the error branch, the error appears in the first panel and the rest
        report that the flow stopped early.
    """
    wardrobe = get_empty_wardrobe() if wardrobe_choice == "Empty wardrobe" else get_example_wardrobe()
    session = run_agent(query, wardrobe)

    if session["error"]:
        return (
            f"⚠️ {session['error']}",
            "_No outfit generated — search returned no matches._",
            "_No fit card generated — search returned no matches._",
            "<p style='color:var(--color-text-secondary);font-size:13px;'>No comparable prices — the search returned no results.</p>",
        )

    comps_html = _build_comps_html(session["selected_item"], session["comparable_prices"] or [])

    return (
        _format_item(session["selected_item"]),
        session["outfit_suggestion"],
        session["fit_card"],
        comps_html,
    )


with gr.Blocks(title="FitFindr") as demo:
    gr.Markdown("# 🧥 FitFindr\nFind a secondhand piece and figure out how to wear it.")

    with gr.Row():
        query = gr.Textbox(
            label="What are you looking for?",
            placeholder="vintage graphic tee under $30, size M",
            scale=3,
        )
        wardrobe_choice = gr.Dropdown(
            choices=["Example wardrobe", "Empty wardrobe"],
            value="Example wardrobe",
            label="Wardrobe",
            scale=1,
        )
    go = gr.Button("Find my fit", variant="primary")

    with gr.Row():
        out_item   = gr.Markdown(label="Top match")
        out_outfit = gr.Markdown(label="Outfit suggestion")
        out_card   = gr.Markdown(label="Fit card")

    out_comps = gr.HTML(label="Comparable prices")

    go.click(handle_query, inputs=[query, wardrobe_choice],
             outputs=[out_item, out_outfit, out_card, out_comps])
    query.submit(handle_query, inputs=[query, wardrobe_choice],
                 outputs=[out_item, out_outfit, out_card, out_comps])


if __name__ == "__main__":
    demo.launch()
