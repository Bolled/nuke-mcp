"""Node-tree templates for common comp tasks (Nuke 13+, Python 3.7 compatible).

Usage inside Nuke:
    import mcp_templates
    mcp_templates.register_menus()                     # Templates menu + Tab search
    mcp_templates.build_greenscreen("IBK", "green")    # or build directly

Every template is a set of labelled backdrops laid out in columns. Nodes are
placed by their centres, so every link is vertical or horizontal (Dots turn
corners). Each build is one undo step.

Rebelway gizmos (DasGrain, DespillMadness, IBKColour_Stack, BlacksMatch) are
used when installed; otherwise stock Nuke nodes are used. Set
USE_GIZMOS = False to always use stock nodes.
"""

import nuke

USE_GIZMOS = True
KEYLIGHT_CLASS = "OFXuk.co.thefoundry.keylight.keylight_v201"
GS_METHODS = ["Keylight", "IBK"]
SCREENS = ["green", "blue"]
# Default light AOVs (Arnold names). Edit to match your renderer.
AOVS = ["diffuse", "specular", "transmission", "sss", "coat", "emission"]

COL = {
    "plate": 0x4B5E6DFF, "key": 0x3E7A4EFF, "cleanup": 0x6B6B3AFF,
    "despill": 0x5A4B7AFF, "combine": 0x4A4A4AFF, "edge": 0x7A5A3EFF,
    "comp": 0x3E5A7AFF, "write": 0x7A3E3EFF, "grain": 0x5E6B4BFF,
    "track": 0x3E6B7AFF, "cg": 0x6B4B6BFF,
}

# ---------------------------------------------------------------- layout
BLOCK_W = 340        # default backdrop width
TITLE_H = 70         # space for the backdrop title + hint
PAD = 30             # inner padding below the last row
ROW_GAP = 40         # vertical gap between rows inside a block
BLOCK_GAP = 60       # vertical gap between blocks in a column
COL_GAP = 120        # horizontal gap between columns
RAIL = 60            # distance of a side rail from a column edge
MID = BLOCK_W // 2   # centre line of a block (main flow)
SIDE_L = 75          # centre of a side node on the left
SIDE_R = 265         # centre of a side node on the right


def _node(cls, name):
    n = getattr(nuke.nodes, cls)()
    try:
        n.setName(name, uncollide=True)
    except TypeError:
        n.setName(name)
    return n


def _gizmo(cls, name):
    """Create a Rebelway gizmo if allowed and installed, else return None."""
    if not USE_GIZMOS:
        return None
    # createNode inserts after the selected node and rewires its outputs:
    # make sure nothing is selected so the gizmo is created unconnected.
    for sel in nuke.selectedNodes():
        sel.setSelected(False)
    try:
        n = nuke.createNode(cls, inpanel=False)
    except Exception:
        return None
    n.setSelected(False)
    for i in range(n.inputs()):
        n.setInput(i, None)
    try:
        n.setName(name, uncollide=True)
    except TypeError:
        n.setName(name)
    return n


def _set(n, **knobs):
    for k, v in knobs.items():
        if k in n.knobs():
            try:
                n[k].setValue(v)
            except Exception:
                pass
    return n


def _dot(name, src=None):
    d = _node("Dot", name)
    if src is not None:
        d.setInput(0, src)
    return d


def _size(n):
    """Node size; gizmos report 0 until drawn, so fall back to a standard node."""
    w, h = n.screenWidth(), n.screenHeight()
    if w <= 0 or h <= 0:
        w, h = (12, 12) if n.Class() == "Dot" else (81, 18)
    return w, h


def _place_center(n, cx, cy):
    w, h = _size(n)
    n.setXYpos(int(round(cx - w / 2.0)), int(round(cy - h / 2.0)))


def _center(n):
    w, h = _size(n)
    return n.xpos() + w / 2.0, n.ypos() + h / 2.0


