"""
dxf_generator.py
----------------
Generates architectural DXF drawings from processed geometry.

FIXES vs previous version:
  1. Labels: use set_placement() + TextEntityAlignment — halign in dxfattribs is ignored by ezdxf
  2. Walls: removed is_corridor_opening() which was eating all corridor-side walls.
           All internal walls are now drawn; door gaps are handled by draw_door().
  3. Dimension lines: anchored relative to house_rect, not absolute (0,0) — 
           that was causing the line shooting off-screen.
"""

import os
import sys
import json

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from core.math_engine import process_plan

try:
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    EZDXF_AVAILABLE = True
except ImportError:
    EZDXF_AVAILABLE = False
    print("⚠️  ezdxf not installed. Run: pip install ezdxf")

# ── Layers ────────────────────────────────────────────────────────────────────
LAYERS = {
    "PLOT_BOUNDARY": 7,
    "SETBACKS":      8,
    "EXT_WALLS":     7,
    "INT_WALLS":     7,
    "DOORS":         7,
    "WINDOWS":       7,
    "LABELS":        7,
    "DIMENSIONS":    8,
    "PLUMBING_CORE": 8,
}


def setup_document():
    doc = ezdxf.new(dxfversion="R2010")
    msp = doc.modelspace()
    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)
    return doc, msp


# ── Plot + setbacks ───────────────────────────────────────────────────────────

def draw_plot_boundary(msp, corners):
    pts = [
        corners["bottom_left"],
        corners["bottom_right"],
        corners["top_right"],
        corners["top_left"],
    ]
    msp.add_lwpolyline(pts, close=True,
        dxfattribs={"layer": "PLOT_BOUNDARY", "lineweight": 50})


def draw_setback_lines(msp, lines):
    for ln in lines:
        msp.add_line(ln["start"], ln["end"],
            dxfattribs={"layer": "SETBACKS", "linetype": "DASHED", "lineweight": 25})


# ── House outer wall ──────────────────────────────────────────────────────────

def draw_house_outer_wall(msp, house_rect, wall_t):
    """Double-line outer wall with solid hatch between them."""
    x, y = house_rect["x"], house_rect["y"]
    w, d = house_rect["width"], house_rect["depth"]
    wt   = wall_t

    outer = [(x-wt, y-wt), (x+w+wt, y-wt), (x+w+wt, y+d+wt), (x-wt, y+d+wt)]
    inner = [(x,    y),    (x+w,    y),    (x+w,    y+d),    (x,    y+d)]

    msp.add_lwpolyline(outer, close=True,
        dxfattribs={"layer": "EXT_WALLS", "lineweight": 100})
    msp.add_lwpolyline(inner, close=True,
        dxfattribs={"layer": "EXT_WALLS", "lineweight": 70})

    # Solid hatch fills the wall thickness
    hatch = msp.add_hatch(color=7, dxfattribs={"layer": "EXT_WALLS"})
    hatch.set_pattern_fill("SOLID")
    ep = hatch.paths.add_edge_path()
    for i in range(len(outer)):
        ep.add_line(outer[i], outer[(i+1) % len(outer)])
    hp = hatch.paths.add_edge_path(flags=1)
    for i in range(len(inner)-1, -1, -1):
        hp.add_line(inner[i], inner[(i-1) % len(inner)])


# ── Internal walls ────────────────────────────────────────────────────────────

def draw_internal_partitions(msp, rooms, house_rect):
    """
    Draw all internal partition walls as single lines.
    Strategy: collect every room edge, skip outer house boundary edges,
    deduplicate shared edges (drawn by two rooms) → one clean line each.
    NO corridor-opening filtering — walls between rooms and corridor are real walls.
    Door gaps are drawn separately by draw_door().
    """
    hx  = round(house_rect["x"], 4)
    hy  = round(house_rect["y"], 4)
    hx2 = round(hx + house_rect["width"],  4)
    hy2 = round(hy + house_rect["depth"],  4)
    tol = 0.02

    def on_boundary(x, y):
        return (abs(x - hx)  < tol or abs(x - hx2) < tol or
                abs(y - hy)  < tol or abs(y - hy2)  < tol)

    segments = []
    for room in rooms:
        x  = round(room["x"], 4)
        y  = round(room["y"], 4)
        x2 = round(x + room["width"],  4)
        y2 = round(y + room["depth"],  4)

        edges = [
            ((x,  y),  (x2, y)),   # bottom
            ((x2, y),  (x2, y2)),  # right
            ((x2, y2), (x,  y2)),  # top
            ((x,  y2), (x,  y)),   # left
        ]
        for (ax, ay), (bx, by) in edges:
            # Skip segments that lie entirely on the house outer boundary
            if on_boundary(ax, ay) and on_boundary(bx, by):
                continue
            segments.append(((ax, ay), (bx, by)))

    # Deduplicate — adjacent rooms share an edge; keep only one
    unique = []
    for seg in segments:
        rev = (seg[1], seg[0])
        if seg not in unique and rev not in unique:
            unique.append(seg)

    for (x1, y1), (x2, y2) in unique:
        msp.add_line((x1, y1), (x2, y2),
            dxfattribs={"layer": "INT_WALLS", "lineweight": 35})


