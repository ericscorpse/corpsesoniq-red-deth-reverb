#!/usr/bin/env python3
"""Builds Red Deth Reverb's MPC skin: skins/TUI.json, skins/Q-Links.json and every PNG.

The plate, the knob and the two button states are Eric's, generated with Gemini. The film
strips are made from them here: the knob by rotating the single source image, the key by
stacking the two states. Everything inside the OLED - the sixteen decay bars, the grit dots,
the playhead - is drawn from scratch.

The JSON machinery is the same as the Corpsecoil and EPS16 Plus skins', which is the part
worth recycling: custom component definitions, the data block that is fatal to omit, the knob
overlay copied verbatim from a skin known to load on hardware, and a bounds check that catches
a frame-size mismatch before it reaches the device.
"""

import json
import os

from PIL import Image, ImageDraw, ImageFont

import layout

HERE = os.path.dirname(os.path.abspath(__file__))
ART = os.path.join(HERE, "art")
OUT = os.path.join(os.path.dirname(HERE), "skins")

W, H = layout.W, layout.H
P = json.load(open(os.path.join(os.path.dirname(HERE), "build", "params.json")))
if isinstance(P, dict):
    P = P.get("params", P)
BYNAME = {p["name"]: p for p in P}

SS = 4
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# The plate's own palette: bone, dried blood, and the red of the wave.
BONE = (228, 219, 198)
BLOOD = (168, 32, 28)
EMBER = (226, 86, 54)
INK = (14, 11, 10)

# The display runs in its own colour, against the plate rather than with it. One constant,
# because this is the sort of thing that gets changed on a whim: set it to BLOOD for a panel
# that matches the wave, or to CYAN for one that cuts against it.
CYAN = (34, 205, 232)
OLED_INK = CYAN
OLED_DIM = tuple(int(c * 0.22) for c in OLED_INK)


def idx(name):
    if name not in BYNAME:
        raise SystemExit("layout names a parameter the plugin does not have: %r" % name)
    return BYNAME[name]["index"]


def steps(name):
    p = BYNAME.get(name)
    ch = p.get("choices") if p else None
    return list(ch) if ch else None


# ------------------------------------------------------------------ JSON machinery
def obj(*pairs):
    return dict(pairs)


def bounds(rect, focus="No", show="Show", when="Always"):
    return obj(("version", 1), ("acceptsHWFocus", focus), ("showWhenDataModelInvalid", show),
               ("whenVisible", when), ("boundsType", "Absolute"),
               ("bounds", "%d %d %d %d" % tuple(int(v) for v in rect)))


def entry(name, typ, data, rect, focus="No", when="Always"):
    return obj(("version", 2),
               ("componentData", obj(("version", 1), ("name", name), ("type", typ), ("data", data))),
               ("handle remapping", obj(("version", 1), ("map", []))),
               ("bounds", bounds(rect, focus, "Show", when)))


def action(on, handler, extra=""):
    return obj(("version", 1), ("onAction", on), ("handler", handler),
               ("handleName", "Data"), ("additionalData", extra))


def focus_entry(w, h):
    # Outline only. A translucent fill reads as a control being held down.
    return entry("focus", "Focus",
                 obj(("version", 1), ("backgroundColour", "00000000"), ("outlineColour", "ffd04030"),
                     ("backgroundInset", 2.0), ("outlineThickness", 2.0)),
                 (0, 0, w, h), when="WhenFocussed")


def component(actions, children, colour="0"):
    return obj(("version", 2), ("actions", actions),
               ("backgroundData", obj(("version", 1),
                                      ("focussed", obj(("version", 1), ("colour", colour), ("image", ""))),
                                      ("unfocussed", obj(("version", 1), ("colour", colour), ("image", ""))))),
               ("ignoreMousePresses", False), ("disableCoarseDataWheel", False),
               ("componentsData", children))


DEFS = {}


def use(name, make):
    if name not in DEFS:
        DEFS[name] = make()
    return name