def _block(x, y, title, hint, color, rows, width=BLOCK_W):
    """Place rows of (node, centre_x) inside a zone at (x, y); return (bottom, backdrop)."""
    cy = y + TITLE_H
    for row in rows:
        h = max(_size(n)[1] for n, _ in row)
        for n, cx in row:
            _place_center(n, x + cx, cy + h / 2.0)
        cy += h + ROW_GAP
    height = cy - ROW_GAP + PAD - y
    bd = nuke.nodes.BackdropNode(
        xpos=int(x), ypos=int(y), bdwidth=int(width), bdheight=int(height),
        tile_color=color, note_font_size=18,
        label='<center><b>%s</b></center><font size="2">%s</font>' % (title, hint),
    )
    try:
        bd.setName("BD_" + title.replace(" ", "_").replace("/", "_"), uncollide=True)
    except TypeError:
        pass
    return y + height, bd


class _Col(object):
    """A column of blocks stacked top to bottom."""

    def __init__(self, x, y, width=BLOCK_W):
        self.x, self.y, self.w = x, y, width
        self.bds = []

    def add(self, title, hint, color, rows):
        bottom, bd = _block(self.x, self.y, title, hint, color, rows, self.w)
        self.bds.append(bd)
        self.y = bottom + BLOCK_GAP
        return bd


def _origin():
    """Top-left for a new tree: to the right of everything in the script."""
    items = nuke.allNodes()
    if not items:
        return 0, 0
    right, top = None, None
    for n in items:
        w = int(n["bdwidth"].value()) if n.Class() == "BackdropNode" else n.screenWidth()
        r = n.xpos() + w
        right = r if right is None else max(right, r)
        top = n.ypos() if top is None else min(top, n.ypos())
    return right + 200, top


def _undoable(title, func, *args):
    for n in nuke.selectedNodes():
        n.setSelected(False)
    undo = nuke.Undo()
    undo.begin("Template: " + title)
    try:
        result = func(*args)
    finally:
        undo.end()
    for name in result.get("nodes", []):
        n = nuke.toNode(name)
        if n is not None:
            n.setSelected(True)
    return result


def _result(title, created, cols, gizmos):
    bds = []
    for c in cols:
        bds += c.bds
    return {"template": title, "nodes": [n.name() for n in created],
            "backdrops": [b.name() for b in bds], "gizmos_used": gizmos}


# ---------------------------------------------------------------- shared blocks
def _regrain(col, comp, rail_l_x, rail_l_top, rail_r_x, rail_r_top, created, gizmos):
    """REGRAIN block in `col`, fed by two vertical rails of Dots:
    left rail = degrained plate, right rail = original plate.
    DasGrain if available, else grain = plate - degrained, comp + grain."""
    das = _gizmo("DasGrain", "REGRAIN_DasGrain")
    if das is not None:
        gizmos.append("DasGrain")
        das.setInput(0, comp)                        # COMP
        l_dot = _dot("REGRAIN_degrained_in", rail_l_top)
        r_dot = _dot("REGRAIN_plate_in", rail_r_top)
        das.setInput(2, l_dot)                       # DEGRAINED_PLATE
        das.setInput(1, r_dot)                       # PLATE
        col.add("REGRAIN", "DasGrain: Analyse on a flat area<br>check Adjust tab", COL["grain"],
                [[(das, MID)]])
        cy = _center(das)[1]
        _place_center(l_dot, rail_l_x, cy)
        _place_center(r_dot, rail_r_x, cy)
        created += [das, l_dot, r_dot]
        return das
    extract = _set(_node("Merge2", "REGRAIN_extract"), operation="from")
    l_dot = _dot("REGRAIN_degrained_in", rail_l_top)
    r_dot = _dot("REGRAIN_plate_in", rail_r_top)
    extract.setInput(0, r_dot)                       # B = plate
    extract.setInput(1, l_dot)                       # A = degrained  -> B - A = grain
    g_dot = _dot("REGRAIN_grain", extract)
    plus = _set(_node("Merge2", "REGRAIN_plus"), operation="plus")
    plus.setInput(0, comp)                           # B = comp
    plus.setInput(1, g_dot)                          # A = grain
    col.add("REGRAIN", "grain = plate - degrained<br>added back on top of the comp", COL["grain"],
            [[(extract, SIDE_R)], [(plus, MID), (g_dot, SIDE_R)]])
    cy = _center(extract)[1]
    _place_center(l_dot, rail_l_x, cy)
    _place_center(r_dot, rail_r_x, cy)
    created += [extract, l_dot, r_dot, g_dot, plus]
    return plus


