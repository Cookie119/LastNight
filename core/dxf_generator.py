"""
dxf_generator.py  v3.1
-----------------------
Aligned with math_engine.py v9.1 honeycomb output.

Changes from v3.0:
  - Reads room["type"] for fixture detection (not just name substring)
  - Handles room["label"] for display alongside room["name"]  
  - Handles room["is_circulation"] flag from engine
  - Door/window geometry reads exact fields from engine output
  - Corridor gets wall lines but no label/dimensions/fixtures
  - Foyer gets label + main entrance door drawn differently
  - External wall detection uses room["external_walls"] dict
  - House outline drawn from actual room perimeters (honeycomb shape)
  - Robust fallbacks for missing fields
  - Title block reads csp score
  - Room dimension labels inside each room (w × d)
"""

import os
import sys
import math

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from core.math_engine import process_plan

try:
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    EZDXF_AVAILABLE = True
except ImportError:
    EZDXF_AVAILABLE = False
    print("ezdxf not installed. Run: pip install ezdxf")

# ══════════════════════════════════════════════════════════════════════════
# LAYER DEFINITIONS
# ══════════════════════════════════════════════════════════════════════════

LAYERS = {
    "A-PLOT":       {"color": 8,   "lw": 50},
    "A-SETB":       {"color": 8,   "lw": 25},
    "A-WALL-EXT":   {"color": 7,   "lw": 100},
    "A-WALL-INT":   {"color": 7,   "lw": 50},
    "A-WALL-HATCH": {"color": 254, "lw": 15},
    "A-DOOR":       {"color": 4,   "lw": 30},
    "A-DOOR-MAIN":  {"color": 6,   "lw": 40},
    "A-GLAZ":       {"color": 4,   "lw": 25},
    "A-ROOM-LABL":  {"color": 7,   "lw": 15},
    "A-AREA-LABL":  {"color": 8,   "lw": 15},
    "A-DIM-LABL":   {"color": 9,   "lw": 15},
    "A-DIMS":       {"color": 8,   "lw": 18},
    "A-ZONE":       {"color": 8,   "lw": 20},
    "A-FIXT":       {"color": 5,   "lw": 25},
    "A-NORTH":      {"color": 7,   "lw": 35},
    "A-TTLB":       {"color": 7,   "lw": 50},
    "A-CIRC":       {"color": 9,   "lw": 20},
}

INT_WALL_T = 0.15   # internal wall half-thickness drawn as double line
EXT_WALL_T = 0.23   # default external wall thickness


# ══════════════════════════════════════════════════════════════════════════
# FIELD HELPERS — safely read engine output
# ══════════════════════════════════════════════════════════════════════════

def _room_x(room):
    return round(room.get("x", 0), 4)

def _room_y(room):
    return round(room.get("y", 0), 4)

def _room_w(room):
    return round(room.get("width", 0), 4)

def _room_d(room):
    return round(room.get("depth", room.get("height", 0)), 4)

def _room_x2(room):
    return round(_room_x(room) + _room_w(room), 4)

def _room_y2(room):
    return round(_room_y(room) + _room_d(room), 4)

def _room_cx(room):
    return round(_room_x(room) + _room_w(room) / 2, 4)

def _room_cy(room):
    return round(_room_y(room) + _room_d(room) / 2, 4)

def _room_area(room):
    return room.get("area", round(_room_w(room) * _room_d(room), 2))

def _room_name(room):
    return room.get("name", "Room")

def _room_label(room):
    return room.get("label", _room_name(room))

def _room_type(room):
    return room.get("type", "").lower()

def _is_corridor(room):
    return room.get("is_corridor", False)

def _is_foyer(room):
    return room.get("is_foyer", False)

def _is_circulation(room):
    return room.get("is_circulation", False)

def _is_wet(room):
    rtype = _room_type(room)
    name = _room_name(room).lower()
    return (room.get("plumbing", False)
            or rtype in ("kitchen", "bathroom", "toilet", "wash", "utility")
            or any(k in name for k in ["bathroom", "toilet", "kitchen",
                                        "wash", "utility", "wc"]))

def _ext_walls(room):
    """Get external walls dict, with fallback."""
    return room.get("external_walls", {
        "top": False, "bottom": False, "left": False, "right": False
    })


# ══════════════════════════════════════════════════════════════════════════
# DOCUMENT SETUP
# ══════════════════════════════════════════════════════════════════════════

def setup_document():
    doc = ezdxf.new(dxfversion="R2010")
    msp = doc.modelspace()
    for name, props in LAYERS.items():
        layer = doc.layers.new(name)
        layer.color = props["color"]
        layer.lineweight = props["lw"]
    try:
        doc.linetypes.add("DASHED", pattern=[0.6, 0.4, -0.2])
        doc.linetypes.add("DASHED2", pattern=[0.3, 0.2, -0.1])
        doc.linetypes.add("DASHDOT", pattern=[0.8, 0.5, -0.15, 0.0, -0.15])
    except Exception:
        pass
    return doc, msp


# ══════════════════════════════════════════════════════════════════════════
# PLOT + SETBACKS
# ══════════════════════════════════════════════════════════════════════════

