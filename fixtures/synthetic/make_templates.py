"""Builds the synthetic report templates (original design, invented content).

Run `python make_templates.py` to rewrite `templates/*.docx`. The output is reproducible:
core properties are pinned and the zip entries get a fixed timestamp.
"""

import datetime as dt
import io
import re
import sys
import zipfile
from pathlib import Path

from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Pt, RGBColor

OUT = Path(__file__).parent / "templates"
NAMES = [
    "base",
    "new-field",
    "reordered",
    "example-values",
    "instructions",
    "split-runs",
    "unsupported",
]

PERSONAL = [
    "Residence",
    "Birth year",
    "Languages",
    "Family status",
    "Education level",
    "Availability",
    "Notice period",
    "Driving licence",
]
LISTS = ["Education", "Certifications", "Board roles", "Publications"]
GREY = RGBColor(0x80, 0x80, 0x80)


class Builder:
    """One template. `variant` is the template name; it switches the small differences."""

    def __init__(self, variant: str) -> None:
        self.variant = variant
        self.doc = Document()
        self.doc.styles["Normal"].font.name = "Calibri"
        self.doc.styles["Normal"].font.size = Pt(11)

    def par(self, *runs, heading=False):
        """Adds a paragraph. A run is a str or a (text, {"b","i","grey"}) pair."""
        p = self.doc.add_paragraph()
        if heading:
            p.paragraph_format.keep_with_next = True
            p._p.get_or_add_pPr().append(
                parse_xml(
                    f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="6" '
                    'w:space="1" w:color="1F4E79"/></w:pBdr>'
                )
            )
        for run in runs:
            text, fmt = (run, {}) if isinstance(run, str) else run
            self._add_run(p, text, {**fmt, "b": fmt.get("b", heading)})
        return p

    def _add_run(self, p, text, fmt):
        # In split-runs, a bracketed placeholder is cut into pieces with spell-check marks.
        cuts = [0]
        if self.variant == "split-runs":
            cuts += [(m.start() + m.end()) // 2 for m in re.finditer(r"\[[^\]]+\]", text)]
        cuts.append(len(text))
        pieces = [text[a:b] for a, b in zip(cuts, cuts[1:], strict=False)]
        for i, piece in enumerate(pieces):
            if i:
                p._p.append(parse_xml(f'<w:proofErr {nsdecls("w")} w:type="spellStart"/>'))
            r = p.add_run(piece)
            r.bold = fmt.get("b") or None
            r.italic = fmt.get("i") or None
            if fmt.get("grey"):
                r.font.color.rgb = GREY

    def heading(self, text):
        self.par(text, heading=True)

    def hint(self, text):
        """A writer instruction, only in the `instructions` template."""
        if self.variant == "instructions":
            self.par((text, {"i": True, "grey": True}))

    def example(self, placeholder, value):
        return value if self.variant == "example-values" else placeholder

    # Sections -------------------------------------------------------------------------

    def header_footer(self):
        sec = self.doc.sections[0]
        sec.header.paragraphs[0].text = ""
        sec.header.paragraphs[0].add_run(
            f"Confidential - {self.example('[Candidate Name]', 'Jane Example')}"
        )
        footer = sec.footer.paragraphs[0]
        footer._p.append(
            parse_xml(
                f'<w:fldSimple {nsdecls("w")} w:instr=" PAGE ">'
                "<w:r><w:t>1</w:t></w:r></w:fldSimple>"
            )
        )

    def cover(self):
        self.par((self.example("[Candidate Name]", "Jane Example"), {"b": True}))
        self.par(self.example("[Job Title]", "Senior Analyst"))
        self.par(
            "This profile is confidential and was prepared for "
            f"{self.example('[Client Name]', 'Contoso Ltd')} only. Please do not share it "
            f"with anyone outside {self.example('[Client Name]', 'Contoso Ltd')}."
        )
        self.par("Date:\t", self.example("XXXX-XX", "2024-05"))
        self.par("Prepared by:\t", self.example("[Consultant Email]", "ada@example.test"))

    def personal(self):
        self.heading("Personal details")
        fields = PERSONAL + (["Nationality"] if self.variant == "new-field" else [])
        for label in fields:
            self.par(f"{label}:\t")

    def lists(self):
        for name in LISTS:
            self.heading(name)
            self.par("XXXX\t")
            self.par("XXXX\t")  # the extra sample row

    def current_position(self):
        self.heading("Current position")
        self.par("Employer:\t")
        self.par("Role:\t")

    def career(self):
        self.heading("Career")
        self.hint("In chronological order")
        # Layout 1: company line with nested positions.
        self.par(
            "XXXX-XX - XXXX-XX\t",
            (self.example("[Company Name]", "Fabricorp"), {"b": True}),
        )
        self.par(("Short description of company", {"i": True, "grey": True}))
        self.par("XXXX-XX - XXXX-XX\t", self.example("[Position]", "Team Lead"))
        # Layout 2: a company with one position on a single line.
        self.par("XXXX-XX - XXXX-XX\t[Company Name]. [Position]")
        # Layout 3: colon layout.
        self.par("[Company Name]: [Position], XXXX-XX - XXXX-XX")

    def comments(self):
        self.heading("Comments")
        self.par(("[Consultant: write your comments here]", {"i": True}))

    def unsupported_parts(self):
        body = self.doc.element.body
        sect = body[-1]
        # A text box (legacy VML) in its own paragraph.
        textbox = parse_xml(
            f'<w:p {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">'
            '<w:r><w:pict><v:shape type="#_x0000_t202" style="width:150pt;height:30pt">'
            "<v:textbox><w:txbxContent><w:p><w:r><w:t>Side note</w:t></w:r></w:p>"
            "</w:txbxContent></v:textbox></v:shape></w:pict></w:r></w:p>"
        )
        # A block-level content control, and an inline one.
        block_sdt = parse_xml(
            f"<w:sdt {nsdecls('w')}><w:sdtPr/><w:sdtContent><w:p><w:r>"
            "<w:t>Pick a status</w:t></w:r></w:p></w:sdtContent></w:sdt>"
        )
        inline = self.par("Reviewed on: ")
        inline._p.append(
            parse_xml(
                f"<w:sdt {nsdecls('w')}><w:sdtPr/><w:sdtContent><w:r><w:t>[Review date]</w:t>"
                "</w:r></w:sdtContent></w:sdt>"
            )
        )
        sect.addprevious(textbox)
        sect.addprevious(block_sdt)

    def build(self) -> bytes:
        self.header_footer()
        top = [self.cover]
        if self.variant == "reordered":
            order = [self.career, self.lists, self.current_position, self.personal]
        else:
            order = [self.personal, self.lists, self.current_position, self.career]
        for section in top + order + [self.comments]:
            section()
        if self.variant == "unsupported":
            self.unsupported_parts()
        props = self.doc.core_properties
        props.author = props.last_modified_by = "Synthetic Fixtures"
        props.title = f"Synthetic template {self.variant}"
        props.created = props.modified = dt.datetime(2026, 1, 1)
        props.revision = 1
        buf = io.BytesIO()
        self.doc.save(buf)
        return reproducible(buf.getvalue())


def reproducible(data: bytes) -> bytes:
    """Rewrites the zip with a fixed timestamp so the bytes do not depend on the clock."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            new = zipfile.ZipInfo(info.filename, date_time=(2026, 1, 1, 0, 0, 0))
            new.compress_type = zipfile.ZIP_DEFLATED
            dst.writestr(new, src.read(info.filename))
    return out.getvalue()


def build(name: str) -> bytes:
    return Builder(name).build()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name in NAMES:
        (OUT / f"{name}.docx").write_bytes(build(name))
        print(f"wrote templates/{name}.docx")


if __name__ == "__main__":
    sys.exit(main())