def _denoise_node(name):
    n = _node("Denoise2", name)
    return n


# ---------------------------------------------------------------- GREENSCREEN
def _key_keylight(src, screen, gizmos):
    k = _node(KEYLIGHT_CLASS, "KEY_Keylight")
    k.setInput(0, src)                               # Source
    try:
        k["show"].setValue("Final Result")
        k["screenColour"].setValue([0.0, 0.6, 0.0] if screen == "green" else [0.0, 0.0, 0.6])
    except Exception:
        pass
    hint = "pick screenColour - view Screen Matte<br>then Clip Black / Clip White"
    return k, [[(k, SIDE_R)]], hint


def _key_ibk(src, screen, gizmos):
    d_r = _dot("KEY_dot_fg", src)
    d_l = _dot("KEY_dot_colour", d_r)
    col = _gizmo("IBKColour_Stack", "KEY_IBKColour_Stack")
    if col is not None:
        gizmos.append("IBKColour_Stack")
        _set(col, masterscreentype="Green" if screen == "green" else "Blue")
        tip = "IBKColour_Stack: number of stacks, size"
    else:
        col = _set(_node("IBKColourV3", "KEY_IBKColour"), screen_type=screen)
        tip = "IBKColour: darks/lights, size/erode"
    col.setInput(0, d_l)
    giz = _node("IBKGizmoV3", "KEY_IBKGizmo")
    giz.setInput(0, d_r)                             # fg
    giz.setInput(1, col)                             # c (clean plate)
    _set(giz, st="C-green" if screen == "green" else "C-blue")
    hint = tip + "<br>IBKGizmo: red weight, b/g weight"
    return giz, [[(d_l, SIDE_L), (d_r, SIDE_R)], [(col, SIDE_L), (giz, SIDE_R)]], hint


KEY_BUILDERS = {"Keylight": _key_keylight, "IBK": _key_ibk}


def _despill(screen, gizmos):
    d = _gizmo("DespillMadness", "DESPILL_DespillMadness")
    if d is not None:
        gizmos.append("DespillMadness")
        _set(d, screenType=screen)
        return d, "DespillMadness: algorithm, limit %"
    if screen == "blue":
        ex = {"expr0": "r", "expr1": "g", "expr2": "b > (r+g)/2 ? (r+g)/2 : b", "expr3": "a"}
    else:
        ex = {"expr0": "r", "expr1": "g > (r+b)/2 ? (r+b)/2 : g", "expr2": "b", "expr3": "a"}
    return _set(_node("Expression", "DESPILL_%s" % screen), **ex), "limit %s to avg of the others" % screen


def build_greenscreen(method="Keylight", screen="green"):
    """Keying tree. method: 'Keylight' | 'IBK'; screen: 'green' | 'blue'."""
    if method not in KEY_BUILDERS:
        raise ValueError("Unknown method %r, use one of %s" % (method, GS_METHODS))
    if screen not in SCREENS:
        raise ValueError("Unknown screen %r, use one of %s" % (screen, SCREENS))
    return _undoable("Greenscreen %s (%s)" % (method, screen), _build_greenscreen, method, screen)


