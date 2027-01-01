"""Color themes. Each is a handful of named colors; the stylesheet (art/style.css) is written against these names only.
A theme may add a few rules of its own ("extra") for atmosphere: still pictures and soft glows only, nothing that moves.
Five themes are not written down here color by color: four take their colors from the cover of the album that plays
(copycat.py), and one takes them from the desktop (housecat.py)."""
import base64, os, pathlib, re
from . import copycat, housecat

# Menu entries can lie over a detailed picture: a thin outline in the panel's own color keeps them readable. No blur, so it costs nothing.
OUTLINE = """.sidebar label.dim { color: mix(@mew_dim, @mew_text, 0.5); }
.sidebar label.dim, .sidebar button.nav label, .sidebar button.nav image, .sidebar .section { text-shadow: 1px 0 @mew_bg0, -1px 0 @mew_bg0, 0 1px @mew_bg0, 0 -1px @mew_bg0; -gtk-icon-shadow: 1px 0 @mew_bg0, -1px 0 @mew_bg0, 0 1px @mew_bg0, 0 -1px @mew_bg0; }
.sidebar button.nav { color: mix(@mew_dim, @mew_text, 0.35); }
.sidebar button.nav.active { color: @mew_accent_text; }
"""

THEMES = {
    "aurora": {"label": "Aurora (deep space, mint and purple)", "dark": True, "scene": "aurora",
               "bg0": "#090d1d", "bg1": "#0f152c", "bg2": "#171f3d", "bg3": "#212b52", "line": "#2b3667",
               "text": "#e9eefb", "dim": "#9aa5cf", "accent": "#5fceb8", "accent2": "#9f84dc",
               "fill": "#43a391", "fill2": "#368d85", "on_fill": "#04201b"},
    "nebula": {"label": "Nebula (violet night, lilac and mint)", "dark": True, "scene": "nebula",
               "bg0": "#0d0a1e", "bg1": "#141030", "bg2": "#1d1842", "bg3": "#292258", "line": "#352c6e",
               "text": "#ece8fa", "dim": "#a59fd0", "accent": "#a08fe6", "accent2": "#68c9b5",
               "fill": "#7060b6", "fill2": "#524394", "on_fill": "#f4f0ff"},
    "wisteria": {"label": "Wisteria (plum, purple and sky blue)", "dark": True, "scene": "wisteria",
                 "bg0": "#130c1e", "bg1": "#1a1129", "bg2": "#251839", "bg3": "#33224d", "line": "#432d62",
                 "text": "#f0e9fa", "dim": "#b7a6d6", "accent": "#b08be6", "accent2": "#86a6df",
                 "fill": "#7d5bb0", "fill2": "#5d4390", "on_fill": "#f8f2ff"},
    "deepwood": {"label": "Deepwood (forest at night: moss, old gold and bark)", "dark": True, "scene": "deepwood-treeline",
                 "bg0": "#060f0a", "bg1": "#0a1810", "bg2": "#102318", "bg3": "#183223", "line": "#234732",
                 "text": "#e6f0e8", "dim": "#8eab97", "accent": "#5c9c6e", "accent2": "#b9975b", "accent3": "#8a5c3a", "accent_text": "#70ae81",
                 "fill": "#b9975b", "fill2": "#8a5c3a", "on_fill": "#1d1206",
                 # light through the canopy at the top, pines in mist along the foot of the side panel; the warm pair (gold and
                 # bark brown) carries every large button, the sliders, notices and the frame lines
                 "extra": """
window.mew { background-image: radial-gradient(ellipse at 14% -6%, alpha(@mew_accent, 0.10), transparent 46%), radial-gradient(ellipse at 96% 108%, alpha(@mew_accent3, 0.10), transparent 42%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent3, 0.38); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.30); color: @mew_accent2; }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.5); }
.notice { background: alpha(@mew_accent3, 0.22); border-color: alpha(@mew_accent2, 0.45); }
.notice.warn { background: alpha(@mew_accent3, 0.34); border-color: alpha(@mew_accent2, 0.85); }
.sidebar .section, .section-head { color: mix(@mew_accent3, @mew_accent2, 0.8); }
separator { background: alpha(@mew_accent3, 0.35); }
"""},
    "goldleaf": {"label": "Goldleaf (charcoal, yellow and gold)", "dark": True, "scene": "goldleaf",
                 "bg0": "#121212", "bg1": "#1a1a1a", "bg2": "#232322", "bg3": "#2f2e2c", "line": "#3d3c38",
                 "text": "#efebdf", "dim": "#a9a595", "accent": "#d9b04a", "accent2": "#b98c33",
                 "fill": "#b9943f", "fill2": "#9a7831", "on_fill": "#191203",
                 # a warm lamp glow in one corner and hairline gold edges
                 "extra": """
window.mew { background-image: radial-gradient(ellipse at 90% -10%, alpha(@mew_accent, 0.085), transparent 44%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.12); }
"""},
    "redshift": {"label": "Redshift (black and deep red)", "dark": True, "scene": "redshift",
                 "bg0": "#000000", "bg1": "#0b0b0b", "bg2": "#151515", "bg3": "#212121", "line": "#2f2f2f",
                 "text": "#ebebeb", "dim": "#9a9a9a", "accent": "#c0303f", "accent2": "#961a29", "accent_text": "#dc4f5c", "heart": "#dc4f5c",
                 "fill": "#a52230", "fill2": "#741622", "on_fill": "#fbecec",
                 # an ember glow along the floor and hairline red edges; small red text keeps the lighter of the two reds
                 "extra": """
window.mew { background-image: radial-gradient(ellipse at 50% 122%, alpha(@mew_accent, 0.22), transparent 50%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.16); }
.chip.alt { background: alpha(@mew_accent2, 0.30); color: mix(@mew_accent_text, @mew_text, 0.2); }
.notice { background: alpha(@mew_accent2, 0.20); border-color: alpha(@mew_accent, 0.5); }
.notice.warn { background: alpha(@mew_accent2, 0.34); border-color: alpha(@mew_accent, 0.9); }
.notice image, .notice spinner { color: @mew_accent_text; }
button.chipbtn.alt { background: alpha(@mew_accent2, 0.34); color: mix(@mew_accent_text, @mew_text, 0.2); }
button.chipbtn.alt:hover { background: alpha(@mew_accent2, 0.55); }
"""},
    "chrome": {"label": "Chrome Cat (graphite, gold and silver)", "dark": True, "scene": "chrome",
               "bg0": "#0c0d10", "bg1": "#14161b", "bg2": "#1d2027", "bg3": "#292d37", "line": "#343946",
               "text": "#e9ebee", "dim": "#9ea4b1", "accent": "#cfb075", "accent2": "#a9b3c3",
               "fill": "#ad9361", "fill2": "#927c50", "on_fill": "#171104"},
    "tidewater": {"label": "Tidewater (night sea: slate blue and sand)", "dark": True, "scene": "tidewater",
                  "bg0": "#08131b", "bg1": "#0d1c27", "bg2": "#142a38", "bg3": "#1d3a4b", "line": "#294b5f",
                  "text": "#e4edf2", "dim": "#8fa9b8", "accent": "#6aa9bf", "accent2": "#c0a677", "accent3": "#8a7350", "accent_text": "#7fbbcf",
                  "fill": "#38728a", "fill2": "#275468", "on_fill": "#eef7fb",
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 88% -8%, alpha(@mew_accent, 0.10), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.14); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent2); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.85); }
"""},
    "observatory": {"label": "Observatory (midnight navy and brass)", "dark": True, "scene": "observatory",
                    "bg0": "#080d1b", "bg1": "#0e1528", "bg2": "#16203a", "bg3": "#202d4e", "line": "#2e3d63",
                    "text": "#e8ebf5", "dim": "#98a3c2", "accent": "#c6a362", "accent2": "#8397c8",
                    "fill": "#ad8c50", "fill2": "#917442", "on_fill": "#161004",
                    "extra": """
