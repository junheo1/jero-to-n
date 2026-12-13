"""Export a pptx to PDF via LibreOffice UNO with Asian/Latin auto-spacing turned off.

LibreOffice inserts extra space between Hangul and Latin/digits (ParaIsCharacterDistance);
PowerPoint does not, so QA renders turn it off on every paragraph before export.
Usage: lo_export_pdf.py <soffice> <profile_url> <in.pptx> <out.pdf>
"""
import subprocess
import sys
import time

import uno
from com.sun.star.beans import PropertyValue


def prop(name, value):
    p = PropertyValue()
    p.Name, p.Value = name, value
    return p


def walk_text(shape):
    """Yield paragraphs of every text-bearing shape, descending into groups and tables."""
    if shape.getShapeType() == "com.sun.star.drawing.GroupShape":
        for i in range(shape.getCount()):
            yield from walk_text(shape.getByIndex(i))
        return
    if shape.getShapeType() == "com.sun.star.drawing.TableShape":   # no matching service name
        model = shape.Model
        for r in range(model.Rows.Count):
            for c in range(model.Columns.Count):
                yield from paragraphs(model.getCellByPosition(c, r))
        return
    if hasattr(shape, "getText"):
        yield from paragraphs(shape)


def paragraphs(obj):
    try:
        en = obj.getText().createEnumeration()
    except Exception:
        return
    while en.hasMoreElements():
        yield en.nextElement()


def main(soffice, profile, src, dst):
    pipe = f"lo_export_{int(time.time() * 1000)}"
    proc = subprocess.Popen([soffice, f"-env:UserInstallation={profile}", "--headless", "--invisible",
                             "--nologo", "--norestore", f"--accept=pipe,name={pipe};urp;"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        local = uno.getComponentContext()
        resolver = local.ServiceManager.createInstanceWithContext("com.sun.star.bridge.UnoUrlResolver", local)
        ctx = None
        for _ in range(120):
            try:
                ctx = resolver.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext")
                break
            except Exception:
                time.sleep(0.5)
        if ctx is None:
            raise SystemExit("could not connect to soffice")
        desktop = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
        doc = desktop.loadComponentFromURL(uno.systemPathToFileUrl(src), "_blank", 0, (prop("Hidden", True),))
        changed = 0
        pages = doc.getDrawPages()
        for i in range(pages.getCount()):
            page = pages.getByIndex(i)
            for j in range(page.getCount()):
                for para in walk_text(page.getByIndex(j)):
                    try:
                        if para.ParaIsCharacterDistance:
                            para.ParaIsCharacterDistance = False
                            changed += 1
                    except Exception:
                        pass
        doc.storeToURL(uno.systemPathToFileUrl(dst), (prop("FilterName", "impress_pdf_Export"),))
        doc.close(True)
        print(f"autospace off on {changed} paragraphs")
        try:
            desktop.terminate()
        except Exception:
            pass
    finally:
        try:
            proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main(*sys.argv[1:5])