def _build_greenscreen(method, screen):
    gizmos = []
    ox, oy = _origin()
    left = _Col(ox, oy)
    main = _Col(ox + BLOCK_W + COL_GAP, oy)

    fg = _node("Read", "PLATE_FG")
    plate = _dot("PLATE_dot", fg)
    to_key = _dot("PLATE_to_key", plate)
    key_out, key_rows, key_hint = KEY_BUILDERS[method](to_key, screen, gizmos)

    erode = _set(_node("FilterErode", "MATTE_choke"), size=0.0)
    erode.setInput(0, key_out)
    core_r = _set(_node("Roto", "MATTE_core_roto"), output="alpha")
    core = _set(_node("ChannelMerge", "MATTE_core_max"), operation="max")
    core.setInput(0, erode)
    core.setInput(1, core_r)
    garb_r = _set(_node("Roto", "MATTE_garbage_roto"), output="alpha")
    garb = _set(_node("ChannelMerge", "MATTE_garbage_stencil"), operation="stencil")
    garb.setInput(0, core)
    garb.setInput(1, garb_r)
    to_comb = _dot("MATTE_to_combine", garb)

    desp, desp_hint = _despill(screen, gizmos)
    desp.setInput(0, plate)
    cp = _set(_node("Copy", "COMBINE_alpha"), from0="rgba.alpha", to0="rgba.alpha")
    cp.setInput(0, desp)
    cp.setInput(1, to_comb)
    eb = _set(_node("EdgeBlur", "EDGE_blur"), size=2.0)
    eb.setInput(0, cp)
    pm = _node("Premult", "EDGE_premult")
    pm.setInput(0, eb)
    bg = _node("Read", "COMP_BG")
    bg_dot = _dot("COMP_bg_dot", bg)
    over = _set(_node("Merge2", "COMP_over"), operation="over")
    over.setInput(0, bg_dot)
    over.setInput(1, pm)
    wr = _node("Write", "WRITE_comp")
    wr.setInput(0, over)

    created = [fg, plate, to_key] + [n for row in key_rows for n, _ in row] + \
              [erode, core_r, core, garb_r, garb, to_comb, desp, cp, eb, pm, bg, bg_dot, over, wr]

    main.add("PLATE", "read your %sscreen plate" % screen, COL["plate"], [[(fg, MID)], [(plate, MID)]])
    _place_center(to_key, left.x + SIDE_R, _center(plate)[1])
    left.y = main.y
    left.add("KEY %s" % method, key_hint, COL["key"], key_rows)
    left.add("MATTE CLEANUP", "choke edge - core roto: holes<br>garbage roto: draw over junk",
             COL["cleanup"], [[(erode, SIDE_R)], [(core_r, SIDE_L), (core, SIDE_R)],
                              [(garb_r, SIDE_L), (garb, SIDE_R)]])
    main.add("DESPILL", desp_hint, COL["despill"], [[(desp, MID)]])
    main.y = max(left.y, main.y)
    main.add("COMBINE", "despilled RGB + clean alpha", COL["combine"], [[(cp, MID)]])
    _place_center(to_comb, left.x + SIDE_R, _center(cp)[1])
    main.add("EDGE", "EdgeBlur size 1-3", COL["edge"], [[(eb, MID)], [(pm, MID)]])
    main.add("COMP", "read your background", COL["comp"], [[(bg, SIDE_R)], [(over, MID), (bg_dot, SIDE_R)]])
    main.add("WRITE", "set path and file type", COL["write"], [[(wr, MID)]])
    return _result("Greenscreen %s %s" % (method, screen), created, [left, main], gizmos)


# ---------------------------------------------------------------- CLEANUP
def build_cleanup():
    """Paint-out with a tracked clean-plate patch (Foundry clean plate workflow):
    degrain -> track -> hold a frame and paint it clean -> match-move the patch
    -> merge through a soft roto -> regrain."""
    return _undoable("Cleanup paint-out", _build_cleanup)