window.mew { background-image: radial-gradient(ellipse at 50% -14%, alpha(@mew_accent2, 0.13), transparent 50%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.17); }
.sidebar .section, .section-head { color: alpha(@mew_accent, 0.85); }
"""},
    "winterbirch": {"label": "Winter Birch (snow at dusk: slate, silver and copper)", "dark": True, "scene": "winterbirch",
                    "bg0": "#0e1216", "bg1": "#14191e", "bg2": "#1d242b", "bg3": "#29323b", "line": "#37424d",
                    "text": "#e6eaee", "dim": "#9aa6b1", "accent": "#9fb3c3", "accent2": "#bf8b62", "accent3": "#8a6043",
                    "fill": "#5c7183", "fill2": "#435566", "on_fill": "#f0f5f9",
                    "extra": """
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.12); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent2); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.9); }
"""},
    "geode": {"label": "Geode (dark stone, amethyst and old gold)", "dark": True, "scene": "geode",
              "bg0": "#0e0a1a", "bg1": "#151024", "bg2": "#1f1835", "bg3": "#2c2349", "line": "#3c3160",
              "text": "#ece7f6", "dim": "#a89fc6", "accent": "#a98fd6", "accent2": "#c4a562", "accent3": "#8c7240",
              "fill": "#684f9b", "fill2": "#4a3777", "on_fill": "#f5f0ff",
              "extra": """