def slot(param, comp, rect, focus="Yes"):
    """An instance of a custom component, bound to one parameter.

    The data block is the part that is easy to leave out and fatal to leave out: without it
    the whole TUI.json fails to parse and the plugin opens to a blank screen."""
    return obj(("version", 2),
               ("componentData", obj(("version", 1), ("name", param), ("type", comp),
                                     ("data", obj(("version", 1), ("handleName", "Data"))))),
               ("handle remapping", obj(("version", 1),
                                        ("map", [obj(("key", "Data"),
                                                     ("value", "Parameter %d" % idx(param)))]))),
               ("bounds", bounds(rect, focus)))


def strip_entry(param, image, frames, rect):
    """A film strip stepped by a parameter, with no input of its own - a readout, not a
    control. Used for everything inside the OLED."""
    return entry("s", "Image",
                 obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                     ("image", image), ("numFrames", frames),
                     ("handleName", "Parameter %d" % idx(param))),
                 rect)


# ------------------------------------------------------------------ the control kinds
def knob_comp(size):
    return use("knob_%d" % size, lambda: component(
        [action("Mouse Down", "Q-Link"),
         action("Double Click", "Show Overlay", "knob overlay")],
        [focus_entry(size, size),
         entry("k", "Knob", obj(("version", 2), ("knobType", "FilmStrip"),
                                ("filmStrip", "knob.png"), ("numFrames", layout.KNOB_FRAMES),
                                ("invert", False), ("handleName", "Data")),
               (0, 0, size, size))]))


def dot_comp(w, h):
    """A grit dot you can tap. The same button-group-of-one that drives the rockers: it flips
    the step between armed and clean, so the lane is edited where it is displayed instead of
    on a tab of its own."""
    return use("dot_%dx%d" % (w, h), lambda: component(
        [],
        [entry("lamp", "Image",
               obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                   ("image", "dot.png"), ("numFrames", 2), ("handleName", "Data")),
               (0, 0, w, h)),
         entry("hit", "Button",
               obj(("version", 2), ("onImage", "clear_%dx%d.png" % (w, h)),
                   ("offImage", "clear_%dx%d.png" % (w, h)),
                   ("buttonId", 1), ("numButtonsInGroup", 1), ("handleName", "Data"),
                   ("gestureBehaviour", "Instant")),
               (0, 0, w, h))]))


def big_comp(w, h):
    """A decay step on the STEPS tab: the bar itself is the control."""
    return use("big_%dx%d" % (w, h), lambda: component(
        [action("Mouse Down", "Q-Link"),
         action("Double Click", "Show Overlay", "knob overlay")],
        [focus_entry(w, h),
         entry("b", "Knob", obj(("version", 2), ("knobType", "FilmStrip"),
                                ("filmStrip", "bar_big.png"), ("numFrames", layout.BIG_FRAMES),
                                ("invert", False), ("handleName", "Data")),
               (0, 0, w, h))]))


def key_comp(w, h):
    """A rocker switch. A button group of one flips the parameter between its ends, which is
    what a two-position switch does; a group of two would set rather than toggle."""
    return use("key_%dx%d" % (w, h), lambda: component(
        [action("Mouse Down", "Q-Link")],
        [focus_entry(w, h),
         entry("rocker", "Image",
               obj(("version", 2), ("imageType", "FilmStrip"), ("colour", "0"),
                   ("image", "key.png"), ("numFrames", 2), ("handleName", "Data")),
               (0, 0, w, h)),
         entry("hit", "Button",
               obj(("version", 2), ("onImage", "clear_%dx%d.png" % (w, h)),
                   ("offImage", "clear_%dx%d.png" % (w, h)),
                   ("buttonId", 1), ("numButtonsInGroup", 1), ("handleName", "Data"),
                   ("gestureBehaviour", "Instant")),
               (0, 0, w, h))]))