def _build_cleanup():
    gizmos = []
    ox, oy = _origin()
    left = _Col(ox, oy)
    mx = ox + BLOCK_W + COL_GAP
    main = _Col(mx, oy)
    rail_l = mx - COL_GAP // 2
    rail_r = mx + BLOCK_W + RAIL

    fg = _node("Read", "PLATE_src")
    plate = _dot("PLATE_dot", fg)
    rail_r_top = _dot("PLATE_to_regrain", plate)
    den = _denoise_node("DENOISE_plate")
    den.setInput(0, plate)
    den_dot = _dot("DENOISE_dot", den)
    rail_l_top = _dot("DENOISE_to_regrain", den_dot)
    base = _dot("BASE_dot", rail_l_top)

    tr = _set(_node("Tracker4", "TRACK_tracker"), transform="none")
    tr.setInput(0, den_dot)
    hold = _node("FrameHold", "CLEAN_hold")
    hold.setInput(0, tr)
    try:
        hold["first_frame"].setExpression("%s.reference_frame" % tr.name())
    except Exception:
        pass
    paint = _node("RotoPaint", "CLEAN_paint")
    paint.setInput(0, hold)
    mm = _node("Transform", "MATCHMOVE_patch")
    mm.setInput(0, paint)
    for knob in ("translate", "rotate", "scale", "center"):
        try:
            mm[knob].setExpression("%s.%s" % (tr.name(), knob))
        except Exception:
            pass
    patch = _dot("PATCH_to_merge", mm)

    roto = _set(_node("Roto", "MASK_roto"), output="alpha")
    soft = _set(_node("Blur", "MASK_feather"), size=10.0, channels="alpha")
    soft.setInput(0, roto)
    m_dot = _dot("MASK_dot", soft)
    merge = _set(_node("Merge2", "COMBINE_patch"), operation="over")
    merge.setInput(0, base)                          # B = degrained plate
    merge.setInput(1, patch)                         # A = patch
    merge.setInput(2, m_dot)                         # mask

    created = [fg, plate, rail_r_top, den, den_dot, rail_l_top, base, tr, hold, paint, mm, patch,
               roto, soft, m_dot, merge]

    left.add("PLATE", "read the plate", COL["plate"], [[(fg, SIDE_R)], [(plate, SIDE_R)]])
    _place_center(rail_r_top, rail_r, _center(plate)[1])
    left.add("DENOISE", "Denoise2: analyse noise on a flat area<br>work on the degrained plate",
             COL["grain"], [[(den, SIDE_R)], [(den_dot, SIDE_R)]])
    y_den = _center(den_dot)[1]
    _place_center(rail_l_top, rail_l, y_den)
    _place_center(base, mx + MID, y_den)
    main.y = left.y
    left.add("TRACK", "track a feature next to the object<br>set reference frame", COL["track"],
             [[(tr, SIDE_R)]])
    left.add("CLEAN FRAME", "frame = tracker reference frame<br>paint the object out here",
             COL["cleanup"], [[(hold, SIDE_R)], [(paint, SIDE_R)]])
    left.add("MATCHMOVE", "linked to the tracker<br>patch follows the plate", COL["track"],
             [[(mm, SIDE_R)]])
    main.y = max(left.y, main.y)
    main.add("COMBINE", "draw MASK_roto around the patch<br>feather with MASK_feather", COL["combine"],
             [[(roto, SIDE_R)], [(soft, SIDE_R)], [(merge, MID), (m_dot, SIDE_R)]])
    _place_center(patch, left.x + SIDE_R, _center(merge)[1])
    out = _regrain(main, merge, rail_l, rail_l_top, rail_r, rail_r_top, created, gizmos)
    wr = _node("Write", "WRITE_cleanup")
    wr.setInput(0, out)
    created.append(wr)
    main.add("WRITE", "set path and file type", COL["write"], [[(wr, MID)]])
    return _result("Cleanup", created, [left, main], gizmos)


