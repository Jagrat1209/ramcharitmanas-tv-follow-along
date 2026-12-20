"""Find where each word sits in the printed verse images, for the TV's live highlight.

Developer tool, run once after the book data changes:

    .venv-audio\\Scripts\\python.exe -X utf8 tools\\build_word_boxes.py

Needs numpy and Pillow. Writes word-boxes.json next to passages.json. The app
itself only reads that JSON, so the event PC needs neither package for it.

For every चौपाई and दोहा with tracking text, each printed line gets:
  - its vertical band in the image, and
  - either the horizontal span of every word ("words"), or, when the words
    cannot be separated reliably, just the span of the whole line ("span").
All coordinates are thousandths of the image width or height.
"""

import io
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from audio_sync import PRINTED_NUMBER, PRINTED_PREFIX, SYNC_FORMS, words  # noqa: E402

INK = 96               # grey level counted as ink (ink is light on black)
NARROW = 0.18          # a run narrower than this × line height is a danda
DOUBLE_DANDA_GAP = 0.35  # the two bars of ॥ sit closer than this × line height
MAX_COST = 0.12        # mean squared log error allowed between word widths and text

# Rough printed width of each character, in letter widths.
MATRA_WIDTH = {"ा": .45, "ी": .45, "ि": .35, "ो": .45, "ौ": .45}
NO_WIDTH = set("ंँःॅॆेैॉॊु ूृ़्")


def text_width(word):
    width = 0.0
    for i, ch in enumerate(word):
        if ch in MATRA_WIDTH:
            width += MATRA_WIDTH[ch]
        elif ch in NO_WIDTH:
            continue
        elif i + 1 < len(word) and word[i + 1] == "्":
            width += .55  # half form in a conjunct
        else:
            width += 1
    return max(width, .5)


def line_bands(ink, count):
    """Split the strip into `count` text lines at the widest empty rows."""
    rows = ink.any(axis=1)
    filled = np.flatnonzero(rows)
    if not len(filled):
        return None
    top, bottom = int(filled[0]), int(filled[-1]) + 1
    gaps, y = [], top
    while y < bottom:
        if rows[y]:
            y += 1
            continue
        end = y
        while end < bottom and not rows[end]:
            end += 1
        gaps.append((end - y, y, end))
        y = end
    if len(gaps) < count - 1:
        return None
    cuts = sorted(sorted(gaps, reverse=True)[:count - 1], key=lambda gap: gap[1])
    edges = [top] + [edge for _, start, end in cuts for edge in (start, end)] + [bottom]
    return [(edges[i], edges[i + 1]) for i in range(0, len(edges), 2)]


def ink_runs(band):
    columns = np.flatnonzero(band.any(axis=0))
    if not len(columns):
        return []
    runs, start, previous = [], int(columns[0]), int(columns[0])
    for x in columns[1:]:
        x = int(x)
        if x - previous > 1:
            runs.append((start, previous + 1))
            start = x
        previous = x
    runs.append((start, previous + 1))
    return runs


def content_runs(runs, height):
    """Drop dandas and everything from the first ॥ onwards (verse numbers)."""
    narrow = [b - a < NARROW * height for a, b in runs]
    end = len(runs)
    for i in range(len(runs) - 1):
        if narrow[i] and narrow[i + 1] and runs[i + 1][0] - runs[i][1] < DOUBLE_DANDA_GAP * height:
            end = i
            break
    return [run for run, thin in zip(runs[:end], narrow[:end]) if not thin]


def group(runs, count):
    """Join runs into `count` tokens, splitting at the widest gaps."""
    if len(runs) < count:
        return None
    gaps = sorted(range(len(runs) - 1), key=lambda i: runs[i + 1][0] - runs[i][1], reverse=True)
    splits = sorted(gaps[:count - 1])
    tokens, start = [], 0
    for split in splits + [len(runs) - 1]:
        tokens.append((runs[start][0], runs[split][1]))
        start = split + 1
    return tokens


def fit_cost(tokens, expected):
    ratios = [(b - a) / e for (a, b), e in zip(tokens, expected)]
    scale = sorted(ratios)[len(ratios) // 2]
    return sum(math.log(r / scale) ** 2 for r in ratios) / len(ratios)


def locate_words(band, height, line):
    """Return (word spans or None, whole-line span or None)."""
    text = PRINTED_NUMBER.sub("", PRINTED_PREFIX.sub("", line))
    line_words = words(text)
    runs = content_runs(ink_runs(band), height)
    if not runs or not line_words:
        return None, None
    expected = [text_width(word) for word in line_words]
    best = None
    # A printed दो०— or सो०— prefix shows up as one or two extra tokens on the left.
    for prefix in ((1, 2) if PRINTED_PREFIX.match(line) else (0,)):
        tokens = group(runs, len(line_words) + prefix)
        if not tokens:
            continue
        tokens = tokens[prefix:]
        cost = fit_cost(tokens, expected)
        if best is None or cost < best[0]:
            best = (cost, tokens)
    if best and best[0] <= MAX_COST:
        return best[1], None
    # Fall back to the line's extent, skipping a likely prefix.
    start = runs[0][0]
    if PRINTED_PREFIX.match(line) and best:
        start = best[1][0][0]
    return None, (start, runs[-1][1])


def main():
    source = json.loads((ROOT / "passages.json").read_text(encoding="utf-8"))
    book = zipfile.ZipFile(ROOT / "book-ink.zip")
    cache = {}

    def sheet(name):
        if name not in cache:
            cache.clear()
            image = Image.open(io.BytesIO(book.read(name))).convert("L")
            cache[name] = np.asarray(image) > INK
        return cache[name]

    def thousandths(value, total):
        return round(1000 * value / total)

    boxes, tally = {}, {"words": 0, "span": 0, "skipped": 0}
    for passage in source["passages"]:
        lines = passage.get("lines") or []
        fragments = passage.get("fragments") or []
        if passage["form"] not in SYNC_FORMS or not lines or len(fragments) != 1:
            continue
        fragment = fragments[0]
        ink = sheet(fragment["file"])[fragment["top"]:fragment["top"] + fragment["height"]]
        bands = line_bands(ink, len(lines))
        if not bands:
            tally["skipped"] += 1
            continue
        width, height = ink.shape[1], ink.shape[0]
        entry = []
        for line, (y0, y1) in zip(lines, bands):
            spans, extent = locate_words(ink[y0:y1], y1 - y0, line)
            row = {"y": [thousandths(y0, height), thousandths(y1, height)]}
            if spans:
                row["words"] = [[thousandths(a, width), thousandths(b, width)] for a, b in spans]
                tally["words"] += 1
            elif extent:
                row["span"] = [thousandths(extent[0], width), thousandths(extent[1], width)]
                tally["span"] += 1
            else:
                entry = None
                break
            entry.append(row)
        if entry:
            boxes[passage["id"]] = entry
        else:
            tally["skipped"] += 1

    output = ROOT / "word-boxes.json"
    output.write_text(json.dumps({"edition": source.get("edition"), "passages": boxes},
                                 ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    lines = tally["words"] + tally["span"]
    print(f"{len(boxes)} passages, {lines} lines: {tally['words']} with word positions "
          f"({100 * tally['words'] / max(lines, 1):.1f}%), {tally['span']} with line span only, "
          f"{tally['skipped']} passages skipped. Wrote {output.name} "
          f"({output.stat().st_size // 1024} KiB).")


if __name__ == "__main__":
    main()
