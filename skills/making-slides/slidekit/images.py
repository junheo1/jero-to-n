"""Insert SVG pictures with a PNG fallback (the way PowerPoint 2016+ stores SVG)."""
from pathlib import Path

from lxml import etree
from PIL import Image
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import Part
from pptx.opc.packuri import PackURI
from pptx.util import Emu

SVG_EXT_URI = "{96DAC541-7B7A-43D3-8B79-37D633B846F1}"
NS_ASVG = "http://schemas.microsoft.com/office/drawing/2016/SVG/main"
NS_A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS_R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def fit_box(img_w, img_h, box):
    """Largest rectangle with the image aspect ratio centered in box (EMU tuple x, y, w, h)."""
    x, y, w, h = box
    scale = min(w / img_w, h / img_h)
    fw, fh = int(img_w * scale), int(img_h * scale)
    return x + (w - fw) // 2, y + (h - fh) // 2, fw, fh


def _next_svg_partname(package):
    used = {str(p.partname) for p in package.iter_parts()}
    i = 1
    while f"/ppt/media/image_svg{i}.svg" in used:
        i += 1
    return PackURI(f"/ppt/media/image_svg{i}.svg")


def add_svg_picture(slide, svg_path, png_path, box, name=None, alt=None, embed="svg"):
    """Add a picture fitted into box. embed='svg' adds the SVG with PNG fallback; 'png' only PNG."""
    with Image.open(png_path) as im:
        iw, ih = im.size
    x, y, w, h = fit_box(iw, ih, box)
    pic = slide.shapes.add_picture(str(png_path), Emu(x), Emu(y), Emu(w), Emu(h))
    if name:
        pic.name = name
    if alt:
        pic._element.nvPicPr.cNvPr.set("descr", alt)
    if embed == "svg":
        part = Part(_next_svg_partname(slide.part.package), "image/svg+xml",
                    slide.part.package, Path(svg_path).read_bytes())
        rid = slide.part.relate_to(part, RT.IMAGE)
        blip = pic._element.find(f".//{{{NS_A}}}blip")
        ext_lst = blip.find(f"{{{NS_A}}}extLst")
        if ext_lst is None:
            ext_lst = etree.SubElement(blip, f"{{{NS_A}}}extLst")
        ext = etree.SubElement(ext_lst, f"{{{NS_A}}}ext", uri=SVG_EXT_URI)
        svg_blip = etree.SubElement(ext, f"{{{NS_ASVG}}}svgBlip", nsmap={"asvg": NS_ASVG})
        svg_blip.set(f"{{{NS_R}}}embed", rid)
    return pic
