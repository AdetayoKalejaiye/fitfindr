"""Data loading helpers for FitFindr.

These functions are the single source of truth for reading the mock dataset
and for producing wardrobe fixtures. Tools should call these rather than
re-implementing file loading.
"""

import json
import os

_DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def load_listings():
    """Load the full mock listings dataset.

    Returns:
        list[dict]: every listing in data/listings.json. Each dict has keys:
            id, title, description, category, style_tags, size, condition,
            price, colors, brand, platform.
    """
    path = os.path.join(_DATA_DIR, "listings.json")
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_example_wardrobe():
    """A populated wardrobe used for happy-path testing.

    Returns:
        dict: {"style_summary": str, "items": list[dict]} with several pieces.
    """
    return {
        "style_summary": "baggy 90s grunge with chunky shoes and a soft edge",
        "items": [
            {
                "category": "bottom",
                "description": "medium-wash wide-leg jeans",
                "colors": ["blue"],
                "style_tags": ["baggy", "denim", "90s", "wide-leg"],
            },
            {
                "category": "shoes",
                "description": "chunky black platform Doc Martens",
                "colors": ["black"],
                "style_tags": ["chunky", "grunge", "boots"],
            },
            {
                "category": "outerwear",
                "description": "oversized light-wash denim jacket",
                "colors": ["light blue"],
                "style_tags": ["denim", "oversized", "casual"],
            },
            {
                "category": "accessory",
                "description": "silver layered chain necklace",
                "colors": ["silver"],
                "style_tags": ["edgy", "minimalist"],
            },
        ],
    }


def get_empty_wardrobe():
    """An empty wardrobe used to test the minimal-wardrobe failure mode.

    Returns:
        dict: {"style_summary": "", "items": []}
    """
    return {"style_summary": "", "items": []}