# ---------------------------------------------------------------- REGRAIN
def build_regrain():
    """Regrain a degrained comp with the grain of the original plate."""
    return _undoable("Regrain", _build_regrain)


def _build_regrain():
    gizmos = []
    ox, oy = _origin()
    left = _Col(ox, oy)
    mx = ox + BLOCK_W + COL_GAP
    main = _Col(mx, oy)
    rail_l = mx - COL_GAP // 2
    rail_r = mx + BLOCK_W + RAIL

    plate_r = _node("Read", "PLATE_original")
    plate = _dot("PLATE_dot", plate_r)
    rail_r_top = _dot("PLATE_to_regrain", plate)
    den = _denoise_node("DENOISE_plate")
    den.setInput(0, plate)
    den_dot = _dot("DENOISE_dot", den)
    rail_l_top = _dot("DENOISE_to_regrain", den_dot)
    comp = _node("Read", "COMP_degrained")
    created = [plate_r, plate, rail_r_top, den, den_dot, rail_l_top, comp]

    left.add("PLATE", "original plate with grain", COL["plate"], [[(plate_r, SIDE_R)], [(plate, SIDE_R)]])
    _place_center(rail_r_top, rail_r, _center(plate)[1])
    main.y = left.y
    left.add("DENOISE", "degrained plate<br>(or read the one used for the comp)", COL["grain"],
             [[(den, SIDE_R)], [(den_dot, SIDE_R)]])
    _place_center(rail_l_top, rail_l, _center(den_dot)[1])
    main.add("COMP", "read the degrained comp", COL["comp"], [[(comp, MID)]])
    main.y = max(main.y, left.y)
    out = _regrain(main, comp, rail_l, rail_l_top, rail_r, rail_r_top, created, gizmos)
    wr = _node("Write", "WRITE_regrain")
    wr.setInput(0, out)
    created.append(wr)
    main.add("WRITE", "set path and file type", COL["write"], [[(wr, MID)]])
    return _result("Regrain", created, [left, main], gizmos)


# ---------------------------------------------------------------- CG AOV REBUILD
def _ensure_layer(name):
    try:
        nuke.Layer(name, ["%s.red" % name, "%s.green" % name, "%s.blue" % name])
    except Exception:
        pass


def build_aov_rebuild(aovs=None):
    """Rebuild a CG beauty from light AOVs: split -> grade each -> plus back -> check."""
    return _undoable("CG AOV rebuild", _build_aov_rebuild, list(aovs or AOVS))