window.mew { background-image: radial-gradient(ellipse at 8% -8%, alpha(@mew_accent, 0.12), transparent 44%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent2, 0.16); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent2); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.85); }
"""},
    "darkparchment": {"label": "Dark Parchment (old map: aged vellum, sepia and gilt)", "dark": True, "scene": "darkparchment", "outline": True,
                      "bg0": "#1a130b", "bg1": "#241b11", "bg2": "#32271a", "bg3": "#433524", "line": "#584630",
                      "text": "#eadcc0", "dim": "#b3a180", "accent": "#c79d5b", "accent2": "#b0603f", "accent3": "#8c6a3b", "accent_text": "#d0aa6d", "heart": "#c26a4c",
                      "fill": "#a37c42", "fill2": "#8c6937", "on_fill": "#170e03",
                      # candle light from one corner; the red of the route on the map is kept for hearts and notices
                      "extra": """
window.mew { background-image: radial-gradient(ellipse at 88% -10%, alpha(@mew_accent, 0.11), transparent 48%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.20); }
.sidebar .section, .section-head { color: alpha(@mew_accent, 0.85); }
.notice { background: alpha(@mew_accent3, 0.20); border-color: alpha(@mew_accent, 0.40); }
.notice.warn { background: alpha(@mew_accent2, 0.22); border-color: alpha(@mew_accent2, 0.85); }
.notice image, .notice spinner { color: @mew_accent_text; }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.32); color: @mew_accent_text; }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.52); }
"""},
    "forgehall": {"label": "Forgehall (dark blood red, steel, iron and bronze)", "dark": True, "scene": "forgehall", "outline": True,
                  "bg0": "#1b0508", "bg1": "#28080c", "bg2": "#380e13", "bg3": "#4b161c", "line": "#5e2429",
                  "text": "#ece7e4", "dim": "#b5a5a4", "accent": "#a9b3bb", "accent2": "#bd8a55", "accent3": "#7f5832", "accent_text": "#b9c2c9", "heart": "#d3654f",
                  "fill": "#a97a4a", "fill2": "#8f653b", "on_fill": "#160c04",
                  # the walls are the red; steel marks what is chosen, bronze carries the large buttons and the sliders, iron frames it all
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 50% 124%, alpha(#a01c24, 0.30), transparent 54%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.19); }
.sidebar .section, .section-head { color: @mew_accent2; }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.36); color: mix(@mew_accent2, @mew_text, 0.25); }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.6); }
"""},
    "synthwave": {"label": "Synthwave (midnight violet, neon cyan and magenta)", "dark": True, "scene": "synthwave", "outline": True,
                  "bg0": "#0a0518", "bg1": "#120926", "bg2": "#1d1040", "bg3": "#2c1a5b", "line": "#40287c",
                  "text": "#f3ecff", "dim": "#b3a2da", "accent": "#3fc9dc", "accent2": "#e0559f", "accent3": "#8a4fd0", "accent_text": "#5ad6e6",
                  "fill": "#b0327f", "fill2": "#6a2ea8", "on_fill": "#fff3fb",
                  # the glow of the horizon behind everything, sliders that run from violet through magenta to cyan, neon hairlines
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 50% 118%, alpha(@mew_accent2, 0.20), transparent 52%), radial-gradient(ellipse at 92% -12%, alpha(@mew_accent3, 0.18), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar { box-shadow: inset 0 0 0 1px alpha(@mew_accent2, 0.34); }
.playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.30); }
.sidebar .section, .section-head { color: @mew_accent2; }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, #c9489a 55%, #35aec4); }
progressbar progress { background-image: linear-gradient(90deg, @mew_accent3, #c9489a); }
"""},
    "witchinghour": {"label": "Midnight Forest (very dark: moss gray, dusk and fog)", "dark": True, "scene": "witchinghour", "outline": True,
                     # for dark rooms and sensitive eyes: no white anywhere, every accent only a little less dark than the ground,
                     # and covers are drawn through a thin veil (shade: how much of it)
                     "shade": 0.24,
                     "bg0": "#070908", "bg1": "#0c0f0e", "bg2": "#131817", "bg3": "#1c2321", "line": "#27302d",
                     "text": "#a4ada7", "dim": "#78827c", "accent": "#7c9187", "accent2": "#8b7f94", "accent3": "#4f5f58", "accent_text": "#8a9e94", "heart": "#94727a",
                     "fill": "#33423d", "fill2": "#26312e", "on_fill": "#b3bdb6",
                     "extra": """
window.mew { background-image: radial-gradient(ellipse at 80% -14%, alpha(@mew_accent, 0.07), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.09); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent); }
.notice { background: alpha(@mew_accent3, 0.18); border-color: alpha(@mew_accent, 0.30); }
.notice.warn { background: alpha(@mew_accent2, 0.16); border-color: alpha(@mew_accent2, 0.55); }
"""},
    "orchestra": {"label": "Orchestra (old theater: warm wood, brass and velvet)", "dark": True, "scene": "orchestra", "outline": True,
                  "bg0": "#1c0e09", "bg1": "#29160e", "bg2": "#3a2016", "bg3": "#4f2e1f", "line": "#69402b",
                  "text": "#f0e2d0", "dim": "#bda088", "accent": "#d6a062", "accent2": "#c96a5c", "accent3": "#74262b", "accent_text": "#dfae74", "heart": "#d2675c",
                  "fill": "#b67844", "fill2": "#976137", "on_fill": "#190a02",
                  # the footlights glow from below and the velvet hangs in both upper corners; wood carries the buttons, brass the lines
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 50% 124%, alpha(@mew_accent, 0.14), transparent 52%), radial-gradient(ellipse at 0% -6%, alpha(@mew_accent3, 0.30), transparent 38%), radial-gradient(ellipse at 100% -6%, alpha(@mew_accent3, 0.30), transparent 38%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.22); }
.playerbar { background-image: linear-gradient(180deg, alpha(@mew_accent, 0.055), transparent 14%, alpha(black, 0.10) 31%, alpha(@mew_accent, 0.030) 45%, transparent 58%, alpha(black, 0.09) 76%, alpha(@mew_accent, 0.035) 90%, transparent); }
.sidebar .section, .section-head { color: alpha(@mew_accent, 0.88); }
.notice { background: alpha(@mew_fill2, 0.27); border-color: alpha(@mew_accent, 0.42); }
.notice.warn { background: alpha(@mew_accent3, 0.52); border-color: alpha(@mew_accent2, 0.85); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.52); color: mix(@mew_accent2, @mew_text, 0.42); }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.85); }
"""},
    "study": {"label": "Study (books and lamplight: cocoa and leather)", "dark": True, "scene": "study", "outline": True,
              "bg0": "#1a1411", "bg1": "#251d18", "bg2": "#332922", "bg3": "#45392f", "line": "#5a4a3c",
              "text": "#efe4d3", "dim": "#b8a690", "accent": "#8fae87", "accent2": "#cf9857", "accent3": "#6b4a34", "accent_text": "#a3bf9b", "heart": "#cc7a5e",
              "fill": "#b5854f", "fill2": "#966d3f", "on_fill": "#180d04",
              # the lamp stands in the upper right corner; green marks what is chosen, leather and amber carry the buttons
              "extra": """
window.mew { background-image: radial-gradient(ellipse at 90% -12%, alpha(@mew_accent2, 0.17), transparent 50%), radial-gradient(ellipse at 6% 112%, alpha(@mew_accent3, 0.28), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent2, 0.17); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.90); }
.notice { background: alpha(@mew_accent3, 0.34); border-color: alpha(@mew_accent2, 0.42); }
.notice.warn { background: alpha(@mew_accent3, 0.55); border-color: alpha(@mew_heart, 0.85); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.50); color: mix(@mew_accent2, @mew_text, 0.22); }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.80); }
"""},
    "machinery": {"label": "Ancient Machinery (verdigris, worn bronze and stone)", "dark": True, "scene": "machinery", "outline": True,
                  "bg0": "#0b1210", "bg1": "#141a18", "bg2": "#1e2724", "bg3": "#2b3632", "line": "#394742",
                  "text": "#e7e6db", "dim": "#9ca49b", "accent": "#6eac9b", "accent2": "#bf915f", "accent3": "#785530", "accent_text": "#81bcab", "heart": "#c87f52",
                  "fill": "#b0875a", "fill2": "#9b744b", "on_fill": "#110a03",
                  # worn bronze carries the buttons and the frame lines, the green of old copper marks what is chosen; the core glows from below
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 92% -12%, alpha(@mew_accent2, 0.13), transparent 46%), radial-gradient(ellipse at 10% 114%, alpha(@mew_accent, 0.13), transparent 48%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent2, 0.24); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.95); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent2 62%, @mew_accent); }
.notice { background: alpha(@mew_accent3, 0.30); border-color: alpha(@mew_accent2, 0.45); }
.notice.warn { background: alpha(@mew_accent3, 0.48); border-color: alpha(@mew_heart, 0.85); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.42); color: mix(@mew_accent2, @mew_text, 0.18); }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.70); }
"""},
    "spell": {"label": "Mystical Spell (henge by moonlight: indigo and silver)", "dark": True, "scene": "spell", "outline": True,
              "bg0": "#0b0c23", "bg1": "#101333", "bg2": "#171b49", "bg3": "#22285f", "line": "#30387b",
              "text": "#e8eaf9", "dim": "#9ea3cb", "accent": "#8fa5f4", "accent2": "#c2c9dd", "accent3": "#5557c0", "accent_text": "#9cb1f9", "heart": "#ba97e3",
              "fill": "#535ebe", "fill2": "#453e9b", "on_fill": "#f5f5ff",
              # the moon stands in the upper right corner, the wisps glow from below; silver writes the headings. Its picture has no signs, rings
              # or stars on the ground on purpose: some people take them for something evil, and the app is for everyone
              "extra": """