# The knob overlay, copied verbatim from a skin known to load on hardware. It is a raw string
# and not a dict for one reason: the data block carries the key "version" twice, adjacent and
# first, and json.dumps cannot write a duplicate key. The firmware reads these positionally -
# scattering the two versions and omitting "actions" is what made Corpsecoil 1.2.0 open to a
# blank screen, because a definition the parser rejects takes the whole TUI.json down with it.
KNOB_OVERLAY = (
    '{"version": 2, "actions": [], "backgroundData": {"version": 1, "focussed": {"version": 1,'
    ' "colour": "0", "image": ""}, "unfocussed": {"version": 1, "colour": "0", "image": ""}},'
    ' "ignoreMousePresses": true, "disableCoarseDataWheel": false, "componentsData":'
    ' [{"version": 2, "componentData": {"version": 1, "name": "overlay", "type":'
    ' "KnobOverlay", "data": {"version": 2, "version": 1, "actions": [{"version": 1,'
    ' "onAction": "Focus Lost", "handler": "Focus Lost", "handleName": "Focus Lost",'
    ' "additionalData": ""}], "overlayType": "Knob With Header", "scaleType": "Linear",'
    ' "polarityType": "Unipolar", "showMinusSign": true, "handleName": "Data"}}, "handle'
    ' remapping": {"version": 1, "map": []}, "bounds": {"version": 1, "acceptsHWFocus": "Yes",'
    ' "showWhenDataModelInvalid": "Show", "whenVisible": "Always", "boundsType": "Absolute",'
    ' "bounds": "0 0 1280 800"}}]}'
)

CLEARS = {}


def tab_entries(tab):
    out = [entry("bg", "Image",
                 obj(("version", 2), ("imageType", "Regular"), ("colour", "0"),
                     ("image", tab["bg"])),
                 (0, 0, W, H))]
    for kind, p, x, y, w, h in getattr(layout, tab["components"])():
        if kind == "knob":
            out.append(slot(p, knob_comp(w), (x, y, w, h)))
        elif kind == "key":
            CLEARS[(w, h)] = True
            out.append(slot(p, key_comp(w, h), (x, y, w, h)))
        elif kind == "bar":
            out.append(strip_entry(p, "bar.png", layout.BAR_FRAMES, (x, y, w, h)))
        elif kind == "dot":
            CLEARS[(w, h)] = True
            out.append(slot(p, dot_comp(w, h), (x, y, w, h), focus="No"))
        elif kind == "head":
            out.append(strip_entry(p, "head.png", layout.HEAD_FRAMES, (x, y, w, h)))
        elif kind == "big":
            out.append(slot(p, big_comp(w, h), (x, y, w, h)))
        else:
            raise SystemExit("unknown control kind %r" % kind)
    return out


def write_tui():
    tabs = []
    for tab in layout.TABS:
        root = component([], tab_entries(tab), colour="ff0d0a09")
        tabs.append(obj(("version", 1), ("tabName", tab["name"]), ("fnKeyIndex", tab["fn"]),
                        ("fnKeySubIndex", 0), ("componentDefinition", root),
                        ("qlinkBoundsData", ["%d %d %d %d" % r for r, _ in tab["banks"]])))
    defs = [obj(("key", k), ("value", v)) for k, v in DEFS.items()]
    defs += [obj(("key", "knob overlay"), ("value", "@@KNOB@@"))]
    repl = []
    for p in P:
        st = steps(p["name"])
        if st:
            repl.append(obj(("key", "Parameter %d" % p["index"]), ("value", st)))
    page = obj(("pageData", obj(("version", 1),
                                ("componentDefinitions", obj(("version", 2), ("importFiles", []),
                                                             ("localComponentDefinitions", defs))),
                                ("replacementStrings", repl),
                                ("info", obj(("version", 1), ("type", "CompleteDescription"))),
                                ("tabs", tabs))))
    s = json.dumps(page, indent=1)
    assert s.count('"@@KNOB@@"') == 1
    s = s.replace('"@@KNOB@@"', KNOB_OVERLAY)
    open(os.path.join(OUT, "TUI.json"), "w").write(s + "\n")


