"""Test/demo ke liye sample financial statement PDF banata hai (reportlab, open-source)."""
import sys

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

INCOME = [
    ("Revenue", "$1,250,000", "$1,100,000"),
    ("Cost of goods sold", "750,000", "680,000"),
    ("Gross profit", "500,000", "420,000"),
    ("Total operating expenses", "320,000", "290,000"),
    ("Operating income", "180,000", "130,000"),
    ("Interest expense", "20,000", "18,000"),
    ("Income before income taxes", "160,000", "112,000"),
    ("Income tax expense", "40,000", "28,000"),
    ("Net income", "120,000", "84,000"),
]

BALANCE = [
    ("Cash and cash equivalents", "$300,000", "$250,000"),
    ("Accounts receivable, net", "200,000", "180,000"),
    ("Inventory", "150,000", "140,000"),
    ("Total current assets", "650,000", "570,000"),
    ("Total assets", "1,500,000", "1,350,000"),
    ("Accounts payable", "120,000", "100,000"),
    ("Total current liabilities", "300,000", "260,000"),
    ("Total liabilities", "700,000", "650,000"),
    ("Total stockholders' equity", "800,000", "700,000"),
    ("Total liabilities and stockholders' equity", "1,500,000", "1,350,000"),
]


def _page(c, title, rows):
    c.setFont("Helvetica-Bold", 14)
    c.drawString(60, 740, "Acme Trading Co.")
    c.setFont("Helvetica-Bold", 12)
    c.drawString(60, 720, title)
    c.setFont("Helvetica", 10)
    c.drawRightString(400, 695, "2023")
    c.drawRightString(500, 695, "2022")
    y = 670
    for label, a, b in rows:
        c.drawString(60, y, label)
        c.drawRightString(400, y, a)
        c.drawRightString(500, y, b)
        y -= 22
    c.showPage()


def build(path, total_assets_typo=False, tax_paid_note=False):
    balance = [list(r) for r in BALANCE]
    if total_assets_typo:  # 1,500,000 -> 1,520,000
        balance[4][1] = "1,520,000"
    c = canvas.Canvas(path, pagesize=letter)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(60, 600, "Annual Report 2023")
    c.setFont("Helvetica", 11)
    c.drawString(60, 570, "Consolidated financial statements (cover page - no figures)")
    c.showPage()
    _page(c, "Consolidated Statement of Income", INCOME)
    _page(c, "Consolidated Balance Sheet", balance)
    if tax_paid_note:
        _page(c, "Notes", [("Income taxes", "35,000", "30,000")])
    c.save()


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "sample_good.pdf"
    build(out)
    build(out.replace(".pdf", "_bad.pdf"), total_assets_typo=True)
    print("created", out, "and", out.replace(".pdf", "_bad.pdf"))