window.mew { background-image: radial-gradient(ellipse at 86% -12%, alpha(@mew_accent, 0.16), transparent 46%), radial-gradient(ellipse at 18% 116%, alpha(@mew_accent3, 0.26), transparent 50%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent2, 0.15); }
.sidebar .section, .section-head { color: alpha(@mew_accent2, 0.85); }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent 72%, @mew_accent2); }
"""},
    "graffiti": {"label": "Graffiti (concrete, spray blue, violet and yellow)", "dark": True, "scene": "graffiti", "outline": True,
                 "bg0": "#101113", "bg1": "#191a1c", "bg2": "#242629", "bg3": "#333639", "line": "#46494e",
                 "text": "#e9e8e5", "dim": "#a0a4a7", "accent": "#5baee2", "accent2": "#dbb767", "accent3": "#7561bd", "accent_text": "#73bbe9", "heart": "#a28fdf",
                 "fill": "#2377b3", "fill2": "#5a4ca8", "on_fill": "#ffffff",
                 # a street lamp in one corner, overspray in the other; the fade of the letters runs through sliders and buttons
                 "extra": """
window.mew { background-image: radial-gradient(ellipse at 94% -14%, alpha(@mew_accent2, 0.10), transparent 42%), radial-gradient(ellipse at 4% 114%, alpha(@mew_accent3, 0.20), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_text, 0.08); }
.sidebar .section, .section-head { color: @mew_accent2; }
scale highlight, progressbar progress { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent3, 0.34); color: mix(@mew_accent3, @mew_text, 0.62); }
button.chipbtn.alt:hover { background: alpha(@mew_accent3, 0.58); }
"""},
    "serotonin": {"label": "Low Serotonin (rainy window: washed-out gray and blue)", "dark": True, "scene": "serotonin", "outline": True,
                  # nothing in it is quite white and nothing quite a color; only the covers keep theirs
                  "bg0": "#16151a", "bg1": "#1d1d22", "bg2": "#27272e", "bg3": "#36363e", "line": "#44454f",
                  "text": "#bec1c8", "dim": "#91939c", "accent": "#8a9cb1", "accent2": "#a28f9a", "accent3": "#5a5e6d", "accent_text": "#98a9bd", "heart": "#a587a6",
                  "fill": "#4b5566", "fill2": "#3f4454", "on_fill": "#cfd1d9",
                  "extra": """
