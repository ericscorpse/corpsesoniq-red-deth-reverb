# Where everything sits on the Red Deth panel.
#
# The plate is 1280x628 - exactly the MPC's screen - with the OLED cut into the upper left and
# open artwork to the right. Knob and soft-key positions are read off Eric's GIMP mockup; the
# OLED rectangle is measured off the plate itself (the longest run of near-black pixels), not
# estimated.

W, H = 1280, 628

# ---- the OLED --------------------------------------------------------------------------
# Measured: the black panel runs x 122..556, y 200..359. Widgets keep a small inset so the
# rounded bezel is never clipped.
OLED = (122, 200, 435, 160)

# ---- the knobs -------------------------------------------------------------------------
# A 2-3-2 stagger, as drawn in the mockup. The source art is 128 px and is used at native
# size: the MPC never rescales a film strip, so the bounds must equal the frame.
KNOB = 128
KNOB_FRAMES = 101
KNOB_SWEEP = 280.0          # degrees, swept clockwise from the source image's rest position

ROW_TOP = (("Mix", "MIX", 786, 115), ("Size", "SIZE", 983, 115))
ROW_MID = (("Rate", "RATE", 688, 273), ("Spread", "SPREAD", 885, 273),
           ("Drive", "DRIVE", 1082, 273))
ROW_BOT = (("Cutoff", "CUTOFF", 786, 428), ("Reso", "RESO", 983, 428))
KNOB_ROWS = (ROW_TOP, ROW_MID, ROW_BOT)

# ---- the soft keys ---------------------------------------------------------------------
# Four, in a row under the OLED and aligned to its left edge. Native 84x64 art.
KEY_W, KEY_H = 84, 64
KEY_Y = 365
KEY_X = (123, 233, 343, 453)
KEYS = (("Run", "RUN"), ("Bands", "SPLIT"), ("Grit", "GRIT"), ("Freeze", "FREEZE"))

# ---- inside the OLED -------------------------------------------------------------------
# Sixteen decay bars, sixteen grit dots beneath them, and a playhead running the full width.
# The bars are the sequence; the playhead is the only part that moves on its own.
STEPS = 16
BAR_X0, BAR_PITCH = 139, 25
BAR_Y, BAR_W, BAR_H = 210, 21, 96
BAR_FRAMES = 33

DOT_Y, DOT_H = 312, 12
DOT_FRAMES = 2

HEAD = (BAR_X0, 330, BAR_PITCH * (STEPS - 1) + BAR_W, 14)
HEAD_FRAMES = STEPS

LABEL_DY = 4
LABEL_H = 16


# ---- the STEPS tab ---------------------------------------------------------------------
# The sixteen decay steps, one per Q-Link, as tall bars across a dark page. Sixteen controls
# is exactly one full set of Q-Links, so the mapping is one knob per step with nothing left
# over - which is the whole reason this gets a tab of its own rather than sharing one.
BIG_W, BIG_H = 52, 300
BIG_X0, BIG_PITCH, BIG_Y = 48, 76, 150
BIG_FRAMES = 65

# ---- the SET tab -----------------------------------------------------------------------
# What is set once and left: the two controls the panel gave up to make room for the filter,
# plus the sequence length.
SET = (("Tone", "TONE", 300, 300), ("Output", "OUTPUT", 640, 300), ("Length", "LENGTH", 980, 300))


def components():
    """Every widget on the tab, as (kind, parameter, x, y, w, h)."""
    c = []
    for row in KNOB_ROWS:
        for _p, _cap, cx, cy in row:
            c.append(("knob", _p, cx - KNOB // 2, cy - KNOB // 2, KNOB, KNOB))
    for (p, _cap), x in zip(KEYS, KEY_X):
        c.append(("key", p, x, KEY_Y, KEY_W, KEY_H))
    for i in range(STEPS):
        x = BAR_X0 + i * BAR_PITCH
        c.append(("bar", "Step %d" % (i + 1), x, BAR_Y, BAR_W, BAR_H))
        c.append(("dot", "Grit %d" % (i + 1), x, DOT_Y, BAR_W, DOT_H))
    c.append(("head", "Pos", *HEAD))
    return c


def steps_components():
    c = []
    for i in range(STEPS):
        c.append(("big", "Step %d" % (i + 1), BIG_X0 + i * BIG_PITCH, BIG_Y, BIG_W, BIG_H))
    return c


def set_components():
    return [("knob", p, cx - KNOB // 2, cy - KNOB // 2, KNOB, KNOB) for p, _cap, cx, cy in SET]


def _rect(xs, ys, w, h, pad=12):
    x0, x1 = min(xs), max(xs) + w
    y0, y1 = min(ys), max(ys) + h
    return (x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad)


def _knob_bank(row):
    xs = [cx - KNOB // 2 for _p, _c, cx, _cy in row]
    ys = [cy - KNOB // 2 for _p, _c, _cx, cy in row]
    names = [p for p, _c, _cx, _cy in row] + [None] * (4 - len(row))
    return (_rect(xs, ys, KNOB, KNOB), names)


def _step_bank(lo):
    xs = [BIG_X0 + i * BIG_PITCH for i in range(lo, lo + 4)]
    return (_rect(xs, [BIG_Y], BIG_W, BIG_H, pad=8),
            ["Step %d" % (i + 1) for i in range(lo, lo + 4)])


TABS = [
    {
        "name": "DETH",
        "fn": 0,
        "banks": [
            _knob_bank(ROW_TOP),
            _knob_bank(ROW_MID),
            _knob_bank(ROW_BOT),
            (_rect(list(KEY_X), [KEY_Y], KEY_W, KEY_H), [p for p, _c in KEYS]),
        ],
        "components": "components",
        "bg": "bg.png",
    },
    {
        "name": "STEPS",
        "fn": 1,
        "banks": [_step_bank(0), _step_bank(4), _step_bank(8), _step_bank(12)],
        "components": "steps_components",
        "bg": "bg_steps.png",
    },
    {
        "name": "SET",
        "fn": 2,
        "banks": [(_rect([cx - KNOB // 2 for _p, _c, cx, _cy in SET],
                         [cy - KNOB // 2 for _p, _c, _cx, cy in SET], KNOB, KNOB),
                   [p for p, _c, _cx, _cy in SET] + [None])],
        "components": "set_components",
        "bg": "bg_set.png",
    },
]

FOCUSABLE = tuple([p for row in KNOB_ROWS for p, _c, _cx, _cy in row]
                  + [p for p, _c in KEYS])