# ── Doors ─────────────────────────────────────────────────────────────────────

def draw_door(msp, door):
    """
    Draw door: a white (background-colour) gap line over the wall,
    plus a quarter-circle swing arc.
    """
    if not door:
        return

    x1, y1 = door["start"]
    x2, y2 = door["end"]
    dw      = door["width"]

    # White gap covers the wall line beneath it
    msp.add_line((x1, y1), (x2, y2),
        dxfattribs={"layer": "DOORS", "lineweight": 60, "color": 255})  # color 255 = white

    # Swing arc
    cx, cy      = door["swing_center"]
    start_angle = door.get("swing_start_angle", 0)
    end_angle   = door.get("swing_end_angle",   90)

    msp.add_arc(center=(cx, cy), radius=dw,
        start_angle=start_angle, end_angle=end_angle,
        dxfattribs={"layer": "DOORS", "lineweight": 30})


# ── Windows ───────────────────────────────────────────────────────────────────

def draw_window(msp, window):
    """Draw window as three parallel lines (standard architectural symbol)."""
    if not window:
        return

    x1, y1 = window["start"]
    x2, y2 = window["end"]

    # Determine offset direction perpendicular to window line
    is_horiz = abs(y2 - y1) < 0.01
    off = 0.08

    if is_horiz:
        offsets = [(0, -off), (0, 0), (0, off)]
    else:
        offsets = [(-off, 0), (0, 0), (off, 0)]

    weights = [25, 50, 25]
    for (ox, oy), lw in zip(offsets, weights):
        msp.add_line((x1+ox, y1+oy), (x2+ox, y2+oy),
            dxfattribs={"layer": "WINDOWS", "lineweight": lw})


# ── Labels ────────────────────────────────────────────────────────────────────

def draw_label(msp, room):
    """
    Draw room name + area centred inside the room.
    IMPORTANT: must use set_placement() with TextEntityAlignment.
    Using halign/valign in dxfattribs does NOT work in ezdxf — they are ignored.
    """
    cx = round(room["x"] + room["width"]  / 2, 4)
    cy = round(room["y"] + room["depth"]  / 2, 4)

    # Scale text height to room width; clamp between 0.25 and 0.5
    h = round(min(0.5, max(0.25, room["width"] * 0.09)), 3)

    # Room name
    t_name = msp.add_text(
        room["name"],
        dxfattribs={"layer": "LABELS", "height": h, "color": 7}
    )
    t_name.set_placement(
        (cx, cy + h * 0.6),
        align=TextEntityAlignment.MIDDLE_CENTER
    )

    # Area in sqm
    t_area = msp.add_text(
        f"{room['area']:.1f} sqm",
        dxfattribs={"layer": "LABELS", "height": round(h * 0.72, 3), "color": 7}
    )
    t_area.set_placement(
        (cx, cy - h * 0.6),
        align=TextEntityAlignment.MIDDLE_CENTER
    )


# ── Dimensions ────────────────────────────────────────────────────────────────

def draw_dimension(msp, p1, p2, offset_y=0.0, label=""):
    """
    Horizontal dimension line offset below p1/p2.
    offset_y is how far below the points to draw (pass negative for below).
    """
    x1, y1 = p1
    x2, y2 = p2
    length  = round(((x2-x1)**2 + (y2-y1)**2) ** 0.5, 2)

    dy1 = y1 + offset_y
    dy2 = y2 + offset_y

    # Dimension line
    msp.add_line((x1, dy1), (x2, dy2),
        dxfattribs={"layer": "DIMENSIONS", "lineweight": 25})
    # Extension lines
    msp.add_line((x1, y1), (x1, dy1),
        dxfattribs={"layer": "DIMENSIONS", "lineweight": 18})
    msp.add_line((x2, y2), (x2, dy2),
        dxfattribs={"layer": "DIMENSIONS", "lineweight": 18})
    # Tick marks
    tick = 0.15
    for px in [x1, x2]:
        msp.add_line((px-tick, dy1-tick), (px+tick, dy1+tick),
            dxfattribs={"layer": "DIMENSIONS", "lineweight": 18})

    # Label — centred on dimension line, offset below it
    mx = (x1 + x2) / 2
    my = (dy1 + dy2) / 2 - 0.4
    t  = msp.add_text(
        label or f"{length}m",
        dxfattribs={"layer": "DIMENSIONS", "height": 0.38, "color": 7}
    )
    t.set_placement((mx, my), align=TextEntityAlignment.MIDDLE_CENTER)


# ── Plumbing core ─────────────────────────────────────────────────────────────

