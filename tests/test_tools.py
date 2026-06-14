"""Tool and agent tests. Run with: pytest tests/"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tools import search_listings, suggest_outfit, create_fit_card
from agent import run_agent, parse_query
from utils.data_loader import get_example_wardrobe, get_empty_wardrobe


# ---------- search_listings ----------

def test_search_returns_results():
    results = search_listings("vintage graphic tee", size=None, max_price=50)
    assert isinstance(results, list)
    assert len(results) > 0


def test_search_empty_results():
    results = search_listings("designer ballgown", size="XXS", max_price=5)
    assert results == []  # empty list, no exception


def test_search_price_filter():
    results = search_listings("tee", size=None, max_price=20)
    assert all(item["price"] <= 20 for item in results)


def test_search_size_filter():
    results = search_listings("tee", size="M", max_price=None)
    assert all(item["size"] == "M" for item in results)


def test_search_sorted_by_relevance():
    results = search_listings("vintage graphic tee", size=None, max_price=None)
    # First result should be at least as relevant as the last (overlap is the
    # primary sort key), so a clearly relevant item leads.
    assert "graphic" in " ".join(results[0]["style_tags"]).lower() \
        or "graphic" in results[0]["title"].lower()


# ---------- suggest_outfit ----------

def test_suggest_outfit_with_wardrobe():
    item = search_listings("vintage graphic tee", size=None, max_price=50)[0]
    out = suggest_outfit(item, get_example_wardrobe())
    assert isinstance(out, str) and len(out) > 0


def test_suggest_outfit_empty_wardrobe():
    item = search_listings("vintage graphic tee", size=None, max_price=50)[0]
    out = suggest_outfit(item, get_empty_wardrobe())
    assert isinstance(out, str) and len(out) > 0  # general advice, not a crash


# ---------- create_fit_card ----------

def test_fit_card_returns_string():
    item = search_listings("vintage graphic tee", size=None, max_price=50)[0]
    card = create_fit_card("pair it with wide-leg jeans and boots", item)
    assert isinstance(card, str) and len(card) > 0


def test_fit_card_empty_outfit_returns_error_string():
    item = search_listings("vintage graphic tee", size=None, max_price=50)[0]
    card = create_fit_card("", item)
    assert isinstance(card, str)
    assert "unavailable" in card.lower()  # error message, not an exception


# ---------- agent planning loop ----------

def test_agent_happy_path_fills_all_state():
    s = run_agent("vintage graphic tee under $30, size M")
    assert s["error"] is None
    assert s["selected_item"] is not None
    assert s["outfit_suggestion"]
    assert s["fit_card"]


def test_agent_no_results_branch_returns_early():
    s = run_agent("designer ballgown, size XXS, under $5")
    assert s["error"] is not None
    assert s["selected_item"] is None
    assert s["outfit_suggestion"] is None
    assert s["fit_card"] is None


def test_parse_query_extracts_params():
    desc, size, price = parse_query("vintage graphic tee under $30, size M")
    assert "graphic" in desc and size == "M" and price == 30.0