window.mew { background-image: radial-gradient(ellipse at 84% -14%, alpha(@mew_accent, 0.09), transparent 48%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.11); }
.sidebar .section, .section-head { color: @mew_accent2; }
scale highlight { background-image: linear-gradient(90deg, @mew_accent3, @mew_accent); }
.notice { background: alpha(@mew_accent3, 0.28); border-color: alpha(@mew_accent, 0.32); }
.notice.warn { background: alpha(@mew_accent2, 0.20); border-color: alpha(@mew_accent2, 0.65); }
"""},
    "skyborn": {"label": "Skyborn (light: sky islands, cerulean and pale gold)", "dark": False, "scene": "skyborn", "outline": True,
                # a light theme kept as quiet as Parchment: its brightest surface stays well short of white. The light in the corner ends in its own
                # color at 0, not in 'transparent': that is black at 0, and on a light ground the way there shows as a gray patch
                "bg0": "#d3e3ef", "bg1": "#e4eff6", "bg2": "#caddea", "bg3": "#b2cadd", "line": "#9bb7cc",
                "text": "#1b2a3a", "dim": "#4d6073", "accent": "#1f6892", "accent2": "#7d5b22", "accent_text": "#175c86", "heart": "#74488f",
                "fill": "#2b739f", "fill2": "#215882", "on_fill": "#ffffff",
                "extra": """
