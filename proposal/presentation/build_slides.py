"""Builds the proposal presentation on the TUM template.

    uv run --no-project --with python-pptx python proposal/presentation/build_slides.py

The content follows proposal/main.tex. Each slide is one function, listed in build() at the bottom,
so a slide can be changed, moved or added (for example preliminary results of E0) on its own.
Run extract_template.py once before, and make_slide_figures.py after a change to the figures.
"""

from __future__ import annotations

import copy
import uuid
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE_DASH_STYLE
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE, PP_PLACEHOLDER
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "template" / "TUM_template.pptx"
TOWER = HERE / "template" / "tum_glockenturm.jpg"
FIGURES = HERE / "figures"
PRESELECTION = HERE.parent.parent / "E0" / "plots" / "api_selection.png"  # the E0 pre-selection plots
PRESELECTION_LOCAL = HERE.parent.parent / "E0" / "plots" / "local_selection.png"
OUT = HERE / "Kogler_Proposal_Presentation.pptx"

AUTHOR = "Leon Kogler"
TITLE = "Using Fast and Slow VLMs to Solve Simulated 3D Real-Time Tasks"
PLACE_DATE = "Munich, December 2026"
FOOTER = f"{AUTHOR} (TUM) | Proposal Presentation | Masterpraktikum Building Autonomous Agents"

# colours of the template's TUM theme
BLUE = "0065BD"
DARK_BLUE = "005293"
NAVY = "003359"
ORANGE = "E37222"
GREEN = "A2AD00"
INK = "1A1A1A"
GRAY = "66707B"
CARD = "F5F8FB"
BORDER = "D7E2EC"
PALE = "E8F1FA"
WHITE = "FFFFFF"

# geometry in inches; the slide is 10 x 5.625 and the template's content column is 9.3 wide
LEFT = 0.35
WIDTH = 9.3
RIGHT = LEFT + WIDTH
TOP = 1.9  # first content row below a subtitle

LAYOUT_TITLE = "slideLayout1"  # "Start" on the title master
LAYOUT_CONTENT = "slideLayout5"  # "Inhalt" on the content master
LAYOUT_PLAIN = "slideLayout4"  # "Start" on the content master (logo, no footer), for dividers

PART1 = ("PART 1", "Problem and Research Questions")
PART2 = ("PART 2", "Benchmark and Agent")
PART3 = ("PART 3", "Experiments and Plan")
BACKUP = ("APPENDIX", "Backup")

SECTIONS_EXT = "{521415D9-36F7-43E2-AB2F-B90AF26B5E84}"
P14 = "http://schemas.microsoft.com/office/powerpoint/2010/main"
NBSP = " "

ALIGN = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}
ANCHOR = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}


def I(inches: float) -> Emu:  # noqa: E743 - reads like a unit
    return Emu(round(inches * 914400))


# ----------------------------------------------------------------------------------- text and shapes


def _as_runs(spec):
    if isinstance(spec, str):
        return [(spec, {})]
    if isinstance(spec, tuple):
        return [spec]
    return [(run, {}) if isinstance(run, str) else run for run in spec]


def _bullet(paragraph, on: bool, color: str) -> None:
    properties = paragraph._p.get_or_add_pPr()
    for tag in ("a:buClr", "a:buSzPct", "a:buFont", "a:buNone", "a:buChar", "a:buAutoNum"):
        for old in properties.findall(qn(tag)):
            properties.remove(old)
    if not on:
        properties.set("marL", "0")
        properties.set("indent", "0")
        etree.SubElement(properties, qn("a:buNone"))
        return
    indent = I(0.15)
    properties.set("marL", str(indent))
    properties.set("indent", str(-indent))
    bullet_colour = etree.SubElement(properties, qn("a:buClr"))
    etree.SubElement(bullet_colour, qn("a:srgbClr"), val=color)
    etree.SubElement(properties, qn("a:buFont"), typeface="Arial")
    etree.SubElement(properties, qn("a:buChar"), char="•")


def fill(frame, paragraphs, **style) -> None:
    """Writes paragraphs into a text frame.

    A paragraph is a string, a list of runs, or a dict with "runs" plus paragraph options; a run is
    a string or a (text, options) tuple. Options: size, color, bold, italic, font, align, line,
    before, after, bullet, bullet_color.
    """
    base = dict(size=12, color=INK, bold=False, italic=False, font="Arial", align="l", line=1.0, before=0.0,
                after=0.0, bullet=False)
    base.update(style)
    if isinstance(paragraphs, (str, tuple)):
        paragraphs = [paragraphs]
    for number, item in enumerate(paragraphs):
        options = dict(base)
        if isinstance(item, dict):
            options.update({key: value for key, value in item.items() if key != "runs"})
            runs = _as_runs(item["runs"])
        else:
            runs = _as_runs(item)
        paragraph = frame.paragraphs[0] if number == 0 else frame.add_paragraph()
        paragraph.alignment = ALIGN[options["align"]]
        paragraph.line_spacing = options["line"]
        paragraph.space_before = Pt(options["before"])
        paragraph.space_after = Pt(options["after"])
        _bullet(paragraph, options["bullet"], options.get("bullet_color", BLUE))
        for text, own in runs:
            look = {**options, **own}
            run = paragraph.add_run()
            run.text = text
            font = run.font
            font.name = look["font"]
            font.size = Pt(look["size"])
            font.bold = look["bold"]
            font.italic = look["italic"]
            font.color.rgb = RGBColor.from_string(look["color"])