def write_qlinks():
    """Sixteen knobs as four groups of four; the MPC highlights the group whose control you
    last touched. A slot left at -1 is a knob that does nothing."""
    maps = []
    for tab in layout.TABS:
        q = {n: -1 for n in range(1, 17)}
        for col, (_, names) in enumerate(tab["banks"]):
            for r, name in enumerate(names):
                if name:
                    q[13 + col - 4 * r] = idx(name)
        maps.append(obj(("Tab", tab["fn"] + 1), ("SubTab", 1), ("Bank Direction", "Column"),
                        ("Q-Links", obj(*[("Q-Link %d" % n, q[n]) for n in range(1, 17)]))))
    prog = [n for _, names in layout.TABS[0]["banks"] for n in names if n]
    pq = {n: -1 for n in range(1, 17)}
    for i, name in enumerate(prog[:16]):
        pq[13 + (i // 4) - 4 * (i % 4)] = idx(name)
    doc = obj(("version", 4), ("info", obj(("version", 1), ("type", "CompleteDescription"))),
              ("Screen Mode Q-Links", obj(("version", 4), ("map", maps))),
              ("Program Mode Q-Links", obj(*[("Q-Link %d" % n, pq[n]) for n in range(1, 17)])))
    json.dump(doc, open(os.path.join(OUT, "Q-Links.json"), "w"), indent=1)


# ------------------------------------------------------------------ the images
def knob_strip(path):
    """The knob is one 128 px image with its pointer already at the rest position, so the strip
    is that image rotated clockwise across the sweep. Rotating the whole knob rather than just
    the pointer is correct here: a real knob's whole body turns, and only the lighting stays
    put. The surround is transparent, so nothing is clipped at the corners."""
    src = Image.open(os.path.join(ART, "knob.png")).convert("RGBA")
    size = src.width
    big = src.resize((size * 2, size * 2), Image.LANCZOS)
    n = layout.KNOB_FRAMES
    strip = Image.new("RGBA", (size, size * n), (0, 0, 0, 0))
    for f in range(n):
        deg = layout.KNOB_SWEEP * (f / (n - 1.0))
        fr = big.rotate(-deg, resample=Image.BICUBIC, center=(size, size))
        strip.paste(fr.resize((size, size), Image.LANCZOS), (0, f * size))
    strip.save(path)


def key_strip(path):
    """Frame 0 is off, frame 1 is on, which is the order the parameter uses."""
    off = Image.open(os.path.join(ART, "button_off.png")).convert("RGBA")
    on = Image.open(os.path.join(ART, "button_on.png")).convert("RGBA")
    if off.size != on.size:
        raise SystemExit("button states differ in size: %s vs %s" % (off.size, on.size))
    w, h = off.size
    strip = Image.new("RGBA", (w, h * 2), (0, 0, 0, 0))
    strip.paste(off, (0, 0)); strip.paste(on, (0, h))
    strip.save(path)


def bar_strip(path, w, h, frames):
    """A decay bar. Lit from the bottom up, bone at the foot and running to the wave's red at
    the top, so a long decay reads hot at a glance."""
    s = 4
    strip = Image.new("RGBA", (w, h * frames), (0, 0, 0, 0))
    for f in range(frames):
        im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, w * s - 1, h * s - 1],
                    fill=tuple(int(c * 0.55) for c in OLED_DIM) + (255,))   # the empty track
        if f:
            lit = int(h * s * (f / (frames - 1.0)))
            for y in range(h * s - lit, h * s):
                t = 1.0 - (h * s - y) / float(max(lit, 1))
                col = tuple(int(BONE[i] + (OLED_INK[i] - BONE[i]) * (1.0 - t)) for i in range(3))
                d.line([(1, y), (w * s - 2, y)], fill=col + (255,))
        strip.paste(im.resize((w, h), Image.LANCZOS), (0, f * h))
    strip.save(path)


def dot_strip(path, w, h):
    """The grit lane: dark when the step is clean, ember when it is armed."""
    s = 4
    strip = Image.new("RGBA", (w, h * 2), (0, 0, 0, 0))
    for f in range(2):
        im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        pad = s * 2
        d.rounded_rectangle([pad, pad, w * s - pad, h * s - pad], radius=s * 3,
                            fill=(OLED_INK if f else OLED_DIM) + (255,))
        strip.paste(im.resize((w, h), Image.LANCZOS), (0, f * h))
    strip.save(path)