window.mew { background-image: radial-gradient(ellipse at 90% -16%, alpha(#fdf4dc, 0.80), alpha(#eef6fb, 0.50) 26%, alpha(#eef6fb, 0) 56%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.18); }
.chip.alt, button.chipbtn.alt { background: alpha(@mew_accent, 0.13); color: @mew_accent_text; }
button.chipbtn.alt:hover { background: alpha(@mew_accent, 0.24); }
.sidebar .section, .section-head { color: @mew_accent2; }
.notice { background: alpha(@mew_accent, 0.14); border-color: alpha(@mew_accent, 0.42); }
.notice.warn { background: alpha(@mew_accent2, 0.16); border-color: alpha(@mew_accent2, 0.70); }
"""},
    "daybreak": {"label": "Daybreak (light, teal and violet)", "dark": False, "scene": "daybreak",
                 "bg0": "#f3f6ff", "bg1": "#ffffff", "bg2": "#e8edff", "bg3": "#d9e1ff", "line": "#c9d3f5",
                 "text": "#1a2040", "dim": "#5d668c", "accent": "#13a892", "accent2": "#7c4dff", "accent_text": "#0b7c6c",
                 "fill": "#0f8272", "fill2": "#0b6a63", "on_fill": "#ffffff"},
    "parchment": {"label": "Parchment (light: old paper, walnut and ink green)", "dark": False, "scene": "parchment",
                  "bg0": "#efe5d0", "bg1": "#f8f1e1", "bg2": "#eadfc8", "bg3": "#dccbaa", "line": "#cdb993",
                  "text": "#33271a", "dim": "#6e5d46", "accent": "#8d5e24", "accent2": "#4c6a54", "accent_text": "#7d5019", "heart": "#9c3b32",
                  "fill": "#90642d", "fill2": "#744c1f", "on_fill": "#fff8ea",
                  "extra": """
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.20); }
"""},
    "lavender": {"label": "Lavender (light: lilac field and honey)", "dark": False, "scene": "lavender",
                 "bg0": "#efedf8", "bg1": "#faf9fe", "bg2": "#e6e2f4", "bg3": "#d7d1ed", "line": "#c4bce0",
                 "text": "#2a2440", "dim": "#645c82", "accent": "#6a55b0", "accent2": "#94701f", "accent_text": "#5b469f", "heart": "#8d4a9e",
                 "fill": "#7360b5", "fill2": "#5a489b", "on_fill": "#ffffff",
                 "extra": """
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.14); }
"""},
}
# The themes that follow the cover. "follows" names the version (copycat.LEVELS): how deep the ground is. None is ever
# light: that does not depend on the cover. "two": the ground is in one color and everything that is highlighted in
# another (see copycat.pair). The colors here are those of no cover; set_tone() puts in the cover's.
# (Prowl and Pounce were "Copycat" and "Copycat Dusk" in 2.3. Their keys are the ones settings have saved, so they stay.)
_FOLLOW_EXTRA = """
window.mew { background-image: radial-gradient(ellipse at 90% -10%, alpha(@mew_accent, 0.09), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.13); }
"""
# With two colors, each keeps to its place: the glow in the corner is the ground's own color (the highlights' color over
# the ground's would mix to a gray or a brown), the thin edge of the panels and their headings are the highlights'.
_FOLLOW_EXTRA_TWO = """
window.mew { background-image: radial-gradient(ellipse at 90% -10%, alpha(@mew_accent2, 0.10), transparent 46%); }
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_accent, 0.16); }
.sidebar .section, .section-head { color: alpha(@mew_accent_text, 0.85); }
"""
for _k, _v, _two, _scene, _label in (("copycat", "dark", False, "copycat", "Copycat Prowl (one color from the cover that plays)"),
                                     ("copycatdusk", "dusk", False, "copycat-pounce", "Copycat Pounce (the same, a shade lighter)"),
                                     ("copycatcalico", "dark", True, "copycat-calico", "Copycat Calico (two colors: the cover's and a second)"),
                                     ("copycattabby", "dusk", True, "copycat-tabby", "Copycat Tabby (the same two, a shade lighter)")):
    THEMES[_k] = {"label": _label, "dark": True, "scene": _scene, "outline": True, "follows": _v, "two": _two,
                  "extra": _FOLLOW_EXTRA_TWO if _two else _FOLLOW_EXTRA, **copycat.palette(None, _v, _two)}
# What stand-in covers are drawn in under these themes: charcoal and silver of the theme's depth, whatever plays and
# whichever of the four it is (in the gold that the two-color themes have with nothing playing they would be tan tiles).
_REST = {k: {**t, **copycat.palette(None, t["follows"])} for k, t in THEMES.items() if t.get("follows")}
_tone = None

# Housecat takes its colors from the desktop (set_house). Flat and quiet like a desktop's own windows: no glow in the corner.
# "tint": the color in its picture that stands for the accent, which is put in its place (see picture).
_HOUSE_EXTRA = """
headerbar.top { background: transparent; }
.sidebar, .playerbar { box-shadow: inset 0 0 0 1px alpha(@mew_line, 0.55); }
"""
THEMES["housecat"] = {"label": "Housecat (your desktop's accent color, dark or light)", "dark": True, "scene": "housecat", "outline": True, "house": True,
                      "tint": "#8fa3b8", "extra": _HOUSE_EXTRA, **housecat.palette()}
_house = housecat.NOTHING

# Listed by the color a theme is built on, so that neighbors in the list look alike: the four that follow the cover, the
# one that follows the desktop, then blue, purple, red, brown and gold, gray, green; then the light ones.
GROUPS = (("copycat", "copycatdusk", "copycatcalico", "copycattabby"), ("housecat",), ("aurora", "observatory", "tidewater"), ("spell", "nebula", "geode", "wisteria", "synthwave"), ("forgehall", "redshift"), ("orchestra", "study", "darkparchment", "goldleaf"),
          ("chrome", "graffiti", "winterbirch", "serotonin", "witchinghour"), ("machinery", "deepwood"), ("skyborn", "daybreak", "lavender", "parchment"))
ORDER = [k for g in GROUPS for k in g]
RENAMED = {"sakura": "wisteria"}     # the pink theme became a purple one in 1.1


def canonical(name):
    name = RENAMED.get(name, name)
    return name if name in THEMES else "aurora"


def get(name):
    return THEMES[canonical(name)]


def follows(name):
    """Does this theme take its colors from the cover that plays?"""
    return bool(get(name).get("follows"))


def set_tone(tone):
    """Give the themes that follow the cover what the playing album's cover is like (copycat.tone), or None for no
    cover and for one without a color. True when their colors are different now."""
    global _tone
    tone = tuple(tone) if tone else None
    if tone == _tone:
        return False
    _tone = tone
    for t in THEMES.values():
        if t.get("follows"):
            t.update(copycat.palette(tone, t["follows"], t["two"]))
    return True


def tone():
    return _tone


def at_home(name):
    """Does this theme take its colors from the desktop?"""
    return bool(get(name).get("house"))


def set_house(look):
    """Give Housecat what the desktop looks like: (dark, accent, high contrast), see housecat.look. True when that is news."""
    global _house
    look = tuple(look) if look else housecat.NOTHING
    if look == _house:
        return False
    _house = look
    THEMES["housecat"].update(housecat.palette(look), dark=look[0], scene="housecat" if look[0] else "housecat-day")
    return True


def rgba_at_rest(name, key, a=1.0):
    """A color for stand-in covers: of a theme that follows the cover, its charcoal and silver (see _REST); of any other
    theme, its color."""
    h = _REST.get(canonical(name), get(name))[key].lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)


def _thumb(t):
    """How much of the text's color the slider of a scrollbar takes to be seen: as little as gives it a contrast of 3 to 1
    against the grounds it can lie on (what WCAG asks for a thing one has to find). Between a third and a little over a half."""
    ink, grounds = copycat.unhex(t["text"]), [copycat.unhex(t[k]) for k in ("bg1", "bg2")]
    for a in range(30, 80):
        if all(copycat.contrast([x * a / 100 + y * (1 - a / 100) for x, y in zip(ink, g)], g) >= 3.05 for g in grounds):
            return a / 100
    return 0.8


def css_colors(name):
    t = dict(get(name))
    t.setdefault("accent3", t["accent2"])      # a third color for the few themes that have one; elsewhere it is the second accent
    t.setdefault("accent_text", t["accent"])   # small text in the accent color; themes with a dark accent give it a lighter one
    t.setdefault("heart", t["accent2"])        # a heart that is given
    # fill, fill2, on_fill: the large buttons, from one corner to the other, and what is written on them. Quieter than the accent:
    # an area that size does not need to be as bright as a line of text to be seen.
    out = "".join(f"@define-color mew_{k} {v};\n" for k, v in t.items() if k not in ("label", "dark", "extra", "scene", "shade", "outline", "follows", "two", "house", "tint"))
    out += "@define-color mew_cover_heart " + ("@mew_heart" if t["dark"] else "mix(@mew_heart, white, 0.55)") + ";\n"      # it lies on a dark spot on the cover, in every theme
    a = _thumb(t)
    out += f"@define-color mew_thumb alpha(@mew_text, {a:.2f});\n@define-color mew_thumb_near alpha(@mew_text, {min(0.9, a + 0.09):.2f});\n"       # a scrollbar's slider, and the one where the pointer is
    return out + ("" if "knob" in t else "@define-color mew_knob " + ("mix(@mew_text, @mew_fill2, 0.38)" if t["dark"] else "@mew_fill") + ";\n")


SCENE = """.sidebar { background-image: url("%s"); background-repeat: no-repeat; background-position: bottom center; background-size: 100%% auto; }
"""


def picture(name, art_dir):
    """The theme's picture, as the bytes of an SVG. Housecat's has the desktop's accent color in it."""
    t = get(name)
    with open(os.path.join(art_dir, "themes", t["scene"] + ".svg"), "rb") as f:
        svg = f.read()
    return svg.replace(t["tint"].encode(), t["fill"].encode()) if t.get("tint") else svg