def draw_plot_boundary(msp, corners):
    pts = [corners["bottom_left"], corners["bottom_right"],
           corners["top_right"], corners["top_left"]]
    msp.add_lwpolyline(pts, close=True,
        dxfattribs={"layer": "A-PLOT", "lineweight": 50})


def draw_setback_lines(msp, lines):
    for ln in lines:
        try:
            msp.add_line(ln["start"], ln["end"],
                dxfattribs={"layer": "A-SETB", "linetype": "DASHED",
                            "lineweight": 25})
        except Exception:
            msp.add_line(ln["start"], ln["end"],
                dxfattribs={"layer": "A-SETB", "lineweight": 25})


# ══════════════════════════════════════════════════════════════════════════
# ZONE BOUNDARIES
# ══════════════════════════════════════════════════════════════════════════

def draw_zone_boundaries(msp, house_rect, plot_w):
    hy = house_rect["y"]
    hd = house_rect["depth"]
    third = hd / 3.0
    for y in [round(hy + third, 4), round(hy + 2 * third, 4)]:
        try:
            msp.add_line((0, y), (plot_w, y),
                dxfattribs={"layer": "A-ZONE", "linetype": "DASHED2",
                            "lineweight": 15, "color": 8})
        except Exception:
            msp.add_line((0, y), (plot_w, y),
                dxfattribs={"layer": "A-ZONE", "lineweight": 15, "color": 8})


# ══════════════════════════════════════════════════════════════════════════
# HOUSE OUTLINE — honeycomb perimeter from room edges
# ══════════════════════════════════════════════════════════════════════════

def _collect_perimeter_segments(rooms, house_rect):
    """
    Collect wall segments that form the house perimeter.
    A segment is on the perimeter if it's on an external wall of a room
    (based on the external_walls dict from the engine).
    """
    tol = 0.02
    segments = []

    for room in rooms:
        x, y = _room_x(room), _room_y(room)
        w, d = _room_w(room), _room_d(room)
        ext = _ext_walls(room)

        if ext.get("bottom", False):
            segments.append(((x, y), (x + w, y)))
        if ext.get("top", False):
            segments.append(((x, y + d), (x + w, y + d)))
        if ext.get("left", False):
            segments.append(((x, y), (x, y + d)))
        if ext.get("right", False):
            segments.append(((x + w, y), (x + w, y + d)))

    return segments


def draw_house_outer_wall(msp, rooms, house_rect, wall_t):
    """
    Draw outer walls based on each room's external_walls.
    For honeycomb layouts, this draws the actual irregular perimeter.
    Falls back to bounding rect if no external wall info.
    """
    perimeter = _collect_perimeter_segments(rooms, house_rect)

    if not perimeter:
        # Fallback: bounding rectangle
        x, y = house_rect["x"], house_rect["y"]
        w, d = house_rect["width"], house_rect["depth"]
        wt = wall_t
        outer = [(x - wt, y - wt), (x + w + wt, y - wt),
                 (x + w + wt, y + d + wt), (x - wt, y + d + wt)]
        inner = [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]
        msp.add_lwpolyline(outer, close=True,
            dxfattribs={"layer": "A-WALL-EXT", "lineweight": 100})
        msp.add_lwpolyline(inner, close=True,
            dxfattribs={"layer": "A-WALL-EXT", "lineweight": 70})
        return

    tol = 0.02
    wt = wall_t

    for (x1, y1), (x2, y2) in perimeter:
        is_horiz = abs(y2 - y1) < tol

        # Inner line (room boundary)
        msp.add_line((x1, y1), (x2, y2),
            dxfattribs={"layer": "A-WALL-EXT", "lineweight": 70})

        # Outer line (offset outward)
        if is_horiz:
            # Determine if this is top or bottom edge
            mid_y = (y1 + y2) / 2
            hr_cy = house_rect["y"] + house_rect["depth"] / 2
            if mid_y > hr_cy:
                # Top edge — offset up
                msp.add_line((x1, y1 + wt), (x2, y2 + wt),
                    dxfattribs={"layer": "A-WALL-EXT", "lineweight": 100})
                # Fill between
                _hatch_wall_segment(msp, x1, y1, x2, y1 + wt, horiz=True)
            else:
                # Bottom edge — offset down
                msp.add_line((x1, y1 - wt), (x2, y2 - wt),
                    dxfattribs={"layer": "A-WALL-EXT", "lineweight": 100})
                _hatch_wall_segment(msp, x1, y1 - wt, x2, y1, horiz=True)
        else:
            # Vertical edge
            mid_x = (x1 + x2) / 2
            hr_cx = house_rect["x"] + house_rect["width"] / 2
            if mid_x > hr_cx:
                # Right edge — offset right
                msp.add_line((x1 + wt, y1), (x2 + wt, y2),
                    dxfattribs={"layer": "A-WALL-EXT", "lineweight": 100})
                _hatch_wall_segment(msp, x1, y1, x1 + wt, y2, horiz=False)
            else:
                # Left edge — offset left
                msp.add_line((x1 - wt, y1), (x2 - wt, y2),
                    dxfattribs={"layer": "A-WALL-EXT", "lineweight": 100})
                _hatch_wall_segment(msp, x1 - wt, y1, x1, y2, horiz=False)


