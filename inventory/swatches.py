"""The preset swatch palette: named roofing colors, so a color name looks the same on every
product (e.g. "Weathered Wood" on each shingle line)."""

SWATCHES = {
    "Barkwood": "#5b4434",
    "Black": "#111111",
    "Bronze": "#4e3b2a",
    "Brown": "#6b4423",
    "Charcoal": "#3a3a3a",
    "Clear": "#d9e6ec",
    "Colonial Slate": "#4a5560",
    "Copper": "#b87333",
    "Driftwood": "#a39382",
    "Estate Gray": "#6e6e6e",
    "Galvanized": "#b8bcc0",
    "Heather Blend": "#6b5a5e",
    "Hickory": "#8b5a2b",
    "Hunter Green": "#355e3b",
    "Moire Black": "#2b2b2b",
    "Onyx Black": "#1c1c1c",
    "Pewter Gray": "#8a8d8f",
    "Pristine Black": "#222222",
    "Shakewood": "#9c7a54",
    "Silver": "#c0c0c0",
    "Tan": "#c8ad7f",
    "Teak": "#6f5038",
    "Terra Cotta": "#b5562f",
    "Weathered Wood": "#7d6e5d",
    "White": "#f5f5f5",
}

_BY_NAME = {name.casefold(): swatch for name, swatch in SWATCHES.items()}


def swatch_for(color_name):
    """The preset swatch for a color name (ignoring case and outer spaces), or ``""``."""
    return _BY_NAME.get(color_name.strip().casefold(), "")