def _build_aov_rebuild(aovs):
    gizmos = []
    step = 170
    width = max(BLOCK_W, len(aovs) * step + 30)
    cx = [100 + i * step for i in range(len(aovs))]
    ox, oy = _origin()
    col = _Col(ox, oy, width)
    rail = width + RAIL

    rd = _node("Read", "CG_read")
    rd_dot = _dot("CG_dot", rd)
    rail_top = _dot("CG_to_check", rd_dot)
    created = [rd, rd_dot, rail_top]

    split_dots, shuf, grades = [], [], []
    prev = rd_dot
    for i, aov in enumerate(aovs):
        _ensure_layer(aov)
        d = _dot("AOV_%s_dot" % aov, prev)      # first one hangs under CG_dot
        s = _node("Shuffle", "AOV_%s" % aov)
        _set(s, **{"in": aov})
        s.setInput(0, d)
        g = _node("Grade", "GRADE_%s" % aov)
        g.setInput(0, s)
        split_dots.append(d)
        prev = d
        shuf.append(s)
        grades.append(g)
    created += split_dots + shuf + grades

    merges, in_dots = [], []
    pipe = grades[0]
    for i in range(1, len(aovs)):
        d = _dot("REBUILD_%s_in" % aovs[i], grades[i])
        m = _set(_node("Merge2", "REBUILD_plus_%s" % aovs[i]), operation="plus")
        m.setInput(0, pipe)
        m.setInput(1, d)
        merges.append(m)
        in_dots.append(d)
        pipe = m
    created += in_dots + merges

    pipe_dot = _dot("CHECK_pipe", pipe)
    r_diff = _dot("CHECK_orig_diff", rail_top)
    diff = _set(_node("Merge2", "CHECK_difference"), operation="difference")
    diff.setInput(0, r_diff)                          # B = original beauty
    diff.setInput(1, pipe_dot)                        # A = rebuild
    r_cp = _dot("CHECK_orig_alpha", r_diff)
    cp = _set(_node("Copy", "CHECK_copy_alpha"), from0="rgba.alpha", to0="rgba.alpha")
    cp.setInput(0, pipe_dot)
    cp.setInput(1, r_cp)
    pm = _node("Premult", "CHECK_premult")
    pm.setInput(0, cp)
    wr = _node("Write", "WRITE_cg")
    wr.setInput(0, pm)
    created += [pipe_dot, r_diff, diff, r_cp, cp, pm, wr]

    col.add("CG READ", "multichannel EXR with light AOVs", COL["cg"], [[(rd, cx[0])], [(rd_dot, cx[0])]])
    _place_center(rail_top, ox + rail, _center(rd_dot)[1])
    row0 = [(d, cx[i]) for i, d in enumerate(split_dots)]
    rows = ([row0] if row0 else []) + [[(s, cx[i]) for i, s in enumerate(shuf)],
                                        [(g, cx[i]) for i, g in enumerate(grades)]]
    col.add("AOV SPLIT", "edit AOVS in mcp_templates.py to match your renderer<br>grade each pass",
            COL["key"], rows)
    if merges:
        col.add("REBUILD", "passes added back together (plus)", COL["combine"],
                [[(m, cx[0]), (in_dots[i], cx[i + 1])] for i, m in enumerate(merges)])
    col.add("CHECK", "difference must be black with neutral grades<br>alpha from the original beauty",
            COL["edge"], [[(pipe_dot, cx[0]), (diff, cx[1] if len(cx) > 1 else cx[0] + step)],
                          [(cp, cx[0])], [(pm, cx[0])]])
    _place_center(r_diff, ox + rail, _center(diff)[1])
    _place_center(r_cp, ox + rail, _center(cp)[1])
    col.add("WRITE", "set path and file type", COL["write"], [[(wr, cx[0])]])
    return _result("CG AOV rebuild", created, [col], gizmos)


# ---------------------------------------------------------------- EDGE INTEGRATION
def build_edge_integration():
    """Sit a premultiplied FG into a BG: edge extend -> blacks match -> light wrap -> over."""
    return _undoable("Edge integration", _build_edge_integration)