def _hatch_wall_segment(msp, x1, y1, x2, y2, horiz=True):
    """Fill a wall segment with solid hatch."""
    try:
        hatch = msp.add_hatch(color=7,
            dxfattribs={"layer": "A-WALL-HATCH"})
        hatch.set_pattern_fill("SOLID")
        ep = hatch.paths.add_edge_path()
        ep.add_line((x1, y1), (x2, y1))
        ep.add_line((x2, y1), (x2, y2))
        ep.add_line((x2, y2), (x1, y2))
        ep.add_line((x1, y2), (x1, y1))
    except Exception:
        pass


# ══════════════════════════════════════════════════════════════════════════
# INTERNAL WALLS
# ══════════════════════════════════════════════════════════════════════════

def draw_internal_walls(msp, rooms, house_rect):
    """
    Draw thick double-line internal walls between rooms.
    Only draws segments that are NOT on the house perimeter.
    """
    tol = 0.02
    wt = INT_WALL_T / 2

    # Collect all room edge segments
    all_segments = []
    for room in rooms:
        x, y = _room_x(room), _room_y(room)
        w, d = _room_w(room), _room_d(room)
        ext = _ext_walls(room)

        edges = [
            ((x, y), (x + w, y), "bottom", ext.get("bottom", False)),
            ((x + w, y), (x + w, y + d), "right", ext.get("right", False)),
            ((x + w, y + d), (x, y + d), "top", ext.get("top", False)),
            ((x, y + d), (x, y), "left", ext.get("left", False)),
        ]

        for (ax, ay), (bx, by), side, is_ext in edges:
            if not is_ext:
                all_segments.append(((round(ax, 4), round(ay, 4)),
                                     (round(bx, 4), round(by, 4))))

    # Deduplicate (same segment or reverse)
    unique = []
    seen = set()
    for seg in all_segments:
        (ax, ay), (bx, by) = seg
        key1 = (round(ax, 2), round(ay, 2), round(bx, 2), round(by, 2))
        key2 = (round(bx, 2), round(by, 2), round(ax, 2), round(ay, 2))
        if key1 not in seen and key2 not in seen:
            seen.add(key1)
            unique.append(seg)

    # Draw each unique internal wall
    for (x1, y1), (x2, y2) in unique:
        is_horiz = abs(y2 - y1) < tol

        if is_horiz:
            la = ((x1, y1 - wt), (x2, y2 - wt))
            lb = ((x1, y1 + wt), (x2, y2 + wt))
        else:
            la = ((x1 - wt, y1), (x2 - wt, y2))
            lb = ((x1 + wt, y1), (x2 + wt, y2))

        for (ax, ay), (bx, by) in [la, lb]:
            msp.add_line((ax, ay), (bx, by),
                dxfattribs={"layer": "A-WALL-INT", "lineweight": 50})

        # Hatch fill between double lines
        try:
            hatch = msp.add_hatch(color=254,
                dxfattribs={"layer": "A-WALL-HATCH"})
            hatch.set_pattern_fill("SOLID")
            ep = hatch.paths.add_edge_path()
            if is_horiz:
                ep.add_line((x1, y1 - wt), (x2, y2 - wt))
                ep.add_line((x2, y2 - wt), (x2, y2 + wt))
                ep.add_line((x2, y2 + wt), (x1, y1 + wt))
                ep.add_line((x1, y1 + wt), (x1, y1 - wt))
            else:
                ep.add_line((x1 - wt, y1), (x1 + wt, y1))
                ep.add_line((x1 + wt, y1), (x2 + wt, y2))
                ep.add_line((x2 + wt, y2), (x2 - wt, y2))
                ep.add_line((x2 - wt, y2), (x1 - wt, y1))
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════════════════
# DOORS
# ══════════════════════════════════════════════════════════════════════════