def tb(slide, x, y, w, h, paragraphs, *, anchor="t", name=None, **style):
    """A text box without inner padding, so its text lines up with shapes at the same x."""
    box = slide.shapes.add_textbox(I(x), I(y), I(w), I(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = ANCHOR[anchor]
    fill(frame, paragraphs, **style)
    if name:
        box.name = name
    return box


def rect(slide, x, y, w, h, *, fill_color=None, line=None, line_width=0.75, dash=False,
         shape=MSO_SHAPE.RECTANGLE, name=None):
    item = slide.shapes.add_shape(shape, I(x), I(y), I(w), I(h))
    if fill_color:
        item.fill.solid()
        item.fill.fore_color.rgb = RGBColor.from_string(fill_color)
    else:
        item.fill.background()
    if line:
        item.line.color.rgb = RGBColor.from_string(line)
        item.line.width = Pt(line_width)
        if dash:
            item.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    else:
        item.line.fill.background()
    item.shadow.inherit = False
    if name:
        item.name = name
    return item


def label(shape, paragraphs, *, anchor="m", margin=0.06, **style) -> None:
    """Text inside a shape."""
    frame = shape.text_frame
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = I(margin)
    frame.margin_top = frame.margin_bottom = I(margin * 0.5)
    frame.vertical_anchor = ANCHOR[anchor]
    fill(frame, paragraphs, **style)


def arrow(slide, x1, y1, x2, y2, *, color=INK, width=1.0, dash=False, head=True, name=None):
    connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, I(x1), I(y1), I(x2), I(y2))
    connector.line.color.rgb = RGBColor.from_string(color)
    connector.line.width = Pt(width)
    if dash:
        connector.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    if head:
        line = connector.line._get_or_add_ln()
        etree.SubElement(line, qn("a:tailEnd"), type="triangle", w="med", len="med")
    if name:
        connector.name = name
    return connector


def card(slide, x, y, w, h, name=None):
    return rect(slide, x, y, w, h, fill_color=CARD, line=BORDER, name=name)


def number_circle(slide, x, y, size, number: str, *, color=BLUE, font_size=14, name=None):
    circle = rect(slide, x, y, size, size, fill_color=color, shape=MSO_SHAPE.OVAL, name=name)
    label(circle, number, size=font_size, bold=True, color=WHITE, align="c", margin=0)
    return circle


def table(slide, x, y, widths, header, rows, *, size=9.5, header_size=10, row_height=0.3, name=None):
    frame = slide.shapes.add_table(len(rows) + 1, len(widths), I(x), I(y), I(sum(widths)),
                                   I(row_height * (len(rows) + 1)))
    if name:
        frame.name = name
    grid = frame.table
    grid.first_row = True
    grid.horz_banding = False
    for column, width in enumerate(widths):
        grid.columns[column].width = I(width)
    for row in range(len(rows) + 1):
        grid.rows[row].height = I(row_height)
    for row, values in enumerate([header, *rows]):
        for column, value in enumerate(values):
            cell = grid.cell(row, column)
            cell.fill.solid()
            cell.fill.fore_color.rgb = RGBColor.from_string(BLUE if row == 0 else (CARD if row % 2 else WHITE))
            cell.margin_left = cell.margin_right = I(0.08)
            cell.margin_top = cell.margin_bottom = I(0.045)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.text_frame.word_wrap = True
            if row == 0:
                fill(cell.text_frame, value, size=header_size, bold=True, color=WHITE)
            else:
                fill(cell.text_frame, value, size=size, bold=column == 0, line=1.05)
            _cell_border(cell)
    return frame


def _cell_border(cell, color=BORDER, width=0.75) -> None:
    properties = cell._tc.get_or_add_tcPr()
    tags = ("a:lnL", "a:lnR", "a:lnT", "a:lnB")
    for tag in tags:
        for old in properties.findall(qn(tag)):
            properties.remove(old)
    for index, tag in enumerate(tags):  # borders come before the cell fill
        line = etree.Element(qn(tag), w=str(Pt(width)), cap="flat", cmpd="sng", algn="ctr")
        solid = etree.SubElement(line, qn("a:solidFill"))
        etree.SubElement(solid, qn("a:srgbClr"), val=color)
        etree.SubElement(line, qn("a:prstDash"), val="solid")
        properties.insert(index, line)


# ----------------------------------------------------------------------------------- the deck


class Deck:
    def __init__(self) -> None:
        self.prs = Presentation(TEMPLATE)
        self.sections: list[tuple[str, list[int]]] = []

    def layout(self, name: str):
        for master in self.prs.slide_masters:
            for layout in master.slide_layouts:
                if str(layout.part.partname) == f"/ppt/slideLayouts/{name}.xml":
                    return layout
        raise KeyError(name)

    def section(self, name: str) -> None:
        self.sections.append((name, []))

    def slide(self, layout_name: str, *, kicker=None, title=None, subtitle=None, notes=None, footer=True,
              keep_body=False):
        slide = self.prs.slides.add_slide(self.layout(layout_name))
        for holder in list(slide.placeholders):
            kind = holder.placeholder_format.type
            is_title = kind in (PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE)
            if (is_title and title is not None) or (not is_title and keep_body):
                continue
            holder._element.getparent().remove(holder._element)
        if title is not None:
            slide.shapes.title.text_frame.text = title
        if kicker:
            tb(slide, LEFT, 0.5, 7.5, 0.18,
               [[(kicker[0] + "   ", {"bold": True, "color": BLUE}), (kicker[1], {"color": GRAY})]],
               size=10.5, name="Kicker")
        if subtitle:
            tb(slide, LEFT, 1.52, WIDTH, 0.25, subtitle, size=12.5, italic=True, color=GRAY, name="Subtitle")
        if footer:
            self._footer(slide)
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        self.sections[-1][1].append(slide.slide_id)
        return slide

    def _footer(self, slide) -> None:
        """Copies the layout's footer and slide-number placeholders onto the slide."""
        tree = slide.shapes._spTree
        next_id = max(int(node.get("id")) for node in tree.iter(qn("p:cNvPr"))) + 1
        for holder in slide.slide_layout.placeholders:
            kind = holder.placeholder_format.type
            if kind not in (PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER):
                continue
            element = copy.deepcopy(holder._element)
            element.find(f".//{qn('p:cNvPr')}").set("id", str(next_id))
            next_id += 1
            shape_properties = element.find(qn("p:spPr"))
            for child in list(shape_properties):
                shape_properties.remove(child)
            body = element.find(qn("p:txBody"))
            for tag in ("a:bodyPr", "a:lstStyle"):
                node = body.find(qn(tag))
                for child in list(node):
                    node.remove(child)
                node.attrib.clear()
            if kind == PP_PLACEHOLDER.FOOTER:
                for paragraph in body.findall(qn("a:p")):
                    body.remove(paragraph)
                paragraph = etree.SubElement(body, qn("a:p"))
                run = etree.SubElement(paragraph, qn("a:r"))
                etree.SubElement(run, qn("a:rPr"), lang="en-US", dirty="0")
                etree.SubElement(run, qn("a:t")).text = FOOTER
            else:
                for text in body.iter(qn("a:t")):
                    text.text = str(len(self.prs.slides))
            tree.append(element)

    def finish(self) -> None:
        # default footer of every master and layout, for slides added later in PowerPoint
        for master in self.prs.slide_masters:
            holders = list(master.placeholders)
            for layout in master.slide_layouts:
                holders.extend(layout.placeholders)
            for holder in holders:
                if holder.placeholder_format.type == PP_PLACEHOLDER.FOOTER:
                    runs = holder.text_frame.paragraphs[0].runs
                    if runs:
                        runs[0].text = FOOTER
                        for run in runs[1:]:
                            run._r.getparent().remove(run._r)
        self._write_sections()
        core = self.prs.core_properties
        core.title = TITLE
        core.subject = "Proposal presentation"
        core.author = AUTHOR
        core.last_modified_by = AUTHOR
        core.revision = 1
        now = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
        core.created = now
        core.modified = now
        printed = core._element.find(qn("cp:lastPrinted"))
        if printed is not None:
            core._element.remove(printed)
        self.prs.save(OUT)
        print("wrote", OUT, f"({len(self.prs.slides)} slides)")

    def _write_sections(self) -> None:
        root = self.prs.part._element
        ext_list = root.find(qn("p:extLst"))
        if ext_list is None:
            ext_list = etree.SubElement(root, qn("p:extLst"))
        for ext in ext_list.findall(qn("p:ext")):
            if ext.get("uri") == SECTIONS_EXT:
                ext_list.remove(ext)
        ext = etree.Element(qn("p:ext"), uri=SECTIONS_EXT)
        section_list = etree.SubElement(ext, f"{{{P14}}}sectionLst", nsmap={"p14": P14})
        for name, slide_ids in self.sections:
            section = etree.SubElement(section_list, f"{{{P14}}}section", name=name,
                                       id="{" + str(uuid.uuid4()).upper() + "}")
            ids = etree.SubElement(section, f"{{{P14}}}sldIdLst")
            for slide_id in slide_ids:
                etree.SubElement(ids, f"{{{P14}}}sldId", id=str(slide_id))
        ext_list.insert(0, ext)


# ----------------------------------------------------------------------------------- slides


def s_title(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_TITLE, title=TITLE, footer=False, keep_body=True, notes=(
        "Hello, I am Leon. My Masterpraktikum asks how vision-language models can act in a 3D world that "
        "keeps running while they think. I first show why this is a problem, then the benchmark and the "
        "agent we propose, and finally the experiments and the timeline."))
    tree = slide.shapes._spTree
    tower = slide.shapes.add_picture(str(TOWER), Emu(4975215), Emu(1476375), Emu(3819542), Emu(3333750))
    tower.name = "TUM bell tower"
    tree.remove(tower._element)
    tree.insert(2, tower._element)  # behind the text, as in the template
    title = slide.shapes.title
    title.left, title.top, title.width, title.height = Emu(319090), Emu(736270), Emu(8508999), Emu(619111)
    tb(slide, LEFT, 0.507, 6.0, 0.18, "PROPOSAL PRESENTATION | MASTERPRAKTIKUM", size=10.5, bold=True,
       color=BLUE, name="Kicker")
    # leaves room for a second title line in case PowerPoint wraps the title
    tb(slide, LEFT, 1.75, 4.9, 0.3, "A real-time 3D benchmark and a fast + slow VLM agent", size=14, italic=True,
       color=DARK_BLUE, name="Subtitle")
    body = next(holder for holder in slide.placeholders if holder.placeholder_format.idx == 10)
    body.left, body.top, body.width, body.height = I(LEFT), I(3.28), I(4.9), I(1.85)
    lines = [
        "Technical University of Munich",
        "TUM School of Computation, Information and Technology",
        "Chair of Robotics, Artificial Intelligence and Real-time Systems",
        "Masterpraktikum Building Autonomous Agents (IN2106 / IN40009)",
        "Topic Advisor: Habtom K. Gidey",
        PLACE_DATE,
    ]
    frame = body.text_frame
    frame.paragraphs[0].text = ""
    fill(frame, [[(AUTHOR, {"bold": True, "size": 12.5})], *lines], size=11, line=1.5)


def s_agenda(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, title="Agenda", notes=(
        "Three parts: the problem and our research questions, then the benchmark and the agent, and "
        "finally the experiments and the plan until March."))
    items = [
        ("Problem and Research Questions", "Why a running clock breaks strong VLMs, the gap, RQ1–RQ4"),
        ("Benchmark and Agent", "Use case, requirements, task categories, interaction modes, dual-system agent"),
        ("Experiments and Plan", "E0–E3, model selection and first E0 results, metrics, timeline"),
    ]
    for index, (heading, detail) in enumerate(items):
        y = 1.75 + index * 1.0
        number_circle(slide, LEFT, y, 0.7, str(index + 1), font_size=16, name=f"Agenda number {index + 1}")
        tb(slide, 1.25, y + 0.02, 8.2, 0.26, heading, size=15, bold=True, name=f"Agenda item {index + 1}")
        tb(slide, 1.25, y + 0.42, 8.2, 0.2, detail, size=11, color=GRAY, name=f"Agenda detail {index + 1}")


def s_motivation(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART1, title="Motivation",
                       subtitle="Strong VLMs reason well as long as the world waits for them", notes=(
        "VLMs increasingly act from pixels, also where time matters: video games and simulated 3D worlds. "
        "Under a live clock, strong models fail for a new reason. In the benchmark of Pan et al. the strongest "
        "reasoning model beats a much faster one while the games are paused, but scores 1.51 against 13.51 "
        "points once they keep running, because it needs about 19 seconds per answer instead of 0.5. On "
        "Realtime-Bench, Claude Opus 5 solves 70 percent of the tasks with a paused clock and 14 percent with "
        "a wall clock. In RT-Safe, letting the world run during inference multiplies collisions by 12.3.\n\n"
        "The reason: the world advances in ticks whether or not the agent is ready. An agent that needs ℓ "
        "seconds acts on an observation that is at least ℓ seconds old, and more reasoning raises ℓ. So no "
        "single model is both capable and fast."))
    stats = [
        ("1.51 vs 13.51", "points for the strongest reasoning model (≈ 19 s per answer) against a much "
                           "faster one (≈ 0.5 s) once the games keep running", "Pan et al., 2026"),
        (f"70{NBSP}% → 14{NBSP}%", "of the tasks solved by Claude Opus 5, with a paused clock and with a wall "
                                   "clock", "Realtime-Bench, Tang et al., 2026"),
        (f"×{NBSP}12.3", "collisions when the world keeps running while the model thinks",
         "RT-Safe, Xu et al., 2026"),
    ]
    gap = 0.2
    width = (WIDTH - 2 * gap) / 3
    height = 1.72
    for index, (big, text, source) in enumerate(stats):
        x = LEFT + index * (width + gap)
        card(slide, x, TOP, width, height, name=f"Evidence {index + 1}")
        tb(slide, x + 0.2, TOP + 0.14, width - 0.4, 0.42, big, size=24, bold=True, color=BLUE)
        tb(slide, x + 0.2, TOP + 0.64, width - 0.4, 0.76, text, size=10.5, line=1.05)
        tb(slide, x + 0.2, TOP + height - 0.27, width - 0.4, 0.17, source, size=9, italic=True, color=GRAY)

    y = TOP + height + 0.26
    tb(slide, LEFT, y, 5.0, 0.22, "Problem", size=12, bold=True, color=BLUE, name="Problem heading")
    tb(slide, LEFT, y + 0.27, 5.0, 0.95,
       [["The world advances in fixed ticks whether or not the agent is ready. An agent that needs ℓ seconds "
         "per decision acts on an observation at least ℓ seconds old. More reasoning improves the decision "
         "but raises ℓ: ", ("no single model is both capable and fast.", {"bold": True})]],
       size=11, line=1.1, name="Problem text")

    # the latency picture: frame taken at t, action applied at t + l, the world ticks on meanwhile
    start, stop, axis_y = 6.25, 8.75, y + 0.95
    tb(slide, start - 0.6, y, 1.2, 0.16, "frame taken", size=9, color=GRAY, align="c")
    tb(slide, stop - 0.6, y, 1.2, 0.16, "action applied", size=9, color=GRAY, align="c")
    for x, color in ((start, INK), (stop, ORANGE)):
        marker = rect(slide, x - 0.08, y + 0.2, 0.16, 0.13, fill_color=color, shape=MSO_SHAPE.ISOSCELES_TRIANGLE)
        marker.rotation = 180
        arrow(slide, x, y + 0.66, x, axis_y, color=GRAY, width=0.75, dash=True, head=False)
    thinking = rect(slide, start, y + 0.38, stop - start, 0.28, fill_color=BLUE, name="Model thinks")
    label(thinking, "model thinks for ℓ seconds", size=10, bold=True, color=WHITE, align="c")
    arrow(slide, 5.75, axis_y, 9.6, axis_y, color=GRAY, width=1.0, name="World time")
    tick = 5.85
    while tick < 9.5:
        arrow(slide, tick, axis_y - 0.04, tick, axis_y + 0.04, color=GRAY, width=0.75, head=False)
        tick += 0.2
    tb(slide, start - 0.3, axis_y + 0.06, 0.6, 0.16, "t", size=9, italic=True, color=GRAY, align="c")
    tb(slide, stop - 0.35, axis_y + 0.06, 0.7, 0.16, "t + ℓ", size=9, italic=True, color=GRAY, align="c")
    tb(slide, 9.05, axis_y + 0.06, 0.6, 0.16, "world ticks", size=9, color=GRAY, align="r")


def s_gap(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART1, title="Related Work and Gap",
                       subtitle="Real-time benchmarks and fast + slow agents exist, but four gaps remain", notes=(
        "Several benchmarks already have a real-time protocol: VideoGameBench, RT-Safe, Pan et al., "
        "OmniGameArena, and a real-time variant of GameWorld. The closest is Realtime-Bench: 50 tasks under a "
        "wall clock, but in 2D, with a sequential loop and without a fast and slow agent.\n\n"
        "Four gaps. First, most tasks reward timing more than planning. Second, each benchmark fixes one "
        "sequential loop; in GameWorld the agent can neither look nor act while the model thinks. Riemer et "
        "al. proposed staggered asynchronous inference, but only for reinforcement-learning policies. Third, "
        "headline numbers come from one to three runs per task, mostly without confidence intervals. Fourth, "
        "AgileThinker runs a reactive and a planning model on text games, The Latent Bridge needs a trained "
        "bridge and reads game state as text, and in Pan et al. a slow teacher helps only between attempts. "
        "Nobody pairs a slow and a fast VLM without training, from pixels, and nobody compares when the slow "
        "model should be called."))
    band = rect(slide, LEFT, TOP - 0.05, WIDTH, 0.6, fill_color=PALE, name="Closest work")
    label(band, [
        [("Closest work: ", {"bold": True, "color": BLUE}),
         "Realtime-Bench (Tang et al., 2026), 30 web and 20 game tasks played from screenshots under a wall "
         "clock, but in 2D, with one sequential loop and without a fast + slow agent."],
        {"runs": "Further real-time protocols: VideoGameBench, RT-Safe, Pan et al., OmniGameArena, GameWorld",
         "size": 9.5, "color": GRAY, "before": 2},
    ], size=10.5, anchor="m", margin=0.14)
    gaps = [
        ("Timing over planning", "Most tasks reward timing more than planning, so failures of speed and "
                                 "failures of planning cannot be told apart."),
        ("One fixed loop", "Each benchmark fixes one sequential loop: in GameWorld the agent can neither look "
                           "nor act while the model thinks. Staggered inference exists only for RL (Riemer et al.)."),
        ("Few runs, no intervals", "Headline numbers come from one to three runs per task, mostly without "
                                   "confidence intervals."),
        ("No training-free fast + slow VLMs", "AgileThinker plays text games, The Latent Bridge needs a trained "
                                              "bridge. None pairs two VLMs from pixels without training, or asks "
                                              "when to call the slow model."),
    ]
    gap_x, gap_y = 0.2, 0.14
    width = (WIDTH - gap_x) / 2
    height = 1.2
    for index, (heading, text) in enumerate(gaps):
        x = LEFT + (index % 2) * (width + gap_x)
        y = TOP + 0.72 + (index // 2) * (height + gap_y)
        card(slide, x, y, width, height, name=f"Gap {index + 1}")
        number_circle(slide, x + 0.15, y + 0.15, 0.3, str(index + 1), font_size=11)
        tb(slide, x + 0.6, y + 0.16, width - 0.75, 0.25, heading, size=12, bold=True)
        tb(slide, x + 0.6, y + 0.46, width - 0.75, 0.7, text, size=11, line=1.05)


def s_questions(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART1, title="Research Questions", notes=(
        "RQ1: we expect the fast model to manage reflex tasks and fail planning tasks, the slow model the "
        "reverse, and neither to manage the combined tasks. A model that solves a planning task should lose "
        "success on the combined task in the same world, which shows what speed costs.\n"
        "RQ2: we expect the sequential loop to be worst, and staggered inference to beat asynchronous "
        "inference at a higher cost.\n"
        "RQ3: each part runs in its best interaction mode from RQ2.\n"
        "RQ4: we expect calls on request to need fewer slow calls at a similar success rate."))
    questions = [
        ("RQ1", "Benchmark", "Can a first-person benchmark with a live clock separate failures of planning from "
                             "failures of speed, and how do the fast and the slow VLM perform across the three "
                             "task categories?", "E1"),
        ("RQ2", "Interaction", "How should a VLM interleave perceiving, thinking and acting: sequentially, "
                               "asynchronously, or with staggered asynchronous inference?", "E2"),
        ("RQ3", "Agent", "Does the dual-system agent beat both of its parts on the combined tasks, and does it "
                         "keep up with the better part on reflex and planning tasks?", "E3"),
        ("RQ4", "Trigger", "When should the slow model be called: continuously, or when the fast model asks "
                           "for help?", "E3"),
    ]
    for index, (code, topic, text, experiment) in enumerate(questions):
        y = 1.68 + index * 0.86
        box = rect(slide, LEFT, y, 1.05, 0.74, fill_color=BLUE, name=f"{code} label")
        label(box, [{"runs": code, "size": 15, "bold": True}, {"runs": topic, "size": 9}], color=WHITE,
              align="c", margin=0.02)
        tb(slide, 1.58, y, 6.95, 0.74, text, size=12, line=1.05, anchor="m", name=f"{code} text")
        tb(slide, 8.75, y + 0.12, 0.9, 0.16, "answered in", size=8.5, color=GRAY, align="c")
        tb(slide, 8.75, y + 0.3, 0.9, 0.3, experiment, size=15, bold=True, color=BLUE, align="c",
           name=f"{code} experiment")


def s_requirements(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART2, title="Use Case and Requirements",
                       subtitle="A VLM agent controls a character in a first-person 3D world that does not pause "
                                "while the agent thinks", notes=(
        "The use case: a VLM agent controls a character in a 3D world that keeps running. It sees the world in "
        "first person and gets its task in one or two sentences. Some tasks need fast reactions, others need "
        "finding out how the world works and planning several steps, and the hardest need both.\n\n"
        "Assumptions: only frames and the task sentence as input, never the world state; models are used as "
        "they are; everything runs on one laptop plus paid APIs; at most 50 euros in total; the tasks are "
        "built with three.js in the browser.\n\n"
        "The eight requirements make the benchmark fair and reproducible. R2 matters most for validity: every "
        "task must be solvable by a human and a scripted solver, and not by a random agent."))
    tb(slide, LEFT, TOP, WIDTH, 0.62, [
        [("Assumptions   ", {"bold": True, "color": BLUE}),
         "only rendered frames and a short task sentence as input · models used as they are, no training · one "
         "laptop (Apple M4, 16 GB) plus paid APIs · at most 50 € for all experiments"],
        {"runs": [("Non-goals   ", {"bold": True, "color": BLUE}),
                  "training or fine-tuning · other camera perspectives · several agents · photorealism · a "
                  "public leaderboard"], "before": 4},
    ], size=10.5, line=1.1, name="Assumptions and non-goals")
    requirements = [
        ("Tasks", "at least five per category; each combined task reuses a planning world"),
        ("Solvability", "solvable in time by a human and a scripted solver, not by a random agent"),
        ("Live clock", "the world runs at a fixed 60 Hz and never waits for the agent"),
        ("Open interaction", "inputs at any tick, also while a model call is still pending"),
        ("Seeds", "task details come from a seed; same seed and inputs give the same episode"),
        ("Fixed interface", "all agents get the same observations and use the same action format"),
        ("Log", "every frame, action and model call is logged with its tick; metrics come from the log"),
        ("Model selection", "fast and slow model from a latency–quality Pareto front, by fixed rules"),
    ]
    gap_x, gap_y = 0.17, 0.13
    width = (WIDTH - 3 * gap_x) / 4
    height = 1.1
    for index, (name, text) in enumerate(requirements):
        x = LEFT + (index % 4) * (width + gap_x)
        y = 2.78 + (index // 4) * (height + gap_y)
        card(slide, x, y, width, height, name=f"R{index + 1}")
        tb(slide, x + 0.14, y + 0.12, width - 0.28, height - 0.2, [
            [(f"R{index + 1}  ", {"color": BLUE}), name],
            {"runs": text, "size": 10, "bold": False, "before": 3, "line": 1.05},
        ], size=11, bold=True)


def s_tasks(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART2, title="Benchmark Tasks",
                       subtitle="Three categories, all in first person; the agent is told only its task and "
                                "controls, in a sentence or two", notes=(
        "Three task categories. Reflex tasks need timing and nothing has to be discovered. Planning tasks "
        "need finding out which object does what and then several dependent steps. Combined tasks are the "
        "same worlds, but the world moves on: doors lock again, patrols cross the route, orders expire.\n\n"
        "The key design choice: a combined task reuses the world of a planning task and only adds time "
        "pressure. So the drop in success between the two shows what speed costs, which is how RQ1 separates "
        "planning failures from speed failures. The examples are candidates; the final tasks are built and "
        "piloted in the coming weeks."))
    categories = [
        ("Reflex", ORANGE, "timing; nothing to discover",
         ["dodge objects that roll down a corridor", "pass a gate that opens only briefly"]),
        ("Planning", BLUE, "find out which object does what, then several dependent steps",
         ["find out which token opens which door, then reach the exit",
          "find out which machine turns which items into the one requested"]),
        ("Combined", NAVY, "the same, in a moving world",
         ["the planning worlds, but doors lock again and patrols cross the route",
          "orders expire while machines run"]),
    ]
    gaps = (0.22, 0.5)
    width = (WIDTH - sum(gaps)) / 3
    height = 2.32
    x = LEFT
    for index, (name, color, demands, examples) in enumerate(categories):
        card(slide, x, TOP, width, height, name=f"{name} card")
        head = rect(slide, x, TOP, width, 0.4, fill_color=color, name=f"{name} header")
        label(head, name, size=13, bold=True, color=WHITE, margin=0.15)
        tb(slide, x + 0.15, TOP + 0.52, width - 0.3, height - 0.6, [
            {"runs": "DEMANDS", "size": 8.5, "bold": True, "color": GRAY},
            {"runs": demands, "size": 12, "after": 9, "line": 1.05},
            {"runs": "CANDIDATE EXAMPLES", "size": 8.5, "bold": True, "color": GRAY, "after": 2},
            *({"runs": example, "bullet": True, "bullet_color": color, "after": 4, "line": 1.05}
              for example in examples),
        ], size=11)
        x += width + (gaps[index] if index < 2 else 0)
    middle = TOP + height / 2
    planning_right = LEFT + 2 * width + gaps[0]
    arrow(slide, planning_right + 0.06, middle, planning_right + gaps[1] - 0.06, middle, color=NAVY, width=1.5,
          name="Same world, more pressure")
    tb(slide, planning_right, middle - 0.42, gaps[1], 0.36, ["same", "world"], size=8, color=GRAY, align="c")
    tb(slide, planning_right, middle + 0.08, gaps[1], 0.36, ["+ time", "pressure"], size=8, color=GRAY,
       align="c")
    band = rect(slide, LEFT, TOP + height + 0.17, WIDTH, 0.72, fill_color=PALE, name="Why combined tasks")
    label(band, [
        [("Why combined tasks: ", {"bold": True, "color": BLUE}),
         "they reuse the worlds of the planning tasks and only add time pressure, so the drop in success "
         "between the two shows what speed costs (RQ1)."],
        {"runs": "Task details come from a seed, so solutions cannot be memorised · fixed time limit per task · "
                 "after a death the agent restarts while the clock keeps running",
         "size": 9.5, "color": GRAY, "before": 3},
    ], size=10.5, margin=0.14)


def s_modes(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART2, title="Interaction Modes",
                       subtitle="Who may look and act when: two ways around the latency trade-off", notes=(
        "Two ways around the trade-off between quality and speed.\n\n"
        "First, one model can change when it looks, thinks and acts. Sequential: take a frame, think, then "
        "execute; the agent is blind while it thinks. Asynchronous: the last actions keep running while the "
        "next call already starts on the newest frame. Staggered asynchronous inference, from Riemer et al.: "
        "several calls of the same model are in flight, started at offsets, so a new action arrives more "
        "often. E2 compares these three modes for the same model on the same tasks.\n\n"
        "Second, a slow and a fast model work together, following dual-process theory: the fast model keeps "
        "acting, and the slow model sets its subgoals. That is the agent of E3."))
    figure = slide.shapes.add_picture(str(FIGURES / "schedule.png"), I(LEFT), I(TOP), width=I(5.8))
    figure.name = "Interaction modes figure"
    x = 6.45
    tb(slide, x, TOP, RIGHT - x, 3.25, [
        [("One model, different timing ", {"bold": True}), ("(a–c)", {"color": GRAY})],
        {"runs": [("Sequential: ", {"bold": True}), "look, think, then act; blind while thinking"],
         "bullet": True, "size": 10.5, "before": 4},
        {"runs": [("Asynchronous: ", {"bold": True}), "the last actions keep running while the next call starts "
                  "on the newest frame"], "bullet": True, "size": 10.5, "before": 3},
        {"runs": [("Staggered: ", {"bold": True}), "several calls of one model in flight, started at offsets "
                  "(Riemer et al., 2025)"], "bullet": True, "size": 10.5, "before": 3},
        {"runs": "compared in E2 → RQ2", "size": 9.5, "italic": True, "color": BLUE, "before": 4},
        {"runs": [("A fast and a slow model ", {"bold": True}), ("(d)", {"color": GRAY})], "before": 14},
        {"runs": "the small fast model keeps acting", "bullet": True, "size": 10.5, "before": 4},
        {"runs": "the slow model sets its subgoals, as in dual-process theory (Kahneman, 2011)",
         "bullet": True, "size": 10.5, "before": 3},
        {"runs": "studied in E3 → RQ3, RQ4", "size": 9.5, "italic": True, "color": BLUE, "before": 4},
    ], size=11.5, line=1.05, name="Mode notes")


def s_agent(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART2, title="Dual-System Agent",
                       subtitle="Concurrent workers on one shared log; the slow worker steers the fast one "
                                "through a subgoal", notes=(
        "The agent is a set of concurrent workers that all write to one shared log. The fast worker, a small "
        "VLM, turns its three most recent frames and the current subgoal into a short list of actions and a "
        "help flag. The executor, plain code, turns that list into key events at exact ticks. The slow worker, "
        "a larger VLM behind an API, reads the fast worker's frames since its last call, the subgoal and its "
        "own memory, and writes a new subgoal and memory. The trigger, also code, decides when the slow "
        "worker is called: continuously, or when the fast worker raises its help flag.\n\n"
        "An action list looks like: turn 30 degrees left, hold w for 400 ms, w plus space for 200 ms, wait "
        "300 ms. A newer list replaces the rest of a running one. A single-model agent is the same harness "
        "with one model worker and the executor. The hidden evaluator computes all metrics from the world "
        "state and the log."))

    def node(x, y, w, h, heading, detail, *, edge=GRAY, edge_width=1.0, dash=False, size=11):
        box = rect(slide, x, y, w, h, fill_color=WHITE, line=edge, line_width=edge_width, dash=dash,
                   shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=heading)
        box.adjustments[0] = 0.08
        label(box, [{"runs": heading, "bold": True, "size": size},
                    {"runs": detail, "size": 9.5, "color": GRAY, "before": 1}], align="c", margin=0.06)
        return box

    def note(x, y, w, text, align="l"):
        tb(slide, x, y, w, 0.15, text, size=8.5, color=GRAY, align=align)

    node(LEFT, 1.9, 1.85, 1.45, "3D world", "browser, fixed 60 Hz, never waits; seeded task details")
    node(LEFT, 3.62, 1.85, 0.72, "Hidden evaluator", "metrics from state and log", size=10.5)
    container = rect(slide, 2.7, 1.9, RIGHT - 2.7, 2.55, line=GRAY, line_width=1.0, dash=True,
                     name="Agent: concurrent workers")
    container.shadow.inherit = False
    tb(slide, 2.84, 1.96, 3.0, 0.18, "Agent: concurrent workers", size=10, bold=True)
    node(5.35, 2.2, 4.15, 0.62, "Fast worker: small VLM", "newest 3 frames + subgoal → action list, help flag",
         edge=ORANGE, edge_width=1.75)
    node(2.95, 2.8, 1.65, 0.52, "Executor", "actions → key events at ticks", dash=True, size=10.5)
    node(5.35, 3.04, 1.95, 0.48, "Subgoal", "set by the slow worker", dash=True, size=10.5)
    node(7.55, 3.04, 1.95, 0.48, "Trigger", "continuous or help request", dash=True, size=10.5)
    node(5.35, 3.74, 4.15, 0.62, "Slow worker: larger VLM (API)",
         "frames since its last call + subgoal + memory → new subgoal, memory", edge=BLUE, edge_width=1.75)
    log = rect(slide, LEFT, 4.62, WIDTH, 0.46, fill_color=CARD, line=GRAY, line_width=1.0,
               shape=MSO_SHAPE.ROUNDED_RECTANGLE, name="Shared log")
    log.adjustments[0] = 0.12
    label(log, [[("Shared log, stamped in ticks:  ", {"bold": True, "color": INK}),
                 "frames used, prompts, outputs, tokens, cost, subgoals, memory, trigger events, inputs, world "
                 "state"]], size=9.5, color=GRAY, align="c")

    arrow(slide, 2.2, 2.45, 5.35, 2.45)
    note(3.0, 2.27, 1.6, "recent frames", align="c")
    arrow(slide, 2.2, 3.3, 5.35, 3.98)
    note(3.55, 3.66, 0.8, "frames")
    arrow(slide, 2.95, 3.08, 2.2, 2.9)
    note(2.27, 2.68, 0.6, "inputs")
    arrow(slide, 5.35, 2.7, 4.6, 2.92)
    note(4.68, 3.0, 0.65, "actions")
    arrow(slide, 6.3, 3.04, 6.3, 2.82)
    note(6.38, 2.855, 0.5, "read")
    arrow(slide, 6.3, 3.74, 6.3, 3.52)
    note(6.38, 3.555, 0.5, "write")
    arrow(slide, 8.5, 2.82, 8.5, 3.04, dash=True)
    note(8.58, 2.855, 0.5, "help")
    arrow(slide, 8.5, 3.52, 8.5, 3.74)
    note(8.58, 3.555, 0.5, "call")
    arrow(slide, 1.275, 3.35, 1.275, 3.62)
    note(1.36, 3.405, 0.9, "private state")
    arrow(slide, 7.4, 4.45, 7.4, 4.62)
    arrow(slide, 1.275, 4.62, 1.275, 4.34)


def s_experiments(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART3, title="Experiments",
                       subtitle="Four experiments build on each other; each one changes a single factor", notes=(
        "E0 prepares the others: it picks the fast and the slow model. E1 lets each model play all tasks "
        "alone in the sequential mode and answers RQ1. E2 compares the three interaction modes with the fast "
        "model; the slow model is added only if the budget allows, because every call in flight is paid. E3 "
        "combines the fast model, in its best mode from E2, with the slow model, and compares the two "
        "triggers. On the same seeds this answers RQ4 directly and RQ3 by comparison with E1 and E2. "
        "If time remains, an extension lets the fast worker also read the slow worker's memory."))
    experiments = [
        ("E0", "Model selection", "prepares E1–E3",
         ["14 candidate VLMs", "50 calls each on recorded frames, on our laptop",
          "fast and slow model picked by fixed rules"]),
        ("E1", "Single models", "answers RQ1",
         ["fast and slow model each play all tasks alone", "sequential mode",
          "success per category; drop from planning to combined task"]),
        ("E2", "Interaction modes", "answers RQ2",
         ["fast model plays all tasks in the three modes", "calls in flight set from the E0 latencies",
          "slow model only if the budget allows"]),
        ("E3", "Dual agent", "answers RQ3, RQ4",
         ["fast model in its best mode from E2, plus the slow model", "trigger: continuous vs. help request",
          "all tasks, same seeds as E1 and E2"]),
    ]
    gap = 0.17
    width = (WIDTH - 3 * gap) / 4
    height = 2.42
    for index, (code, name, answers, points) in enumerate(experiments):
        x = LEFT + index * (width + gap)
        card(slide, x, TOP, width, height, name=f"{code} card")
        head = rect(slide, x, TOP, width, 0.32, fill_color=BLUE, name=f"{code} header")
        label(head, code, size=10.5, bold=True, color=WHITE, margin=0.14)
        tb(slide, x + 0.14, TOP + 0.44, width - 0.28, height - 0.5, [
            {"runs": name, "size": 12, "bold": True},
            {"runs": answers, "size": 9.5, "italic": True, "color": ORANGE, "before": 2, "after": 5},
            *({"runs": point, "bullet": True, "before": 3, "line": 1.05} for point in points),
        ], size=10.5)
    band = rect(slide, LEFT, TOP + height + 0.17, WIDTH, 0.62, fill_color=PALE, name="Fixed factors")
    label(band, [
        [("Fixed in all experiments: ", {"bold": True, "color": BLUE}),
         "tasks and test seeds, prompt template per role, frame size (768 × 432), action format, time limits, "
         "world speed 1, model versions and decoding settings, hardware."],
        {"runs": [("Size: ", {"bold": True, "color": BLUE}),
                  "N = 25 test seeds per condition (one agent configuration on one task)."], "before": 2},
    ], size=10.5, margin=0.14)


def s_selection(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART3, title="Model Selection and Metrics",
                       subtitle="E0 picks the two models by rules fixed before measuring; all metrics come from "
                                "the log", notes=(
        "E0 builds a latency-quality Pareto front. Quality is taken from one public benchmark for all "
        "candidates, the MMMU-Pro score of Artificial Analysis; we do not measure quality ourselves. Latency "
        "is measured on our setup, because published latencies come from text prompts on other hardware. The "
        "rules are fixed before measuring. The cost cap of 0.002 euros per call follows from the 50 euro "
        "budget: E1 needs about 3,400 slow calls and E3 about 5,300, so at most about 17 euros.\n\n"
        "Metrics: success rate is the headline. With 25 episodes, a success rate of 50 percent has a 95 "
        "percent Wilson interval of about plus or minus 18 points, so we compare agents seed by seed with an "
        "exact McNemar test instead of looking at overlapping intervals."))
    column = (WIDTH - 0.3) / 2
    left, right = LEFT, LEFT + column + 0.3
    tb(slide, left, TOP, column, 0.22, "E0: a latency–quality Pareto front", size=12, bold=True, color=BLUE)
    tb(slide, left, TOP + 0.3, column, 0.82, [
        {"runs": [("Quality: ", {"bold": True}), "MMMU-Pro score (Artificial Analysis), one public benchmark for "
                  "all candidates"], "bullet": True},
        {"runs": [("Latency: ", {"bold": True}), "frame sent → valid action, 50 calls on recorded frames, on our "
                  "laptop with the simulation running (median, p90)"], "bullet": True, "before": 3},
    ], size=10.5, line=1.05)
    rules = [
        ("FAST MODEL", ORANGE, f"highest quality among candidates with p90 < 1{NBSP}s and ≥ 95{NBSP}% valid "
                               "actions"),
        ("SLOW MODEL", BLUE, f"highest quality with p90 < 10{NBSP}s and below 0.002{NBSP}€ per call"),
    ]
    y = TOP + 1.2
    for name, color, text in rules:
        card(slide, left, y, column, 0.62, name=name.title())
        tb(slide, left + 0.14, y + 0.08, column - 0.28, 0.5, [
            {"runs": name, "size": 9, "bold": True, "color": color},
            {"runs": text, "size": 10.5, "before": 1, "line": 1.05},
        ])
        y += 0.72
    tb(slide, left, y + 0.02, column, 0.62,
       "Candidates: 7 local models up to 9B, e.g. Qwen3.5, Gemma 4, LFM3-VL (MLX, 4-bit); 5 fast API models, "
       "e.g. Gemma 4 31B, Qwen3.8 27B; GPT-6 Luna at two reasoning levels (API)", size=9.5, color=GRAY,
       line=1.05, name="Candidates")

    tb(slide, right, TOP, column, 0.22, "Metrics per episode, aggregated per condition", size=12, bold=True,
       color=BLUE)
    metrics = [
        ("Success rate", "goal reached in time; 95 % Wilson interval (headline metric)"),
        ("Decision latency", "frame sent → valid action; median and p90"),
        ("Deaths", "per episode; the agent restarts and the clock runs on"),
        ("Cost", "tokens and € per episode and per success; number of slow calls"),
    ]
    for index, (name, text) in enumerate(metrics):
        y = TOP + 0.32 + index * 0.43
        rect(slide, right, y + 0.05, 0.09, 0.09, fill_color=BLUE, shape=MSO_SHAPE.OVAL)
        tb(slide, right + 0.2, y, column - 0.2, 0.4, [
            {"runs": name, "bold": True, "size": 10.5},
            {"runs": text.replace(" %", f"{NBSP}%"), "size": 10, "color": GRAY},
        ], line=1.05)
    band = rect(slide, right, TOP + 2.12, column, 1.08, fill_color=PALE, name="Statistics")
    label(band, [
        [("Statistics: ", {"bold": True, "color": BLUE}),
         "N = 25 test seeds per condition; two agents are compared seed by seed with an exact McNemar test. "
         "Prompts are tuned on separate development seeds; hypotheses and N are fixed before the main runs."],
    ], size=10.5, line=1.05, margin=0.14)


def picture_part(slide, path, size_px, box_px, x, y, width, name):
    """Places the part box_px = (left, top, right, bottom), in pixels, of an image of size_px at x, y with the
    given width; returns its height."""
    image_width, image_height = size_px
    left, top, right, bottom = box_px
    height = width * (bottom - top) / (right - left)
    picture = slide.shapes.add_picture(str(path), I(x), I(y), I(width), I(height))
    picture.crop_left, picture.crop_top = left / image_width, top / image_height
    picture.crop_right, picture.crop_bottom = 1 - right / image_width, 1 - bottom / image_height
    picture.name = name
    return height


def s_e0_candidates(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART3, title="E0 Candidates from Public Data", notes=(
        "Before measuring, we narrowed about 120 vision models down with public data.\n\n"
        "On the left are the API models: quality is the MMMU-Pro score of Artificial Analysis, the time per call "
        "is estimated from OpenRouter's provider speeds for our prompt sizes, and the colour is the estimated cost "
        "per call. The lines are Pareto fronts within a cost budget, and the two vertical lines are the latency "
        "rules of one and ten seconds. The circled models are the API candidates we measured: five fast ones "
        "under one second, enlarged in the zoom, and GPT-6 Luna at two reasoning levels as slow candidates.\n\n"
        "On the right are the local models: open models up to 14B that run with MLX on the 16 GB laptop. No "
        "public latency exists for them, so the plot shows quality against size; fewer active parameters decode "
        "faster. We took the whole Pareto front, plus Gemma 4 E4B and 12B as a second model family: seven local "
        "candidates. The next slide shows what the measurement found."))
    # the two pre-selection plots of E0 as they are, at the same scale so their text has the same size
    # (both saved at 200 dpi); cropped: the footnotes, and the empty band above the API plot's legend
    api_size, api_plot, api_legend = (2087, 1506), (40, 12, 2077, 1135), (40, 1262, 2077, 1345)
    local_size, local_plot = (1539, 975), (90, 12, 1310, 855)
    gap, legend_gap = 0.25, 0.03
    scale = (WIDTH - gap) / (api_plot[2] - api_plot[0] + local_plot[2] - local_plot[0])  # inches per pixel
    api_width = scale * (api_plot[2] - api_plot[0])
    total = scale * (api_plot[3] - api_plot[1] + api_legend[3] - api_legend[1]) + legend_gap
    top = 1.62 + (5.2 - 1.62 - total) / 2
    height = picture_part(slide, PRESELECTION, api_size, api_plot, LEFT, top, api_width, "E0 pre-selection: API")
    picture_part(slide, PRESELECTION, api_size, api_legend, LEFT, top + height + legend_gap, api_width,
                 "E0 pre-selection: API legend")
    picture_part(slide, PRESELECTION_LOCAL, local_size, local_plot, LEFT + api_width + gap, top,
                 scale * (local_plot[2] - local_plot[0]), "E0 pre-selection: local")


def s_e0_calls(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART3, title="First Results: Every E0 Call",
                       subtitle="Single calls can take far longer than usual, so the rules use the 90th percentile, "
                                "not the median", notes=(
        "Here every single call is one dot; crosses are invalid answers. The thin tick is the median, the thick "
        "tick the 90th percentile, which the rules use.\n\n"
        "Two things stand out. First, single calls can be much slower than usual: one DeepSeek call took 40 "
        "seconds, and Gemma and Qwen3.8 on Wafer each had a call of 4.4 seconds. With the median alone we would "
        "miss that. Second, the cut at one second is tight: three API candidates with almost the same quality "
        "lie between 1.1 and 1.8 seconds, and the same model, Qwen3.8 27B, passes on one provider and fails on "
        "another. The local models are clearly slower, and Qwen3.5 0.8B mostly gives invalid answers.\n\n"
        "Five more local models, up to Qwen3.5 9B, were dropped after a smoke test of five calls, because they "
        "took at least 1.6 seconds or gave no valid answer. The whole API measurement cost 0.19 dollars."))
    figure = slide.shapes.add_picture(str(FIGURES / "e0_calls.png"), I(LEFT), I(TOP - 0.1), width=I(WIDTH))
    figure.name = "E0 calls figure"
    tb(slide, LEFT, 4.86, WIDTH, 0.28, [
        f"One dot per call: 50 per setting after 2 warm-up calls · × invalid answer · thin tick median · thick tick "
        f"p90 · 5 more local models (up to Qwen3.5 9B) dropped after a 5-call smoke test: ≥{NBSP}1.6{NBSP}s per "
        f"call or no valid answer · API measurement: 0.19{NBSP}$ in total",
    ], size=8.5, color=GRAY, line=1.05, name="Figure note")


def s_timeline(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=PART3, title="Timeline",
                       subtitle="13 November 2026 to 7 March 2027, by week", notes=(
        "The project runs for 17 weeks until the submission on 7 March. The platform interface and the "
        "action format come first, together with E0, so that by week 5 the interface is frozen and the "
        "models are chosen. Then the tasks of the three categories and the agent harness, for the single "
        "model and the dual agent, are built and piloted until week 10, "
        "when the benchmark and the hypotheses are frozen. The experiments run in weeks 11 to 14, with the "
        "extensions in week 15 if time remains. Analysis and the technical report run in parallel from week "
        "12. If time runs short, we cut the extensions first, then the slow model in E2, then the number of "
        "tasks per category."))
    rows = [
        ("Platform interface (R3–R7)", 1, 5, "build"),
        ("Action format, executor", 3, 5, "build"),
        ("E0 model selection", 3, 5, "experiment"),
        ("Interface frozen, models chosen", 5, 5, "milestone"),
        ("Tasks, three categories", 5, 10, "build"),
        ("Agent harness, pilots", 6, 10, "build"),
        ("Benchmark and hypotheses frozen", 10, 10, "milestone"),
        ("E1 single models, humans", 11, 12, "experiment"),
        ("E2 interaction modes", 11, 13, "experiment"),
        ("E3 dual agent", 13, 14, "experiment"),
        ("Extensions, if time", 15, 15, "optional"),
        ("Experiments done", 15, 15, "milestone"),
        ("Analysis", 12, 16, "writing"),
        ("Technical report", 12, 17, "writing"),
        ("Submission", 17, 17, "milestone"),
    ]
    colors = {"build": BLUE, "experiment": ORANGE, "writing": GREEN}
    weeks = 17
    chart_left = 2.75
    column = (RIGHT - chart_left) / weeks
    month_y, month_h = 1.86, 0.2
    week_y, week_h = month_y + month_h + 0.02, 0.17
    rows_y, row_h = week_y + week_h + 0.03, 0.18
    bottom = rows_y + len(rows) * row_h

    # legend on the subtitle line
    x = 5.95
    for name, kind in (("Build", "build"), ("Experiments", "experiment"), ("Analysis, report", "writing")):
        rect(slide, x, 1.585, 0.13, 0.13, fill_color=colors[kind])
        tb(slide, x + 0.18, 1.56, 1.2, 0.18, name, size=9, color=GRAY)
        x += 0.28 + 0.068 * len(name)
    rect(slide, x, 1.58, 0.14, 0.14, fill_color=NAVY, shape=MSO_SHAPE.DIAMOND)
    tb(slide, x + 0.19, 1.56, 0.9, 0.18, "Milestone", size=9, color=GRAY)

    for index in range(0, len(rows), 2):
        rect(slide, LEFT, rows_y + index * row_h, WIDTH, row_h, fill_color=CARD)
    for name, first, last in (("Nov", 1, 3), ("Dec", 4, 7), ("Jan", 8, 12), ("Feb", 13, 16), ("Mar", 17, 17)):
        cell = rect(slide, chart_left + (first - 1) * column + 0.01, month_y, (last - first + 1) * column - 0.02,
                    month_h, fill_color=PALE, name=f"Month {name}")
        label(cell, name, size=9, bold=True, color=NAVY, align="c", margin=0)
    for week in range(1, weeks + 1):
        tb(slide, chart_left + (week - 1) * column, week_y, column, week_h, str(week), size=8, color=GRAY,
           align="c", anchor="m")
    for week in range(weeks + 1):
        x = chart_left + week * column
        arrow(slide, x, week_y, x, bottom, color=BORDER, width=0.5, head=False)

    for index, (text, first, last, kind) in enumerate(rows):
        y = rows_y + index * row_h
        milestone = kind == "milestone"
        tb(slide, LEFT + 0.08, y, chart_left - LEFT - 0.12, row_h, text, size=9, italic=milestone,
           bold=False, color=NAVY if milestone else INK, anchor="m", name=f"Row {index + 1}")
        if milestone:
            size = 0.14
            center = chart_left + (first - 0.5) * column
            rect(slide, center - size / 2, y + (row_h - size) / 2, size, size, fill_color=NAVY,
                 shape=MSO_SHAPE.DIAMOND, name=f"Milestone: {text}")
            continue
        bar_h = 0.11
        bar_x = chart_left + (first - 1) * column + 0.025
        bar_w = (last - first + 1) * column - 0.05
        if kind == "optional":
            rect(slide, bar_x, y + (row_h - bar_h) / 2, bar_w, bar_h, fill_color=WHITE, line=ORANGE, dash=True,
                 name=f"Bar: {text}")
        else:
            rect(slide, bar_x, y + (row_h - bar_h) / 2, bar_w, bar_h, fill_color=colors[kind],
                 name=f"Bar: {text}")


def s_thanks(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_TITLE, title="Thank you", footer=False, keep_body=True,
                       notes="Thank you. I am happy to take questions and feedback.")
    title_frame = slide.shapes.title.text_frame
    title_frame.paragraphs[0].runs[0].font.size = Pt(40)
    title_frame.paragraphs[0].runs[0].font.bold = True
    title_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(DARK_BLUE)
    body = next(holder for holder in slide.placeholders if holder.placeholder_format.idx == 10)
    frame = body.text_frame
    frame.paragraphs[0].text = ""
    fill(frame, ["", [(AUTHOR, {"bold": True})], PLACE_DATE], size=14, line=1.5)


def s_appendix(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_PLAIN, footer=False)
    tb(slide, LEFT, 2.3, 9.0, 0.25, "APPENDIX", size=14, bold=True, color=BLUE)
    tb(slide, LEFT, 2.75, 9.0, 0.5, "Backup material for questions and discussion", size=26, bold=True)


def s_harness(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=BACKUP, title="Agent Harness",
                       subtitle="The same harness for every agent and experiment (R6); each choice follows "
                                "existing benchmarks")
    code = {"font": "Courier New", "size": 8.5}
    rows = [
        ["Observation",
         "Fast worker: the newest frame plus the frames and actions of its last two calls. Slow worker: all "
         "fast-worker frames since its last call, thinned evenly to at most ten. Each frame with its age in "
         "ms; 768 × 432 pixels.",
         "GameWorld keeps the last two steps, OmniGameArena two to three; Realtime-Bench sends 768 × 432; "
         "each further image adds latency"],
        ["Actions",
         [{"runs": "A list of up to four actions, run in order: keys held for a duration in ms, or a camera "
                   "turn in degrees. A newer list replaces the rest of a running one."},
          {"runs": [('[["turn", -30, 0], ["w", 400], ["w+space", 200], ["wait", 300]]', code)], "before": 2}],
         "keys with a duration (VideoGameBench, Realtime-Bench, GTAGym); sequences of key states (Lumine, "
         "OmniGameArena); camera turns in degrees as in VPT"],
        ["Memory",
         "Plain-text memory, rewritten as a whole or kept; in the dual agent the slow worker also writes the "
         "subgoal for the fast worker.",
         "scratchpads the model rewrites (VideoGameBench, VISTA); memory and reflection help, most for weaker "
         "models (lmgame-Bench, VISTA)"],
        ["Output", "One JSON object, no reasoning text; reasoning setting pinned per model.",
         "JSON only in Realtime-Bench and GTAGym; RT-Safe caps reasoning at 30 words because it costs time"],
        ["Prompt", "Role, controls, task sentence, output format; one template for all models.",
         "the prompt template of GameWorld"],
    ]
    table(slide, LEFT, TOP, [1.25, 4.35, 3.7], ["Element", "Our choice", "Grounding"], rows, size=9.5,
          row_height=0.28, name="Harness table")


def s_risks(deck: Deck) -> None:
    slide = deck.slide(LAYOUT_CONTENT, kicker=BACKUP, title="Risk Log",
                       subtitle="If time runs short, we cut the extensions first, then the slow model in E2, then "
                                "the number of tasks per category")
    rows = [
        ["Tasks too hard or too easy for current models", "medium, high",
         "pilots on development seeds before the benchmark is frozen"],
        ["Local fast model too slow next to the renderer", "medium, high",
         "measured in E0 with the simulation running; fall back to a cheap API model"],
        ["API cost exceeds the budget", "medium, medium",
         "cost estimate from E0, cap per experiment, lower N to 20"],
        ["Low-cost slow model barely better than the fast model", "medium, high",
         "quality gap checked in E0; within the cost cap, the slow model's reasoning level is raised"],
        ["API latency varies, rate limits, outages", "high, medium",
         "latency logged per call; conditions interleaved; failed episodes repeated on the same seed"],
        ["Model versions change or are retired", "low, high", "pinned versions; each experiment run within a few days"],
        ["Calls in flight share one GPU", "high, low",
         "reported as a property of the setup; the fast model can also be run through an API"],
    ]
    table(slide, LEFT, TOP, [3.6, 1.45, 4.25], ["Risk", "Likelihood, impact", "Mitigation"], rows, size=9.5,
          row_height=0.36, name="Risk table")


def build() -> None:
    deck = Deck()
    deck.section("Talk")
    for make in (s_title, s_agenda, s_motivation, s_gap, s_questions, s_requirements, s_tasks, s_modes, s_agent,
                 s_experiments, s_selection, s_e0_candidates, s_e0_calls, s_timeline, s_thanks):
        make(deck)
    deck.section("Appendix")
    for make in (s_appendix, s_harness, s_risks):
        make(deck)
    deck.finish()


if __name__ == "__main__":
    build()
