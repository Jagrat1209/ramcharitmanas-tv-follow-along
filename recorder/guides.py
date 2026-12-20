"""Independent reading plans using stable IDs from the Paath edition."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REFRAIN = ["मंगल भवन अमंगल हारी।", "द्रवउ सो दसरथ अजिर बिहारी॥"]


def plans():
    book = sorted(json.loads((ROOT / "passages.json").read_bytes())["passages"], key=lambda b:b["order"])
    start = next(i for i, b in enumerate(book) if b["id"] == "sundar-p0718-02")

    cards = []
    for block in book[start:]:
        card = {k: block[k] for k in ("id", "form", "kand", "printed_pages", "lines")}
        # Checked against the print masks on pages 719 and 720. Keep the live book untouched.
        card["lines"] = [line.replace("सज्जान", "सज्जन") for line in card["lines"]]
        if block["form"] == "दोहा":
            card["refrain"] = REFRAIN
        cards.append(card)
        if block["id"] == "sundar-p0720-04":
            break
    if len(cards) != 15 or sum("refrain" in c for c in cards) != 3:
        raise ValueError("Check the Sundarkand passage range.")
    return [
        dict(id="group", title="सुन्दरकाण्ड", time="Pages 718–720", sound="One continuous take · instruments optional",
             task="Sing as you do during Paath. Alternate naturally and change leads whenever you normally would. Include राम, जयकार and मंगल भवन as usual.",
             cards=cards),
        dict(id="free", title="Your own passage", time="Any section of your book", sound="One continuous take",
             task="Let the groups alternate in their usual way. Note the starting words or page after recording.",
             cards=[dict(form="Open reading", lines=["Read from your own book."])])]