def draw_door(msp, door, is_main=False):
    """Draw a door with gap cut, panel line, and swing arc."""
    if not door:
        return

    x1, y1 = door.get("start", (0, 0))
    x2, y2 = door.get("end", (0, 0))
    dw = door.get("width", 0.9)
    cx, cy = door.get("swing_center", (x1, y1))
    sa = door.get("swing_start_angle", 0)
    ea = door.get("swing_end_angle", 90)
    is_main = door.get("is_main_entrance", False) or is_main

    layer = "A-DOOR-MAIN" if is_main else "A-DOOR"
    line_w = 45 if is_main else 35

    # White gap in wall
    msp.add_line((x1, y1), (x2, y2),
        dxfattribs={"layer": layer, "lineweight": 90, "color": 0})

    # Door panel line
    panel_end_x = round(cx + dw * math.cos(math.radians(sa)), 4)
    panel_end_y = round(cy + dw * math.sin(math.radians(sa)), 4)
    msp.add_line((cx, cy), (panel_end_x, panel_end_y),
        dxfattribs={"layer": layer, "lineweight": line_w})

    # Swing arc
    try:
        lt = "DASHED" if not is_main else "CONTINUOUS"
        msp.add_arc(center=(cx, cy), radius=dw,
            start_angle=sa, end_angle=ea,
            dxfattribs={"layer": layer, "lineweight": 20,
                        "linetype": lt})
    except Exception:
        msp.add_arc(center=(cx, cy), radius=dw,
            start_angle=sa, end_angle=ea,
            dxfattribs={"layer": layer, "lineweight": 20})

    # Main entrance marker
    if is_main:
        # Small triangle pointing outward
        mid_x = (x1 + x2) / 2
        mid_y = (y1 + y2) / 2
        wall = door.get("wall", "top")
        tri_size = 0.3

        if wall == "top":
            pts = [(mid_x, mid_y + 0.1),
                   (mid_x - tri_size, mid_y + tri_size + 0.1),
                   (mid_x + tri_size, mid_y + tri_size + 0.1)]
        elif wall == "bottom":
            pts = [(mid_x, mid_y - 0.1),
                   (mid_x - tri_size, mid_y - tri_size - 0.1),
                   (mid_x + tri_size, mid_y - tri_size - 0.1)]
        elif wall == "left":
            pts = [(mid_x - 0.1, mid_y),
                   (mid_x - tri_size - 0.1, mid_y - tri_size),
                   (mid_x - tri_size - 0.1, mid_y + tri_size)]
        else:
            pts = [(mid_x + 0.1, mid_y),
                   (mid_x + tri_size + 0.1, mid_y - tri_size),
                   (mid_x + tri_size + 0.1, mid_y + tri_size)]

        msp.add_lwpolyline(pts, close=True,
            dxfattribs={"layer": "A-DOOR-MAIN", "lineweight": 30})


# ══════════════════════════════════════════════════════════════════════════
# WINDOWS
# ══════════════════════════════════════════════════════════════════════════

def draw_window(msp, window):
    """Draw window as triple-line glazing symbol."""
    if not window:
        return

    x1, y1 = window.get("start", (0, 0))
    x2, y2 = window.get("end", (0, 0))
    wall = window.get("wall", "top")
    is_horiz = wall in ("top", "bottom")
    off = 0.08

    # White gap
    msp.add_line((x1, y1), (x2, y2),
        dxfattribs={"layer": "A-GLAZ", "lineweight": 90, "color": 0})

    # Three parallel lines (glass symbol)
    for d, lw in [(-off, 25), (0, 50), (off, 25)]:
        if is_horiz:
            msp.add_line((x1, y1 + d), (x2, y2 + d),
                dxfattribs={"layer": "A-GLAZ", "lineweight": lw})
        else:
            msp.add_line((x1 + d, y1), (x2 + d, y2),
                dxfattribs={"layer": "A-GLAZ", "lineweight": lw})


# ══════════════════════════════════════════════════════════════════════════
# FIXTURES — detected from room type, not just name
# ══════════════════════════════════════════════════════════════════════════

def draw_toilet_fixture(msp, room):
    """Toilet plan symbol: tank rectangle + bowl ellipse."""
    x, y = _room_x(room), _room_y(room)
    w, d = _room_w(room), _room_d(room)

    tw = min(0.60, w * 0.45)
    td = 0.40
    tx = x + 0.15
    ty = y + 0.15

    # Cistern (tank)
    msp.add_lwpolyline([
        (tx, ty + td), (tx + tw, ty + td),
        (tx + tw, ty + td + 0.16), (tx, ty + td + 0.16)
    ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 25})

    # Bowl
    msp.add_ellipse(
        center=(tx + tw / 2, ty + td / 2, 0),
        major_axis=(tw / 2, 0, 0), ratio=0.65,
        dxfattribs={"layer": "A-FIXT", "lineweight": 25})


def draw_sink_fixture(msp, room, right_side=False):
    """Sink plan symbol: rectangle with drain circle."""
    x, y = _room_x(room), _room_y(room)
    w, d = _room_w(room), _room_d(room)

    sw = min(0.50, w * 0.40)
    sd = 0.42
    sx = (x + w - sw - 0.12) if right_side else (x + 0.12)
    sy = y + d - sd - 0.12

    msp.add_lwpolyline([
        (sx, sy), (sx + sw, sy), (sx + sw, sy + sd), (sx, sy + sd)
    ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 25})

    msp.add_ellipse(
        center=(sx + sw / 2, sy + sd / 2, 0),
        major_axis=(sw * 0.30, 0, 0), ratio=0.55,
        dxfattribs={"layer": "A-FIXT", "lineweight": 18})


def draw_bath_fixture(msp, room):
    """Bathtub plan symbol: double rectangle with drain."""
    x, y = _room_x(room), _room_y(room)
    w, d = _room_w(room), _room_d(room)

    bw = min(w - 0.3, 1.5)
    bd = min(0.75, d * 0.40)
    bx = x + (w - bw) / 2
    by = y + 0.12
    rim = 0.07

    # Outer
    msp.add_lwpolyline([
        (bx, by), (bx + bw, by), (bx + bw, by + bd), (bx, by + bd)
    ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 30})

    # Inner
    msp.add_lwpolyline([
        (bx + rim, by + rim), (bx + bw - rim, by + rim),
        (bx + bw - rim, by + bd - rim), (bx + rim, by + bd - rim)
    ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 18})

    # Drain
    msp.add_circle(
        center=(bx + bw - 0.15, by + bd / 2, 0), radius=0.04,
        dxfattribs={"layer": "A-FIXT", "lineweight": 15})


