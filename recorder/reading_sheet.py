"""Build the optional offline singer sheet with ReportLab and uharfbuzz."""
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from guides import ROOT, plans


def build():
    font = TTFont("Manas", str(ROOT / "web/assets/NotoSansDevanagari.ttf"), shapable=True)
    if not font.shapable:
        raise RuntimeError("Install uharfbuzz for Devanagari shaping.")
    pdfmetrics.registerFont(font)
    target = ROOT / "output/pdf/Sundarkand.pdf"
    target.parent.mkdir(exist_ok=True, parents=True)
    page = Canvas(str(target), pagesize=A4)
    page.setTitle("सुन्दरकाण्ड · दोहा ४–६")
    width, height = A4
    cards = plans()[0]["cards"]
    green, indigo, gold = "#12584d", "#293d72", "#86591c"

    def line(y, words, size, color):
        page.setFillColor(HexColor(color))
        page.setFont("Manas", size)
        page.drawCentredString(width/2, height-y, words, shaping=True)

    for i, number in enumerate("४५६"):
        section = cards[i*5:i*5+5]
        line(40, "श्रीरामचरितमानस", 14, gold)
        line(79, "सुन्दरकाण्ड", 27, green)
        line(108, "चौपाई   •   दोहा " + number, 14, green)
        page.setLineWidth(.6)
        page.setStrokeColor(HexColor("#ddc99f"))
        for j, card in enumerate(section):
            y = 128+j*101
            if j==4:
                page.setFillColor(HexColor("#eff2fc"))
                page.roundRect(23,height-y-96,width-46,96,10,stroke=0,fill=1)
            else:
                page.line(55,height-y,width-55,height-y)
            for k, words in enumerate(card["lines"]):
                line(y+38+35*k, words, 19, indigo if j==4 else "#202f2c")
        line(671, "मंगल भवन", 14, gold)
        for k, words in enumerate(section[-1]["refrain"]):
            line(707+k*32, words, 18, green)
        page.line(55,64,width-55,64)
        line(804, "पृष्ठ " + ["७१८","७१९","७१९–७२०"][i] + "      •      " + "१२३"[i] + " / ३", 12, gold)
        page.showPage()
    page.save()


if __name__ == "__main__":
    build()
