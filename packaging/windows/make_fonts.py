"""Makes the single-weight Nunito files the Windows version carries (packaging/windows/fonts).

Why: Mewsic's fonts are variable fonts, one file holding every weight. Windows' text system, as GTK uses it, takes the
letter widths of such a file's thinnest weight for all of them, so bold words come out squeezed. With one file per
weight every weight has its own widths. Linux needs none of this and keeps the variable files.

  python3 packaging/windows/make_fonts.py          (needs fontTools: pip install fonttools)

Nunito is cut here from art/fonts/Nunito.ttf, at the weights the stylesheet uses. Its license (OFL 1.1) allows that.
Quicksand's license reserves its name for unchanged files, so Quicksand-Bold.ttf is not made here: it is the file from
the Quicksand project itself (https://github.com/googlefonts/QuicksandFamily, fonts/ttf/Quicksand-Bold.ttf, version
3.006, the same version as art/fonts/Quicksand.ttf), copied unchanged."""
import os, sys
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(HERE, "fonts")
WEIGHTS = {400: "Regular", 600: "SemiBold", 700: "Bold", 800: "ExtraBold"}

os.makedirs(OUT, exist_ok=True)
for weight, name in WEIGHTS.items():
    font = TTFont(os.path.join(REPO, "art", "fonts", "Nunito.ttf"))
    one = instantiateVariableFont(font, {"wght": weight}, updateFontNames=True)
    names = one["name"]
    version = names.getDebugName(5) or ""
    if "for Mewsic" not in version:          # say in the file itself that it is not the original
        names.setName(version + "; single weight cut from the variable font for Mewsic", 5, 3, 1, 0x409)
    path = os.path.join(OUT, f"Nunito-{name}.ttf")
    one.save(path)
    print(os.path.basename(path), os.path.getsize(path), "bytes")
