from datetime import datetime

from flask import render_template
from weasyprint import HTML


def generer_pdf_cahier(cahier, sections, version_label=None, date_document=None):
    html = render_template(
        "cahiers/pdf.html",
        cahier=cahier,
        sections=sections,
        version_label=version_label or cahier.version_label,
        date_document=(date_document or datetime.now()).strftime("%d/%m/%Y"),
    )
    return HTML(string=html).write_pdf()
