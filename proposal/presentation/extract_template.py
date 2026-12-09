"""Extracts the TUM slide template (masters, layouts, theme, logo) from a finished TUM deck.

    uv run --no-project --with python-pptx python proposal/presentation/extract_template.py SOURCE.pptx

Writes `template/TUM_template.pptx` (all masters and layouts, no slides, neutral footer, no
author metadata) and the bell-tower drawing of the source's title slide next to it.
"""

from __future__ import annotations

import sys
from pathlib import Path

from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

HERE = Path(__file__).resolve().parent
OUT = HERE / "template"
NEUTRAL_FOOTER = "Name (TUM) | Talk | Course"
SECTIONS_EXT = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
APP_XML = (
    b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    b'<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties" '
    b'xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes">'
    b"<PresentationFormat>On-screen Show (16:9)</PresentationFormat>"
    b"<Application>Microsoft Macintosh PowerPoint</Application><AppVersion>16.0000</AppVersion></Properties>"
)


def set_footer(shape, text: str) -> None:
    """Replaces the text of a footer placeholder, keeping the formatting of its first run."""
    paragraph = shape.text_frame.paragraphs[0]
    runs = paragraph.runs
    if runs:
        runs[0].text = text
        for run in runs[1:]:
            run._r.getparent().remove(run._r)
    else:
        paragraph.add_run().text = text


def main(source: str) -> None:
    OUT.mkdir(exist_ok=True)
    prs = Presentation(source)

    # the bell-tower drawing of the title slide is part of the TUM design, keep it as an asset
    for shape in prs.slides[0].shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            image = shape.image
            (OUT / f"tum_glockenturm.{image.ext}").write_bytes(image.blob)
            break

    # drop every slide; unreferenced parts (notes, slide media) are not written on save
    slide_ids = prs.slides._sldIdLst
    for slide_id in list(slide_ids):
        prs.part.drop_rel(slide_id.rId)
        slide_ids.remove(slide_id)
    # the section list still names the dropped slides
    for ext in prs.part._element.findall(f"{qn('p:extLst')}/{qn('p:ext')}"):
        if ext.get("uri") == SECTIONS_EXT:
            ext.getparent().remove(ext)

    # neutral default footer on every master and layout
    for master in prs.slide_masters:
        holders = list(master.placeholders)
        for layout in master.slide_layouts:
            holders.extend(layout.placeholders)
        for shape in holders:
            if shape.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
                set_footer(shape, NEUTRAL_FOOTER)

    # no author metadata and no thumbnail of somebody else's title slide
    core = prs.core_properties
    core.author = ""
    core.last_modified_by = ""
    core.title = "TUM slide template"
    core.revision = 1
    package = prs.part.package
    for r_id, rel in list(package._rels.items()):
        if rel.reltype == RT.THUMBNAIL:
            package.drop_rel(r_id)
    for part in package.iter_parts():
        if str(part.partname) == "/docProps/app.xml":  # lists the source deck's slide titles
            part._blob = APP_XML

    target = OUT / "TUM_template.pptx"
    prs.save(target)
    print("wrote", target)


if __name__ == "__main__":
    main(sys.argv[1])
