#!/usr/bin/env python3
"""Import the CC0 English-pattern 54-card deck used by the simulator."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

from PIL import Image, ImageDraw


SOURCE_URL = (
    "https://upload.wikimedia.org/wikipedia/commons/thumb/b/b0/"
    "English_pattern_playing_cards_deck_PLUS_CC0.svg/"
    "3840px-English_pattern_playing_cards_deck_PLUS_CC0.svg.png"
)
SOURCE_PAGE = (
    "https://commons.wikimedia.org/wiki/"
    "File:English_pattern_playing_cards_deck_PLUS_CC0.svg"
)
EXPECTED_SIZE = (3840, 2167)
X_RANGES = (
    (28, 301),
    (322, 594),
    (614, 886),
    (908, 1180),
    (1201, 1473),
    (1494, 1766),
    (1787, 2059),
    (2080, 2352),
    (2373, 2645),
    (2667, 2938),
    (2959, 3231),
    (3253, 3525),
    (3546, 3818),
)
Y_RANGES = (
    (22, 428),
    (450, 857),
    (878, 1285),
    (1307, 1714),
    (1734, 2146),
)
SUITS = ("spades", "hearts", "diamonds", "clubs")
RANKS = (
    "ace",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "10",
    "jack",
    "queen",
    "king",
)


def _read_source(source: Path | None) -> Image.Image:
    if source is not None:
        return Image.open(source).convert("RGB")
    with urlopen(SOURCE_URL, timeout=60) as response:
        return Image.open(response).convert("RGB")


def _clean_card(card: Image.Image) -> Image.Image:
    # The atlas uses green outside its rounded card outline. Flood only the
    # edge-connected green area so green details inside a court card survive.
    card = card.copy()
    for seed in (
        (0, 0),
        (card.width - 1, 0),
        (0, card.height - 1),
        (card.width - 1, card.height - 1),
    ):
        ImageDraw.floodfill(card, seed, (255, 255, 255), thresh=52)
    pixels = card.load()
    for y_value in range(card.height):
        for x_value in range(card.width):
            red, green, blue = pixels[x_value, y_value]
            if green > 80 and green > red * 1.35 and green > blue * 1.25:
                pixels[x_value, y_value] = (255, 255, 255)
    return card.resize((500, 726), Image.Resampling.LANCZOS)


def _save_card(
    atlas: Image.Image,
    output_dir: Path,
    *,
    row: int,
    column: int,
    card_id: str,
    name: str,
) -> dict[str, str]:
    left, right = X_RANGES[column]
    top, bottom = Y_RANGES[row]
    card = _clean_card(atlas.crop((left, top, right + 1, bottom + 1)))
    filename = f"{card_id}.png"
    destination = output_dir / filename
    card.save(destination, format="PNG", optimize=True)
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    return {
        "id": card_id,
        "name": name,
        "file": filename,
        "sha256": digest,
    }


def import_deck(atlas: Image.Image, output_dir: Path) -> None:
    if atlas.size != EXPECTED_SIZE:
        raise ValueError(
            f"Expected atlas size {EXPECTED_SIZE}, received {atlas.size}."
        )
    output_dir.mkdir(parents=True, exist_ok=True)
    cards: list[dict[str, str]] = []
    for row, suit in enumerate(SUITS):
        for column, rank in enumerate(RANKS):
            card_id = f"{rank}_of_{suit}"
            cards.append(
                _save_card(
                    atlas,
                    output_dir,
                    row=row,
                    column=column,
                    card_id=card_id,
                    name=f"{rank.title()} of {suit.title()}",
                )
            )
    cards.append(
        _save_card(
            atlas,
            output_dir,
            row=4,
            column=1,
            card_id="black_joker",
            name="Black Joker",
        )
    )
    cards.append(
        _save_card(
            atlas,
            output_dir,
            row=4,
            column=2,
            card_id="red_joker",
            name="Red Joker",
        )
    )
    manifest = {
        "name": "English Pattern Playing Cards",
        "card_count": len(cards),
        "source_page": SOURCE_PAGE,
        "source_image": SOURCE_URL,
        "license": "CC0-1.0",
        "cards": cards,
    }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--source",
        type=Path,
        help="Optional already-downloaded 3840 px Wikimedia PNG atlas.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "assets"
        / "playing_cards"
        / "png",
    )
    args = parser.parse_args()
    import_deck(_read_source(args.source), args.output)
    print(f"Imported 54 cards into {args.output.resolve()}")


if __name__ == "__main__":
    main()