def draw_kitchen_counter(msp, room):
    """Kitchen counter with double sink."""
    x, y = _room_x(room), _room_y(room)
    w, d = _room_w(room), _room_d(room)

    # Counter along one wall
    cw = min(w * 0.85, w - 0.3)
    cd = min(0.60, d * 0.20)
    cx = x + (w - cw) / 2
    cy = y + d - cd - 0.1

    # Counter rectangle
    msp.add_lwpolyline([
        (cx, cy), (cx + cw, cy), (cx + cw, cy + cd), (cx, cy + cd)
    ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 25})

    # Double sink
    sw = min(0.85, cw * 0.5)
    sd = cd * 0.7
    sx = cx + (cw - sw) / 2
    sy = cy + (cd - sd) / 2
    half = sw / 2 - 0.02

    for ox in [0, half + 0.04]:
        msp.add_lwpolyline([
            (sx + ox, sy), (sx + ox + half, sy),
            (sx + ox + half, sy + sd), (sx + ox, sy + sd)
        ], close=True, dxfattribs={"layer": "A-FIXT", "lineweight": 20})

        msp.add_circle(
            center=(sx + ox + half / 2, sy + sd / 2, 0), radius=0.05,
            dxfattribs={"layer": "A-FIXT", "lineweight": 15})


def draw_stair_fixture(msp, room):
    """Staircase with treads and direction arrow."""
    x, y = _room_x(room), _room_y(room)
    w, d = _room_w(room), _room_d(room)

    n = max(4, int(d / 0.28))
    for i in range(n + 1):
        sy = round(y + i * (d / n), 4)
        msp.add_line((x, sy), (x + w, sy),
            dxfattribs={"layer": "A-FIXT", "lineweight": 15, "color": 8})

    # Direction arrow
    ax = x + w / 2
    msp.add_line((ax, y + 0.2), (ax, y + d - 0.2),
        dxfattribs={"layer": "A-FIXT", "lineweight": 25})
    aw = 0.15
    msp.add_line((ax, y + d - 0.2), (ax - aw, y + d - 0.5),
        dxfattribs={"layer": "A-FIXT", "lineweight": 25})
    msp.add_line((ax, y + d - 0.2), (ax + aw, y + d - 0.5),
        dxfattribs={"layer": "A-FIXT", "lineweight": 25})

    # "UP" label
    t = msp.add_text("UP",
        dxfattribs={"layer": "A-FIXT", "height": 0.20, "color": 8})
    t.set_placement((ax, y + d * 0.3),
        align=TextEntityAlignment.MIDDLE_CENTER)


def draw_fixtures(msp, rooms):
    """Draw fixtures based on room type field from engine."""
    for room in rooms:
        if _is_circulation(room):
            continue

        rtype = _room_type(room)
        name = _room_name(room).lower()

        # Bathroom / Toilet / WC / Powder room
        if rtype in ("bathroom", "toilet") or any(
                k in name for k in ["bathroom", "toilet", "wc", "powder",
                                     "wash", "restroom"]):
            draw_toilet_fixture(msp, room)
            draw_sink_fixture(msp, room, right_side=True)
            if _room_w(room) >= 2.0 and _room_d(room) >= 2.0:
                draw_bath_fixture(msp, room)

        # Kitchen
        elif rtype == "kitchen" or "kitchen" in name:
            draw_kitchen_counter(msp, room)

        # Staircase
        elif rtype == "staircase" or "stair" in name:
            draw_stair_fixture(msp, room)


# ══════════════════════════════════════════════════════════════════════════
# LABELS
# ══════════════════════════════════════════════════════════════════════════