def _build_edge_integration():
    gizmos = []
    ox, oy = _origin()
    left = _Col(ox, oy)
    main = _Col(ox + BLOCK_W + COL_GAP, oy)

    bg = _node("Read", "BG_read")
    bg_dot = _dot("BG_dot", bg)
    fg = _node("Read", "FG_premult")
    ee = _set(_node("EdgeExtend", "EDGE_extend"), sourceIsPremultiplied=True)
    ee.setInput(0, fg)
    created = [bg, bg_dot, fg, ee]

    bm = _gizmo("BlacksMatch", "MATCH_BlacksMatch")
    bm_in = None
    if bm is not None:
        gizmos.append("BlacksMatch")
        bm.setInput(0, ee)
        bm_in = _dot("BG_to_blacks", bg_dot)
        bm.setInput(1, bm_in)                         # InputBlackColor = BG
        match_hint = "BlacksMatch: samples blacks from the BG"
        created += [bm, bm_in]
    else:
        bm = _node("Grade", "MATCH_grade")
        bm.setInput(0, ee)
        match_hint = "Grade: match blackpoint / whitepoint to BG"
        created.append(bm)
    lw = _node("LightWrap", "WRAP_lightwrap")
    lw_in = _dot("BG_to_wrap", bm_in if bm_in is not None else bg_dot)
    lw.setInput(0, bm)                                # A = FG
    lw.setInput(1, lw_in)                             # B = BG
    ov_in = _dot("BG_to_over", lw_in)
    over = _set(_node("Merge2", "COMP_over"), operation="over")
    over.setInput(0, ov_in)                           # B = BG
    over.setInput(1, lw)                              # A = FG
    wr = _node("Write", "WRITE_integration")
    wr.setInput(0, over)
    created += [lw, lw_in, ov_in, over, wr]

    left.add("BG", "read the background", COL["comp"], [[(bg, SIDE_R)], [(bg_dot, SIDE_R)]])
    main.add("FG", "premultiplied foreground", COL["plate"], [[(fg, MID)]])
    main.add("EDGE EXTEND", "erode / detail amount<br>pushes edge colour outward", COL["edge"], [[(ee, MID)]])
    main.y = max(main.y, left.y)
    main.add("BLACKS / WHITES", match_hint, COL["despill"], [[(bm, MID)]])
    if bm_in is not None:
        _place_center(bm_in, left.x + SIDE_R, _center(bm)[1])
    main.add("LIGHT WRAP", "raise Intensity, Diffuse = spread", COL["key"], [[(lw, MID)]])
    _place_center(lw_in, left.x + SIDE_R, _center(lw)[1])
    main.add("COMP", "FG over BG", COL["comp"], [[(over, MID)]])
    _place_center(ov_in, left.x + SIDE_R, _center(over)[1])
    main.add("WRITE", "set path and file type", COL["write"], [[(wr, MID)]])
    return _result("Edge integration", created, [left, main], gizmos)


# ---------------------------------------------------------------- registry
# One entry per menu item: (menu path, python call). Add a line to add a template.
TEMPLATES = [
    ("Greenscreen/Keylight - green screen", "build_greenscreen('Keylight', 'green')"),
    ("Greenscreen/IBK - green screen", "build_greenscreen('IBK', 'green')"),
    ("Greenscreen/Keylight - blue screen", "build_greenscreen('Keylight', 'blue')"),
    ("Greenscreen/IBK - blue screen", "build_greenscreen('IBK', 'blue')"),
    ("Cleanup/Paint-out (tracked clean plate)", "build_cleanup()"),
    ("CG/AOV rebuild", "build_aov_rebuild()"),
    ("Grain/Regrain", "build_regrain()"),
    ("Integration/Edge integration (wrap, blacks)", "build_edge_integration()"),
]

MENU_NAME = "Templates"


def register_menus():
    """Templates menu in the top menu bar and the Nodes toolbar (also in Tab search)."""
    for root_name, icon in (("Nuke", None), ("Nodes", "Keyer.png")):
        root = nuke.menu(root_name)
        if root is None:
            continue
        old = root.findItem(MENU_NAME)
        if old is not None:
            try:
                old.clearMenu()
            except Exception:
                pass
        top = root.addMenu(MENU_NAME, icon=icon) if icon else root.addMenu(MENU_NAME)
        for path, call in TEMPLATES:
            top.addCommand(path, "import mcp_templates; mcp_templates.%s" % call)
        top.addSeparator()
        top.addCommand("Template Panel...", "import mcp_templates; mcp_templates.show_panel()")


# ---------------------------------------------------------------- panel
def show_panel():
    import nukescripts
    labels = [path.replace("/", "  >  ") for path, _ in TEMPLATES]

    class _Panel(nukescripts.PythonPanel):
        def __init__(self):
            nukescripts.PythonPanel.__init__(self, "Templates")
            self.tpl = nuke.Enumeration_Knob("template", "Template", labels)
            self.addKnob(self.tpl)

    p = _Panel()
    if p.showModalDialog():
        call = TEMPLATES[labels.index(p.tpl.value())][1]
        return eval(call, globals())