def draw_plumbing_core(msp, rooms):
    plumbing = [r for r in rooms if r.get("plumbing")]
    if len(plumbing) < 2:
        return
    xs = [r["x"] for r in plumbing] + [r["x"]+r["width"] for r in plumbing]
    ys = [r["y"] for r in plumbing] + [r["y"]+r["depth"] for r in plumbing]
    pts = [(min(xs), min(ys)), (max(xs), min(ys)),
           (max(xs), max(ys)), (min(xs), max(ys))]
    msp.add_lwpolyline(pts, close=True,
        dxfattribs={"layer": "PLUMBING_CORE", "linetype": "DASHED", "lineweight": 20, "color": 8})


# ── Main generator ────────────────────────────────────────────────────────────

def generate_dxf_for_option(geo, output_dir):
    if not EZDXF_AVAILABLE:
        raise ImportError("ezdxf not installed — run: pip install ezdxf")

    wall_ext = geo["wall_thickness"]["external"]
    doc, msp = setup_document()
    hr  = geo["house_rect"]
    m   = geo["meta"]

    # ── 1. Plot boundary + setbacks
    draw_plot_boundary(msp, geo["plot_corners"])
    draw_setback_lines(msp, geo["setback_lines"])

    # ── 2. Plumbing core outline
    draw_plumbing_core(msp, geo["rooms"])

    # ── 3. House outer wall
    draw_house_outer_wall(msp, hr, wall_ext)

    # ── 4. Internal partitions  ← fixed: no corridor-wall filtering
    draw_internal_partitions(msp, geo["rooms"], hr)

    # ── 5. Doors + windows
    for room in geo["rooms"]:
        if not room.get("is_corridor"):
            draw_door(msp, room.get("door"))
        draw_window(msp, room.get("window"))

    # ── 6. Room labels  ← fixed: set_placement instead of halign dxfattrib
    for room in geo["rooms"]:
        draw_label(msp, room)

    # ── 7. Dimensions — anchored to house_rect, NOT to (0,0)
    dim_y_offset = -2.0   # 2m below house bottom edge
    draw_dimension(msp,
        (hr["x"],            hr["y"]),
        (hr["x"]+hr["width"], hr["y"]),
        offset_y=dim_y_offset,
        label=f"W: {hr['width']}m")

    draw_dimension(msp,
        (hr["x"],           hr["y"]+hr["depth"]),
        (hr["x"]+hr["width"], hr["y"]+hr["depth"]),
        offset_y=1.5,
        label=f"Plot: {m['plot_width']}m")

    # ── 8. Title block below the house
    title_y = hr["y"] + dim_y_offset - 1.8

    lines = [
        (0.70, f"Option {geo['option_id']}   {geo['description']}"),
        (0.45, f"House: {hr['width']}m x {hr['depth']}m   "
               f"Area: {m['total_area']} sqm   Rooms: {m['total_rooms']}"),
        (0.45, f"Plot: {m['plot_width']}m x {m['plot_depth']}m   "
               f"Max built-up: {m['max_built_up']} sqm"),
    ]
    ty = title_y
    for h_size, text in lines:
        t = msp.add_text(text, dxfattribs={"layer": "LABELS", "height": h_size, "color": 7})
        t.set_placement((hr["x"], ty), align=TextEntityAlignment.LEFT)
        ty -= h_size * 2.0

    # ── 9. Zone labels — right of house
    lx = hr["x"] + hr["width"] + 2.0
    for label_text, frac in [
        ("FRONT ZONE",  0.85),
        ("MIDDLE ZONE", 0.50),
        ("REAR ZONE",   0.15),
    ]:
        ly = hr["y"] + hr["depth"] * frac
        t  = msp.add_text(label_text,
            dxfattribs={"layer": "LABELS", "height": 0.4, "color": 8})
        t.set_placement((lx, ly), align=TextEntityAlignment.LEFT)

    os.makedirs(output_dir, exist_ok=True)
    fp = os.path.join(output_dir, f"option_{geo['option_id']}.dxf")
    doc.saveas(fp)
    return fp


def generate_all(plan, output_dir="output", skill_path=None):
    """Generate DXF files for all layout options."""
    geometry = process_plan(plan, skill_path)
    files    = []
    for geo in geometry["geometry_options"]:
        try:
            fp = generate_dxf_for_option(geo, output_dir)
            files.append(fp)
            print(f"✅ Generated: {fp}")
        except Exception as e:
            print(f"❌ Failed option {geo.get('option_id','?')}: {e}")
            import traceback; traceback.print_exc()
    return files


if __name__ == "__main__":
    session_path = os.path.join(os.path.dirname(__file__), "../memory/session_state.json")
    if os.path.exists(session_path):
        with open(session_path) as f:
            plan = json.load(f)
        if EZDXF_AVAILABLE:
            out = os.path.join(os.path.dirname(__file__), "../output")
            generate_all(plan, out)
        else:
            from core.math_engine import process_plan as pp
            result = pp(plan)
            for geo in result["geometry_options"]:
                hr = geo["house_rect"]
                print(f"Option {geo['option_id']}: {hr['width']}x{hr['depth']}m")
                for r in geo["rooms"]:
                    print(f"  {r['name']:<22} {r['width']}x{r['depth']}m")
    else:
        print(f"No session file at {session_path}")
        print("Run main.py first to generate a plan.")