def draw_room_labels(msp, rooms):
    """Draw room name, area, and dimensions inside each room."""
    for room in rooms:
        cx = _room_cx(room)
        cy = _room_cy(room)
        w = _room_w(room)
        d = _room_d(room)
        area = _room_area(room)
        name = _room_name(room)

        if _is_corridor(room):
            # Corridor: small label only
            h = round(min(0.25, max(0.12, min(w, d) * 0.15)), 3)
            t = msp.add_text("CORR",
                dxfattribs={"layer": "A-CIRC", "height": h, "color": 9})
            t.set_placement((cx, cy),
                align=TextEntityAlignment.MIDDLE_CENTER)
            continue

        # Calculate text height based on room size
        h = round(min(0.42, max(0.18, min(w, d) * 0.08)), 3)

        # Room name
        t = msp.add_text(name,
            dxfattribs={"layer": "A-ROOM-LABL", "height": h, "color": 7})
        t.set_placement((cx, cy + h * 1.0),
            align=TextEntityAlignment.MIDDLE_CENTER)

        # Area
        h2 = round(h * 0.65, 3)
        t2 = msp.add_text(f"{area:.1f} sqm",
            dxfattribs={"layer": "A-AREA-LABL", "height": h2, "color": 8})
        t2.set_placement((cx, cy - h2 * 0.3),
            align=TextEntityAlignment.MIDDLE_CENTER)

        # Dimensions (w × d)
        h3 = round(h * 0.55, 3)
        t3 = msp.add_text(f"{w:.1f} × {d:.1f}",
            dxfattribs={"layer": "A-DIM-LABL", "height": h3, "color": 9})
        t3.set_placement((cx, cy - h2 * 0.3 - h3 * 1.5),
            align=TextEntityAlignment.MIDDLE_CENTER)

        # Foyer: add "ENTRANCE" marker
        if _is_foyer(room):
            h4 = round(h * 0.50, 3)
            t4 = msp.add_text("▼ ENTRANCE",
                dxfattribs={"layer": "A-DOOR-MAIN", "height": h4, "color": 6})
            t4.set_placement((cx, cy + h * 2.0),
                align=TextEntityAlignment.MIDDLE_CENTER)


# ══════════════════════════════════════════════════════════════════════════
# DIMENSION LINES
# ══════════════════════════════════════════════════════════════════════════

def _tick(msp, px, py):
    t = 0.10
    msp.add_line((px - t, py - t), (px + t, py + t),
        dxfattribs={"layer": "A-DIMS", "lineweight": 18})


def draw_linear_dim(msp, p1, p2, offset, label="", text_h=0.30):
    """Draw a dimension line with extension lines and ticks."""
    ox, oy = offset
    x1, y1 = p1[0] + ox, p1[1] + oy
    x2, y2 = p2[0] + ox, p2[1] + oy

    # Extension lines
    msp.add_line(p1, (x1, y1),
        dxfattribs={"layer": "A-DIMS", "lineweight": 13})
    msp.add_line(p2, (x2, y2),
        dxfattribs={"layer": "A-DIMS", "lineweight": 13})

    # Dimension line
    msp.add_line((x1, y1), (x2, y2),
        dxfattribs={"layer": "A-DIMS", "lineweight": 22})

    # Ticks
    _tick(msp, x1, y1)
    _tick(msp, x2, y2)

    # Label
    if not label:
        dist = round(math.hypot(p2[0] - p1[0], p2[1] - p1[1]), 2)
        label = f"{dist}m"

    mx = (x1 + x2) / 2
    my = (y1 + y2) / 2

    # Offset text perpendicular to dim line
    is_horiz = abs(y2 - y1) < 0.01
    if is_horiz:
        ty = my + 0.25
        tx = mx
    else:
        tx = mx + 0.25
        ty = my

    t = msp.add_text(label,
        dxfattribs={"layer": "A-DIMS", "height": text_h, "color": 8})
    t.set_placement((tx, ty), align=TextEntityAlignment.MIDDLE_CENTER)


def draw_all_dimensions(msp, rooms, house_rect, plot_w, plot_d):
    """Draw overall house dims, plot dims, and per-room dims."""
    hx = house_rect["x"]
    hy = house_rect["y"]
    hw = house_rect["width"]
    hd = house_rect["depth"]

    # Overall house width (below house)
    draw_linear_dim(msp,
        (hx, hy), (hx + hw, hy),
        offset=(0, -2.0),
        label=f"W: {hw:.1f}m")

    # Overall house depth (right of house)
    draw_linear_dim(msp,
        (hx + hw, hy), (hx + hw, hy + hd),
        offset=(2.0, 0),
        label=f"D: {hd:.1f}m")

    # Plot width (above plot)
    draw_linear_dim(msp,
        (0, plot_d), (plot_w, plot_d),
        offset=(0, 1.5),
        label=f"Plot: {plot_w:.0f}m")

    # Plot depth (left of plot)
    draw_linear_dim(msp,
        (0, 0), (0, plot_d),
        offset=(-1.5, 0),
        label=f"{plot_d:.0f}m")

    # Per-room dimensions (small, inside rooms)
    for room in rooms:
        if _is_circulation(room):
            continue

        rx, ry = _room_x(room), _room_y(room)
        rw, rd = _room_w(room), _room_d(room)

        # Width dimension (along bottom of room)
        if rw > 1.5:
            draw_linear_dim(msp,
                (rx + 0.2, ry + 0.3), (rx + rw - 0.2, ry + 0.3),
                offset=(0, 0.08),
                label=f"{rw:.1f}", text_h=0.18)

        # Depth dimension (along right of room)
        if rd > 1.5:
            draw_linear_dim(msp,
                (rx + rw - 0.3, ry + 0.2), (rx + rw - 0.3, ry + rd - 0.2),
                offset=(0.08, 0),
                label=f"{rd:.1f}", text_h=0.18)


# ══════════════════════════════════════════════════════════════════════════
# NORTH ARROW
# ══════════════════════════════════════════════════════════════════════════