def extra_css(name, art_dir):
    """The theme's still picture along the foot of the side panel and its own few rules."""
    t = get(name)
    if t.get("tint"):
        where = "data:image/svg+xml;base64," + base64.b64encode(picture(name, art_dir)).decode()
    else:
        where = pathlib.Path(os.path.abspath(art_dir), "themes", t["scene"] + ".svg").as_uri()          # file:///home/..., file:///C:/...
    return SCENE % where + (OUTLINE if t.get("outline") else "") + t.get("extra", "")


def short(name):
    """'Aurora' from 'Aurora (deep space, mint and purple)'."""
    return get(name)["label"].split(" (")[0]


def tagline(name):
    return get(name)["label"].partition(" (")[2].rstrip(")")


def rgba(name, key, a=1.0):
    h = get(name)[key].lstrip("#")
    return (int(h[0:2], 16) / 255, int(h[2:4], 16) / 255, int(h[4:6], 16) / 255, a)


# ---- sizes: the side panel and the main area can each be shown larger or smaller
STEPS = {"main": (70, 80, 90, 100, 110, 125, 140, 160), "side": (80, 90, 100, 110, 125, 140)}
AREAS = {"main": ".content", "side": ".sidebar"}
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_SIZE = re.compile(r"(?:^|;)\s*(font-size|min-width|min-height|-gtk-icon-size):\s*(\d+(?:\.\d+)?)px")
_FIXED = ("window", "headerbar", "progressbar", "scrollbar", "separator", "tooltip", "scale", ".playerbar", "button.play-main", ".viz-")      # these keep their size


