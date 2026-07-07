"""
Generates a SYNTHETIC/DUMMY UAE-style bank statement PDF for testing the
extraction pipeline. This is NOT a real bank's format/branding — it's a
generic fictitious bank ("Gulf Horizon Bank") used purely so we can build
and test the parsing logic before Dr. Zardova sends a real sample.
"""

from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors

styles = getSampleStyleSheet()

def build_statement(filename="sample_statement_gulf_horizon.pdf"):
    doc = SimpleDocTemplate(filename, pagesize=A4,
                             topMargin=20*mm, bottomMargin=20*mm,
                             leftMargin=18*mm, rightMargin=18*mm)
    story = []

    # Header
    story.append(Paragraph("<b>GULF HORIZON BANK</b>", styles["Title"]))
    story.append(Paragraph("Account Statement (Sample / Test Data Only)", styles["Normal"]))
    story.append(Spacer(1, 10))

    header_info = [
        ["Account Holder:", "Zardova Accounting Services LLC"],
        ["Account Number:", "013-4482910-001"],
        ["IBAN:", "AE07 0330 0000 1344 8291 0001"],
        ["Currency:", "AED"],
        ["Statement Period:", "01 Jun 2026 - 30 Jun 2026"],
    ]
    t = Table(header_info, colWidths=[110, 300])
    t.setStyle(TableStyle([
        ("FONTNAME", (0,0), (0,-1), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,-1), 9),
        ("BOTTOMPADDING", (0,0), (-1,-1), 4),
    ]))
    story.append(t)
    story.append(Spacer(1, 14))

    # Transactions table
    data = [["Date", "Narration", "Debit (AED)", "Credit (AED)", "Balance (AED)"]]

    rows = [
        ("01-Jun-2026", "OPENING BALANCE", "", "", "45,200.00"),
        ("02-Jun-2026", "FT-INWARD REF CLIENT INVOICE 1042", "", "12,500.00", "57,700.00"),
        ("03-Jun-2026", "POS PURCHASE OFFICE SUPPLIES CO", "620.00", "", "57,080.00"),
        ("05-Jun-2026", "DEWA UTILITY BILL PAYMENT", "845.30", "", "56,234.70"),
        ("07-Jun-2026", "SALARY TRANSFER - STAFF PAYROLL", "18,000.00", "", "38,234.70"),
        ("10-Jun-2026", "FT-OUTWARD VENDOR PAYMENT REF 8834", "5,400.00", "", "32,834.70"),
        ("12-Jun-2026", "FT-INWARD REF CLIENT INVOICE 1043", "", "9,200.00", "42,034.70"),
        ("15-Jun-2026", "VAT PAYMENT FTA", "2,110.00", "", "39,924.70"),
        ("18-Jun-2026", "POS PURCHASE FUEL STATION", "180.00", "", "39,744.70"),
        ("20-Jun-2026", "TELECOM BILL DU PAYMENT", "312.50", "", "39,432.20"),
        ("22-Jun-2026", "FT-INWARD REF CLIENT INVOICE 1044", "", "7,850.00", "47,282.20"),
        ("25-Jun-2026", "OFFICE RENT PAYMENT", "9,000.00", "", "38,282.20"),
        ("28-Jun-2026", "BANK CHARGES - ACCOUNT MAINTENANCE", "75.00", "", "38,207.20"),
        ("30-Jun-2026", "CLOSING BALANCE", "", "", "38,207.20"),
    ]
    data.extend(rows)

    table = Table(data, colWidths=[65, 220, 70, 70, 75])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0,0), (-1,0), colors.HexColor("#1f3a5f")),
        ("TEXTCOLOR", (0,0), (-1,0), colors.white),
        ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
        ("FONTSIZE", (0,0), (-1,-1), 7.5),
        ("GRID", (0,0), (-1,-1), 0.4, colors.grey),
        ("ALIGN", (2,0), (4,-1), "RIGHT"),
        ("ROWBACKGROUNDS", (0,1), (-1,-1), [colors.white, colors.HexColor("#f2f5f8")]),
        ("TOPPADDING", (0,0), (-1,-1), 3),
        ("BOTTOMPADDING", (0,0), (-1,-1), 3),
    ]))
    story.append(table)
    story.append(Spacer(1, 14))
    story.append(Paragraph(
        "<i>This is synthetic test data generated for automation development purposes only. "
        "It does not represent any real account or individual.</i>", styles["Normal"]))

    doc.build(story)
    print(f"Created: {filename}")

if __name__ == "__main__":
    build_statement()