def draw_north_arrow(msp, x, y, size=1.2):
    """North arrow with circle, shaft, and N label."""
    msp.add_circle(center=(x, y, 0), radius=size * 0.55,
        dxfattribs={"layer": "A-NORTH", "lineweight": 25})

    # Shaft
    msp.add_line((x, y - size * 0.40), (x, y + size * 0.40),
        dxfattribs={"layer": "A-NORTH", "lineweight": 35})

    # Arrowhead
    aw = size * 0.15
    tip_y = y + size * 0.40
    try:
        msp.add_solid([
            (x, tip_y),
            (x - aw, tip_y - size * 0.25),
            (x + aw, tip_y - size * 0.25),
            (x, tip_y),
        ], dxfattribs={"layer": "A-NORTH", "color": 7})
    except Exception:
        msp.add_line((x, tip_y), (x - aw, tip_y - size * 0.25),
            dxfattribs={"layer": "A-NORTH", "lineweight": 35})
        msp.add_line((x, tip_y), (x + aw, tip_y - size * 0.25),
            dxfattribs={"layer": "A-NORTH", "lineweight": 35})

    # N label
    t = msp.add_text("N",
        dxfattribs={"layer": "A-NORTH", "height": size * 0.28, "color": 7})
    t.set_placement((x, y + size * 0.70),
        align=TextEntityAlignment.MIDDLE_CENTER)


# ══════════════════════════════════════════════════════════════════════════
# ZONE LABELS
# ══════════════════════════════════════════════════════════════════════════

def draw_zone_labels(msp, house_rect, plot_w):
    """Zone labels on the right side of the plan."""
    lx = plot_w + 1.0
    hy = house_rect["y"]
    hd = house_rect["depth"]

    zones = [
        ("REAR ZONE", 0.15),
        ("MIDDLE ZONE", 0.50),
        ("FRONT ZONE", 0.85),
    ]

    for label, frac in zones:
        ly = hy + hd * frac
        t = msp.add_text(label,
            dxfattribs={"layer": "A-ZONE", "height": 0.35, "color": 8})
        t.set_placement((lx, ly), align=TextEntityAlignment.LEFT)


# ══════════════════════════════════════════════════════════════════════════
# TITLE BLOCK
# ══════════════════════════════════════════════════════════════════════════

def draw_title_block(msp, house_rect, meta, geo):
    """Professional title block below the plan."""
    hr = house_rect
    m = meta
    csp = geo.get("csp", {})

    bx = hr["x"] - 1.0
    by = hr["y"] - 6.5
    bw = max(hr["width"] + 2.0, 14.0)
    bh = 5.5

    # Outer border
    msp.add_lwpolyline([
        (bx, by), (bx + bw, by),
        (bx + bw, by + bh), (bx, by + bh)
    ], close=True,
        dxfattribs={"layer": "A-TTLB", "lineweight": 70})

    # Horizontal dividers
    dividers = [by + 4.2, by + 3.2, by + 2.2, by + 1.2]
    for yy in dividers:
        msp.add_line((bx, yy), (bx + bw, yy),
            dxfattribs={"layer": "A-TTLB", "lineweight": 25})

    # Vertical divider (lower half)
    mx = bx + bw / 2
    msp.add_line((mx, by), (mx, by + 3.2),
        dxfattribs={"layer": "A-TTLB", "lineweight": 25})

    def tb(text, tx, ty, h, color=7, align=TextEntityAlignment.LEFT):
        t = msp.add_text(text,
            dxfattribs={"layer": "A-TTLB", "height": h, "color": color})
        t.set_placement((tx, ty), align=align)

    # Row 1 — Title
    opt_id = geo.get("option_id", 1)
    desc = geo.get("description", "Floor Plan")
    tb(f"Option {opt_id} — {desc}",
       bx + 0.3, by + 4.5, 0.50)
    tb("FLOOR PLAN",
       bx + bw - 0.3, by + 4.5, 0.42, color=8,
       align=TextEntityAlignment.RIGHT)

    # Row 2 — House dimensions
    tb(f"House:  {hr['width']:.1f}m × {hr['depth']:.1f}m",
       bx + 0.3, by + 3.5, 0.35)
    tb(f"Total Area:  {m.get('total_area', 0):.1f} sqm",
       mx + 0.3, by + 3.5, 0.35)

    # Row 3 — Room count + score
    tb(f"Rooms:  {m.get('total_rooms', 0)}",
       bx + 0.3, by + 2.5, 0.30, color=8)
    score = csp.get("score", 0)
    tb(f"Layout Score:  {score}/100",
       mx + 0.3, by + 2.5, 0.30, color=8)

    # Row 4 — Plot + scale
    tb(f"Plot:  {m.get('plot_width', 0):.0f}m × "
       f"{m.get('plot_depth', 0):.0f}m",
       bx + 0.3, by + 1.5, 0.30, color=8)
    tb(f"Max Built-up:  {m.get('max_built_up', 0):.0f} sqm",
       mx + 0.3, by + 1.5, 0.30, color=8)

    # Row 5 — Footer
    tb("Scale: 1:100",
       bx + 0.3, by + 0.5, 0.28, color=8)
    tb("Generated by Architecture AI",
       bx + bw - 0.3, by + 0.5, 0.25, color=8,
       align=TextEntityAlignment.RIGHT)

    # Issues count
    issues = csp.get("issues", [])
    if issues:
        tb(f"⚠ {len(issues)} issue(s)",
           bx + bw / 2, by + 0.5, 0.25, color=1,
           align=TextEntityAlignment.MIDDLE_CENTER)