def step(area, now, d):
    """The next size up (d=1) or down (d=-1), or the same one at the end of the row."""
    st = STEPS[area]
    i = min(range(len(st)), key=lambda k: abs(st[k] - now))
    return st[max(0, min(len(st) - 1, i + d))]


def zoom_css(style, main=100, side=100):
    """Rules that repeat every size in the stylesheet for one area, larger or smaller. Nothing is written for an area at 100%."""
    out = []
    style = re.sub(r"/\*.*?\*/", "", style, flags=re.S)
    for area, pct in (("main", main), ("side", side)):
        if pct == 100:
            continue
        f, box = pct / 100, AREAS[area]
        out.append(f"{box} {{ font-size: {14 * f:.2f}px; }}")
        for sel, body in _RULE.findall(style):
            sizes = [(k, float(v)) for k, v in _SIZE.findall(body) if float(v) > 1]
            if not sizes:
                continue
            sels = [x.strip() for x in sel.split(",")]
            k_ = 1 + (f - 1) * (0.4 if f < 1 else 0.25) if sels == [".sidebar .section"] else f          # the small capitals over a group are wide as it is
            sels = [x[len(".sidebar "):] if x.startswith(".sidebar ") else x for x in sels if not x.startswith(_FIXED)]
            if sels:
                out.append(", ".join(f"{box} {x}" for x in sels) + " { " + " ".join(f"{k}: {v * k_:.2f}px;" for k, v in sizes) + " }")
    return "\n".join(out) + "\n"
