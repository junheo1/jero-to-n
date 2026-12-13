"""Tiny builder for draw.io files whose labels export as SVG <text> (html=0), not foreignObject.

PowerPoint ignores foreignObject in SVG, so every label must be plain text: html=0 and no
whiteSpace=wrap (wrapping forces HTML labels). Break lines with "\n" in the label.
Units: 100 units = 1 inch of the target slot, so font sizes map to points via size_pt * 100/72.
"""
from xml.sax.saxutils import escape

UNIT_PER_IN = 100.0
LABEL_BG = "#161D30"  # edge labels get the panel color behind them so lines do not cross text


def _attr(label):
    """Escape for an XML attribute; newlines must be &#10; or XML normalizes them to spaces."""
    return escape(label, {'"': "&quot;", "\n": "&#10;"})


def pt(size_pt):
    """Font size in diagram units for a given point size at slot scale."""
    return round(size_pt * UNIT_PER_IN / 72.0, 1)


class Diagram:
    def __init__(self, width, height, font, bg=None, label_bg=LABEL_BG):
        self.w, self.h, self.font, self.bg, self.label_bg = width, height, font, bg, label_bg
        self.cells = []
        self._id = 2

    def _nid(self):
        self._id += 1
        return f"c{self._id}"

    def box(self, x, y, w, h, label="", fill="none", stroke="none", color="#EEF0F5", size_pt=13,
            bold=False, rounded=True, align="center", valign="middle", dashed=False, stroke_w=1):
        cid = self._nid()
        style = (f"rounded={int(rounded)};arcSize=10;html=0;fillColor={fill};"
                 f"strokeColor={stroke};strokeWidth={stroke_w};fontColor={color};fontSize={pt(size_pt)};"
                 f"fontFamily={self.font};fontStyle={1 if bold else 0};align={align};"
                 f"verticalAlign={valign};dashed={int(dashed)};spacing=4;")
        self.cells.append(f'<mxCell id="{cid}" value="{_attr(label)}" '
                          f'style="{style}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" '
                          f'width="{w}" height="{h}" as="geometry"/></mxCell>')
        return cid

    def text(self, x, y, w, h, label, **kw):
        kw.setdefault("rounded", False)
        return self.box(x, y, w, h, label, fill="none", stroke="none", **kw)

    def arrow(self, src, dst, color="#5B9BFF", width=2, label="", size_pt=12, dashed=False,
              exit_xy=None, entry_xy=None, end="block"):
        cid = self._nid()
        style = (f"html=0;endArrow={end};endFill=1;strokeColor={color};strokeWidth={width};"
                 f"fontColor={color};fontSize={pt(size_pt)};fontFamily={self.font};"
                 f"dashed={int(dashed)};labelBackgroundColor={self.label_bg};edgeStyle=none;")
        if exit_xy:
            style += f"exitX={exit_xy[0]};exitY={exit_xy[1]};exitDx=0;exitDy=0;"
        if entry_xy:
            style += f"entryX={entry_xy[0]};entryY={entry_xy[1]};entryDx=0;entryDy=0;"
        self.cells.append(f'<mxCell id="{cid}" value="{_attr(label)}" style="{style}" edge="1" '
                          f'parent="1" source="{src}" target="{dst}"><mxGeometry relative="1" '
                          f'as="geometry"/></mxCell>')
        return cid

    def xml(self):
        bg = f' background="{self.bg}"' if self.bg else ""
        return ('<mxfile><diagram name="fig"><mxGraphModel dx="0" dy="0" grid="0" page="1" '
                f'pageWidth="{self.w}" pageHeight="{self.h}"{bg}><root><mxCell id="0"/>'
                '<mxCell id="1" parent="0"/>' + "".join(self.cells) + "</root></mxGraphModel>"
                "</diagram></mxfile>")