# ══════════════════════════════════════════════════════════════════════════
# CIRCULATION HIGHLIGHT — dashed outline for corridor/foyer
# ══════════════════════════════════════════════════════════════════════════

def draw_circulation_zones(msp, rooms):
    """Draw dashed outlines around circulation spaces."""
    for room in rooms:
        if not _is_circulation(room):
            continue

        x, y = _room_x(room), _room_y(room)
        w, d = _room_w(room), _room_d(room)

        try:
            msp.add_lwpolyline([
                (x, y), (x + w, y), (x + w, y + d), (x, y + d)
            ], close=True,
                dxfattribs={"layer": "A-CIRC", "lineweight": 18,
                            "linetype": "DASHDOT", "color": 9})
        except Exception:
            msp.add_lwpolyline([
                (x, y), (x + w, y), (x + w, y + d), (x, y + d)
            ], close=True,
                dxfattribs={"layer": "A-CIRC", "lineweight": 18,
                            "color": 9})


# ══════════════════════════════════════════════════════════════════════════
# MAIN GENERATOR
# ══════════════════════════════════════════════════════════════════════════

def generate_dxf_for_option(geo, output_dir):
    """Generate a complete DXF floor plan for one option."""
    if not EZDXF_AVAILABLE:
        raise ImportError("ezdxf not installed — run: pip install ezdxf")

    wall_ext = geo.get("wall_thickness", {}).get("external", EXT_WALL_T)
    doc, msp = setup_document()
    hr = geo["house_rect"]
    m = geo.get("meta", {})
    pw = m.get("plot_width", 40)
    pd = m.get("plot_depth", 40)
    rooms = geo.get("rooms", [])

    # 1. Plot boundary
    draw_plot_boundary(msp, geo["plot_corners"])

    # 2. Setback lines
    draw_setback_lines(msp, geo.get("setback_lines", []))

    # 3. Zone boundaries
    draw_zone_boundaries(msp, hr, pw)

    # 4. House outer walls (honeycomb perimeter)
    draw_house_outer_wall(msp, rooms, hr, wall_ext)

    # 5. Internal walls
    draw_internal_walls(msp, rooms, hr)

    # 6. Circulation zone highlights
    draw_circulation_zones(msp, rooms)

    # 7. Doors
    for room in rooms:
        door = room.get("door")
        if door:
            is_main = door.get("is_main_entrance", False)
            draw_door(msp, door, is_main=is_main)

    # 8. Windows
    for room in rooms:
        draw_window(msp, room.get("window"))

    # 9. Fixtures
    draw_fixtures(msp, rooms)

    # 10. Room labels
    draw_room_labels(msp, rooms)

    # 11. Dimensions
    draw_all_dimensions(msp, rooms, hr, pw, pd)

    # 12. North arrow
    draw_north_arrow(msp, x=pw - 2.5, y=pd + 3.0)

    # 13. Zone labels
    draw_zone_labels(msp, hr, pw)

    # 14. Title block
    draw_title_block(msp, hr, m, geo)

    # Save
    os.makedirs(output_dir, exist_ok=True)
    fp = os.path.join(output_dir, f"option_{geo.get('option_id', 1)}.dxf")
    doc.saveas(fp)
    print(f"  DXF saved: {fp}")
    return fp


def generate_all(plan, output_dir="output", skill_path=None):
    """Process plan through engine and generate DXF for all options."""
    geometry = process_plan(plan, skill_path)
    files = []
    for geo in geometry["geometry_options"]:
        try:
            fp = generate_dxf_for_option(geo, output_dir)
            files.append(fp)
        except Exception as e:
            print(f"  ✗ Failed option {geo.get('option_id', '?')}: {e}")
            import traceback
            traceback.print_exc()
    return files


# ══════════════════════════════════════════════════════════════════════════
# STANDALONE TEST
# ══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import json

    session_path = os.path.join(
        os.path.dirname(__file__), "../memory/session_state.json"
    )

    if os.path.exists(session_path):
        with open(session_path) as f:
            plan = json.load(f)

        if EZDXF_AVAILABLE:
            out = os.path.join(os.path.dirname(__file__), "../output")
            files = generate_all(plan, out)
            print(f"\nGenerated {len(files)} DXF file(s)")
        else:
            result = process_plan(plan)
            for geo in result["geometry_options"]:
                hr = geo["house_rect"]
                print(f"\nOption {geo['option_id']}: "
                      f"{hr['width']:.1f}×{hr['depth']:.1f}m")
                for r in geo["rooms"]:
                    print(f"  {r['name']:<22} "
                          f"{r['width']:.1f}×{r['depth']:.1f}m  "
                          f"area={r['area']:.1f}")
    else:
        print(f"No session file at {session_path}")
        print("Run the main app first to generate a plan.")