def head_strip(path, w, h, frames, pitch, bw):
    """The playhead: one frame per step, each marking a different column. This is the only
    thing on the panel that moves without being touched, so it is what makes the sequence look
    like a sequence rather than a bar chart."""
    s = 4
    strip = Image.new("RGBA", (w, h * frames), (0, 0, 0, 0))
    for f in range(frames):
        im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        # A dim rail the full width, so the bright marker reads as a position along it.
        d.rounded_rectangle([s, h * s // 2 - s, w * s - s, h * s // 2 + s], radius=s,
                            fill=OLED_DIM + (255,))
        x0 = f * pitch * s
        d.rounded_rectangle([x0 + s, s, x0 + (bw * s) - s, h * s - s], radius=s * 2,
                            fill=OLED_INK + (255,))
        strip.paste(im.resize((w, h), Image.LANCZOS), (0, f * h))
    strip.save(path)


def big_bar_strip(path, w, h, frames):
    """The STEPS tab's bars. Same bone-to-blood fill as the little ones in the OLED, so a step
    looks the same whichever page you are on."""
    s = 2
    strip = Image.new("RGBA", (w, h * frames), (0, 0, 0, 0))
    for f in range(frames):
        im = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        if f:
            lit = int(h * s * (f / (frames - 1.0)))
            for y in range(h * s - lit, h * s):
                t = 1.0 - (h * s - y) / float(max(lit, 1))
                col = tuple(int(BONE[i] + (OLED_INK[i] - BONE[i]) * (1.0 - t)) for i in range(3))
                d.line([(0, y), (w * s - 1, y)], fill=col + (255,))
        strip.paste(im.resize((w, h), Image.LANCZOS), (0, f * h))
    strip.save(path)


def clear_png(path, w, h):
    Image.new("RGBA", (w, h), (0, 0, 0, 0)).save(path)


def background():
    """Eric's plate, with captions added under the knobs and the soft keys. Nothing else is
    changed: the OLED is already a black cut-out and the widgets sit straight on it."""
    plate = Image.open(os.path.join(ART, "plate.png")).convert("RGBA")
    if plate.size != (W, H):
        raise SystemExit("plate.png is %dx%d, the screen is %dx%d"
                         % (plate.width, plate.height, W, H))
    d = ImageDraw.Draw(plate)
    font = ImageFont.truetype(FONT, 15)

    # The artwork behind the captions runs from pale sky through dark wave to the skeleton's
    # bone, so no single text colour survives all of it. Each caption gets its own dark pill,
    # drawn onto a transparent layer and composited so it stays translucent.
    pill = Image.new("RGBA", plate.size, (0, 0, 0, 0))
    pd = ImageDraw.Draw(pill)

    def caption(cx, y, text):
        box = d.textbbox((0, 0), text, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        x = cx - tw / 2
        pd.rounded_rectangle([x - 7, y - 3, x + tw + 7, y + th + 6], radius=8,
                             fill=(10, 7, 6, 165))
        pd.text((x, y), text, font=font, fill=BONE + (255,))

    for row in layout.KNOB_ROWS:
        for _p, cap, cx, cy in row:
            caption(cx, cy + layout.KNOB // 2 + layout.LABEL_DY, cap)
    for (_p, cap), x in zip(layout.KEYS, layout.KEY_X):
        caption(x + layout.KEY_W // 2, layout.KEY_Y + layout.KEY_H + layout.LABEL_DY, cap)
    return Image.alpha_composite(plate, pill)


def page_background(title, subtitle):
    """A dark page for the tabs that have no artwork of their own, built rather than borrowed:
    a strip cut from the plate tiles into visible seams, and the plate itself is far too busy
    to read controls against."""
    im = Image.new("RGBA", (W, H), (13, 10, 9, 255))
    d = ImageDraw.Draw(im)
    for y in range(H):                                    # a slow vertical lift, like the plate
        t = y / float(H)
        d.line([(0, y), (W, y)], fill=(int(13 + 16 * t), int(10 + 10 * t), int(9 + 9 * t), 255))
    d.rectangle([0, 0, W - 1, H - 1], outline=(52, 40, 37, 255), width=3)
    big = ImageFont.truetype(FONT, 30)
    small = ImageFont.truetype(FONT, 15)
    d.text((40, 42), title, font=big, fill=BLOOD)
    d.text((40, 82), subtitle, font=small, fill=(120, 104, 96))
    return im


def steps_background():
    im = page_background("STEP DECAY", "sixteen steps, one Q-Link each - the value is the decay in seconds")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 15)
    for i in range(layout.STEPS):
        x = layout.BIG_X0 + i * layout.BIG_PITCH
        d.rounded_rectangle([x - 3, layout.BIG_Y - 3, x + layout.BIG_W + 2,
                             layout.BIG_Y + layout.BIG_H + 2], radius=6,
                            fill=(22, 17, 16, 255), outline=(46, 35, 33, 255))
        lab = str(i + 1)
        box = d.textbbox((0, 0), lab, font=f)
        d.text((x + layout.BIG_W / 2 - (box[2] - box[0]) / 2,
                layout.BIG_Y + layout.BIG_H + 10), lab, font=f,
               fill=BONE if (i % 4 == 0) else (118, 102, 94))
    return im


def set_background():
    im = page_background("SET", "what the panel gave up to make room for the filter")
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 15)
    for _p, cap, cx, cy in layout.SET:
        box = d.textbbox((0, 0), cap, font=f)
        d.text((cx - (box[2] - box[0]) / 2, cy + layout.KNOB // 2 + layout.LABEL_DY),
               cap, font=f, fill=BONE)
    return im


def check_bounds():
    """Every film strip entry's bounds must equal its frame size. The firmware does not
    rescale, so a mismatch puts the picture somewhere other than where it was meant to go."""
    frames = {"knob": ("knob.png", layout.KNOB_FRAMES), "key": ("key.png", 2),
              "bar": ("bar.png", layout.BAR_FRAMES), "dot": ("dot.png", layout.DOT_FRAMES),
              "head": ("head.png", layout.HEAD_FRAMES),
              "big": ("bar_big.png", layout.BIG_FRAMES)}
    bad = []
    everything = [c for t in layout.TABS for c in getattr(layout, t["components"])()]
    for kind, p, x, y, w, h in everything:
        name, n = frames[kind]
        im = Image.open(os.path.join(OUT, name))
        if (im.width, im.height // n) != (w, h):
            bad.append("%s frame %dx%d but %s bounds %dx%d"
                       % (name, im.width, im.height // n, p, w, h))
        if x < 0 or y < 0 or x + w > W or y + h > H:
            bad.append("%s %s runs off the screen" % (kind, p))
    ox, oy, ow, oh = layout.OLED
    for kind, p, x, y, w, h in layout.components():
        if kind in ("bar", "dot", "head"):
            if x < ox or y < oy or x + w > ox + ow or y + h > oy + oh:
                bad.append("%s %s is outside the OLED" % (kind, p))
    for t in layout.TABS:
        bg = Image.open(os.path.join(OUT, t["bg"]))
        if bg.size != (W, H):
            bad.append("%s is %dx%d, the screen is %dx%d" % (t["bg"], bg.width, bg.height, W, H))
    if bad:
        raise SystemExit("bounds check failed:\n  " + "\n  ".join(dict.fromkeys(bad)))


def main():
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".png"):
            os.remove(os.path.join(OUT, f))

    background().save(os.path.join(OUT, "bg.png"))
    steps_background().save(os.path.join(OUT, "bg_steps.png"))
    set_background().save(os.path.join(OUT, "bg_set.png"))
    knob_strip(os.path.join(OUT, "knob.png"))
    key_strip(os.path.join(OUT, "key.png"))
    bar_strip(os.path.join(OUT, "bar.png"), layout.BAR_W, layout.BAR_H, layout.BAR_FRAMES)
    dot_strip(os.path.join(OUT, "dot.png"), layout.BAR_W, layout.DOT_H)
    head_strip(os.path.join(OUT, "head.png"), layout.HEAD[2], layout.HEAD[3],
               layout.HEAD_FRAMES, layout.BAR_PITCH, layout.BAR_W)
    big_bar_strip(os.path.join(OUT, "bar_big.png"), layout.BIG_W, layout.BIG_H,
                  layout.BIG_FRAMES)

    write_tui()
    for (w, h) in sorted(CLEARS):
        clear_png(os.path.join(OUT, "clear_%dx%d.png" % (w, h)), w, h)
    write_qlinks()
    check_bounds()

    n = len([f for f in os.listdir(OUT) if f.endswith(".png")])
    size = sum(os.path.getsize(os.path.join(OUT, f)) for f in os.listdir(OUT))
    print("skin written: %d images, %.1f MB, %d components"
          % (n, size / 1e6,
             sum(len(getattr(layout, t["components"])()) + 1 for t in layout.TABS)))


if __name__ == "__main__":
    main()
