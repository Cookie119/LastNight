"""
math_engine.py v9.1 — Honeycomb Layout Engine (complete)
---------------------------------------------------------
Rooms as natural-sized blocks that interlock like honeycomb cells.
"""

import os
import sys
import math

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from utils.skill_loader import get_full_skill_context

TOL = 0.02


# ══════════════════════════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════════════════════════

def plot_corners(w, d):
    return {
        "bottom_left": (0, 0), "bottom_right": (w, 0),
        "top_right": (w, d), "top_left": (0, d),
    }


def buildable_corners(pw, pd, sb):
    x1, y1 = sb["left"], sb["rear"]
    x2, y2 = pw - sb["right"], pd - sb["front"]
    return {
        "bottom_left": (x1, y1), "bottom_right": (x2, y1),
        "top_right": (x2, y2), "top_left": (x1, y2),
        "width": round(x2 - x1, 4), "depth": round(y2 - y1, 4),
        "origin_x": round(x1, 4), "origin_y": round(y1, 4),
    }


def setback_lines(pw, pd, sb):
    f, r, l, ri = sb["front"], sb["rear"], sb["left"], sb["right"]
    return [
        {"label": "front", "start": (0, pd - f), "end": (pw, pd - f)},
        {"label": "rear",  "start": (0, r),      "end": (pw, r)},
        {"label": "left",  "start": (l, 0),      "end": (l, pd)},
        {"label": "right", "start": (pw - ri, 0), "end": (pw - ri, pd)},
    ]


# ══════════════════════════════════════════════════════════════════════════
# ROOM TYPES
# ══════════════════════════════════════════════════════════════════════════

ROOM_LIMITS = {
    "living":    {"min_w": 3.6, "max_w": 7.0, "min_d": 3.6, "max_d": 7.0},
    "dining":    {"min_w": 3.0, "max_w": 5.5, "min_d": 3.0, "max_d": 5.5},
    "kitchen":   {"min_w": 2.4, "max_w": 5.0, "min_d": 2.7, "max_d": 5.0},
    "bedroom":   {"min_w": 3.0, "max_w": 5.5, "min_d": 3.0, "max_d": 5.5},
    "master":    {"min_w": 3.6, "max_w": 6.0, "min_d": 3.6, "max_d": 6.0},
    "bathroom":  {"min_w": 1.5, "max_w": 3.0, "min_d": 1.8, "max_d": 3.5},
    "toilet":    {"min_w": 0.9, "max_w": 2.0, "min_d": 1.2, "max_d": 2.5},
    "study":     {"min_w": 2.4, "max_w": 4.0, "min_d": 2.4, "max_d": 4.0},
    "store":     {"min_w": 1.2, "max_w": 3.0, "min_d": 1.2, "max_d": 3.0},
    "corridor":  {"min_w": 1.0, "max_w": 1.5, "min_d": 1.0, "max_d": 30.0},
    "foyer":     {"min_w": 2.0, "max_w": 3.5, "min_d": 1.5, "max_d": 3.0},
    "entrance":  {"min_w": 2.0, "max_w": 3.5, "min_d": 1.5, "max_d": 3.0},
    "garage":    {"min_w": 3.0, "max_w": 6.5, "min_d": 5.5, "max_d": 7.0},
    "porch":     {"min_w": 1.8, "max_w": 4.0, "min_d": 1.2, "max_d": 2.5},
    "utility":   {"min_w": 1.2, "max_w": 3.0, "min_d": 1.2, "max_d": 3.0},
    "pooja":     {"min_w": 1.2, "max_w": 2.5, "min_d": 1.2, "max_d": 2.5},
    "wash":      {"min_w": 1.0, "max_w": 2.0, "min_d": 1.0, "max_d": 2.0},
    "staircase": {"min_w": 2.4, "max_w": 3.5, "min_d": 3.0, "max_d": 5.0},
    "balcony":   {"min_w": 1.2, "max_w": 5.0, "min_d": 1.2, "max_d": 2.0},
}

ZONE_PREF = {
    "living": "front", "dining": "front", "foyer": "front",
    "entrance": "front", "porch": "front",
    "kitchen": "middle", "bathroom": "middle", "toilet": "middle",
    "store": "middle", "utility": "middle", "wash": "middle",
    "pooja": "middle", "staircase": "middle",
    "study": "rear", "bedroom": "rear", "master": "rear",
    "garage": "rear", "balcony": "front",
}

CIRC_KEYS = frozenset({"corridor", "foyer", "entrance", "passage", "hallway", "lobby"})
WET_KEYS  = frozenset({"kitchen", "bathroom", "toilet", "wash", "utility", "laundry"})


def classify(name):
    nl = name.lower().strip()
    if "master" in nl:
        return "master"
    if "attach" in nl or "ensuite" in nl:
        return "bathroom"
    for k in ROOM_LIMITS:
        if k in nl:
            return k
    return "bedroom"


def is_circ_name(name):
    return any(t in name.lower() for t in CIRC_KEYS)


def is_wet_name(name):
    return any(t in name.lower() for t in WET_KEYS)


# ══════════════════════════════════════════════════════════════════════════
# BLOCK CLASS
# ══════════════════════════════════════════════════════════════════════════

class Block:
    """A room as a positioned rectangle keeping its natural size."""

    def __init__(self, name, w, h, zone="middle", **kw):
        self.name = name
        self.type = classify(name)
        self.w = round(w, 4)
        self.h = round(h, 4)
        self.x = 0.0
        self.y = 0.0
        self.zone = zone
        self.placed = False
        self.has_window = kw.get("has_window", True)
        self.door_width = kw.get("door_width", 0.9)
        self.plumbing = kw.get("plumbing", False) or is_wet_name(name)
        self.adjacent_to = kw.get("adjacent_to", [])
        self.is_circ = is_circ_name(name)
        self.is_wet = is_wet_name(name)
        self._label = kw.get("label", None)

    @property
    def label(self):
        if self._label:
            return self._label
        n = self.name
        abbrev = {
            "Living Room": "LIVING",
            "Dining Room": "DINING",
            "Kitchen": "KITCHEN",
            "Master Bedroom": "MASTER",
            "Attached Bathroom": "ATT.BATH",
            "Bedroom": "BED",
            "Bathroom": "BATH",
            "Corridor": "CORR",
            "Foyer": "FOYER",
            "Pooja Room": "POOJA",
            "Study": "STUDY",
            "Store": "STORE",
            "Garage": "GARAGE",
            "Utility": "UTIL",
            "Wash": "WASH",
            "Toilet": "WC",
            "Porch": "PORCH",
            "Staircase": "STAIR",
            "Balcony": "BALC",
        }
        for full, short in abbrev.items():
            if full.lower() in n.lower():
                for ch in n:
                    if ch.isdigit():
                        return f"{short}{ch}"
                return short
        return n.split()[0].upper()[:6]

    @property
    def x2(self):
        return round(self.x + self.w, 4)

    @property
    def y2(self):
        return round(self.y + self.h, 4)

    @property
    def cx(self):
        return round(self.x + self.w / 2, 4)

    @property
    def cy(self):
        return round(self.y + self.h / 2, 4)

    @property
    def area(self):
        return round(self.w * self.h, 2)

    def overlaps(self, other):
        return (self.x + TOL < other.x2 and self.x2 - TOL > other.x
                and self.y + TOL < other.y2 and self.y2 - TOL > other.y)

    def shares_wall(self, other):
        """Return edge name or None. Requires >35% wall overlap."""
        ho = min(self.y2, other.y2) - max(self.y, other.y)
        vo = min(self.x2, other.x2) - max(self.x, other.x)

        if abs(self.x2 - other.x) < TOL and ho > TOL:
            min_h = min(self.h, other.h)
            if ho >= min_h * 0.35:
                return "right"
        if abs(self.x - other.x2) < TOL and ho > TOL:
            min_h = min(self.h, other.h)
            if ho >= min_h * 0.35:
                return "left"
        if abs(self.y2 - other.y) < TOL and vo > TOL:
            min_w = min(self.w, other.w)
            if vo >= min_w * 0.35:
                return "top"
        if abs(self.y - other.y2) < TOL and vo > TOL:
            min_w = min(self.w, other.w)
            if vo >= min_w * 0.35:
                return "bottom"
        return None

    def touches(self, other):
        """Any wall contact at all (lighter check)."""
        ho = min(self.y2, other.y2) - max(self.y, other.y)
        vo = min(self.x2, other.x2) - max(self.x, other.x)
        if abs(self.x2 - other.x) < TOL and ho > TOL:
            return True
        if abs(self.x - other.x2) < TOL and ho > TOL:
            return True
        if abs(self.y2 - other.y) < TOL and vo > TOL:
            return True
        if abs(self.y - other.y2) < TOL and vo > TOL:
            return True
        return False

    def shared_length(self, other):
        edge = self.shares_wall(other)
        if edge in ("left", "right"):
            return max(0, min(self.y2, other.y2) - max(self.y, other.y))
        if edge in ("top", "bottom"):
            return max(0, min(self.x2, other.x2) - max(self.x, other.x))
        return 0.0

    def wall_coverage(self, wall, others):
        """Fraction of wall covered by neighbors (0.0–1.0)."""
        if wall in ("left", "right"):
            total_len = self.h
            covered = 0.0
            for o in others:
                if o is self:
                    continue
                if wall == "right" and abs(self.x2 - o.x) < TOL:
                    covered += max(0, min(self.y2, o.y2) - max(self.y, o.y))
                elif wall == "left" and abs(self.x - o.x2) < TOL:
                    covered += max(0, min(self.y2, o.y2) - max(self.y, o.y))
        else:
            total_len = self.w
            covered = 0.0
            for o in others:
                if o is self:
                    continue
                if wall == "top" and abs(self.y2 - o.y) < TOL:
                    covered += max(0, min(self.x2, o.x2) - max(self.x, o.x))
                elif wall == "bottom" and abs(self.y - o.y2) < TOL:
                    covered += max(0, min(self.x2, o.x2) - max(self.x, o.x))
        return min(1.0, covered / total_len) if total_len > 0 else 0.0

    def place_at(self, x, y):
        self.x = round(x, 4)
        self.y = round(y, 4)
        self.placed = True

    def fits_in(self, bx1, by1, bx2, by2):
        return (self.x >= bx1 - TOL and self.y >= by1 - TOL
                and self.x2 <= bx2 + TOL and self.y2 <= by2 + TOL)

    def to_dict(self):
        return {
            "name": self.name, "type": self.type,
            "x": self.x, "y": self.y,
            "width": self.w, "depth": self.h,
            "zone": self.zone, "has_window": self.has_window,
            "door_width": self.door_width, "plumbing": self.plumbing,
            "adjacent_to": self.adjacent_to,
            "is_circ": self.is_circ, "is_wet": self.is_wet,
        }


def make_block(room_dict):
    name = room_dict.get("name", "Room")
    rtype = classify(name)
    lim = ROOM_LIMITS.get(rtype, ROOM_LIMITS["bedroom"])
    w = room_dict.get("width", lim["min_w"])
    d = room_dict.get("depth", lim["min_d"])
    w = max(lim["min_w"], min(w, lim["max_w"]))
    d = max(lim["min_d"], min(d, lim["max_d"]))
    return Block(
        name, w, d,
        zone=room_dict.get("zone", ZONE_PREF.get(rtype, "middle")),
        has_window=room_dict.get("has_window",
                                 rtype not in ("bathroom", "toilet", "corridor",
                                               "store", "wash")),
        door_width=room_dict.get("door_width", 0.9),
        plumbing=room_dict.get("plumbing", False),
        adjacent_to=room_dict.get("adjacent_to", []),
    )


# ══════════════════════════════════════════════════════════════════════════
# DOCK POSITION GENERATION
# ══════════════════════════════════════════════════════════════════════════

def _dock_positions(new_blk, placed, bx1, by1, bx2, by2):
    """
    Generate valid docking positions for new_blk.
    Each position is (x, y, anchor_block, side, alignment).
    """
    nw, nh = new_blk.w, new_blk.h
    positions = []
    seen = set()

    def try_add(x, y, anchor, side, align):
        x = round(x, 4)
        y = round(y, 4)
        key = (x, y)
        if key in seen:
            return
        seen.add(key)
        if x < bx1 - TOL or y < by1 - TOL:
            return
        if x + nw > bx2 + TOL or y + nh > by2 + TOL:
            return
        test = Block("_t", nw, nh)
        test.place_at(x, y)
        # Use strict overlap check (no tolerance) to prevent near-overlaps
        for pb in placed:
            if (test.x < pb.x2 - 0.001 and test.x2 > pb.x + 0.001
                    and test.y < pb.y2 - 0.001 and test.y2 > pb.y + 0.001):
                return
        if not test.touches(anchor):
            return
        positions.append((x, y, anchor, side, align))

    for pb in placed:
        # RIGHT of anchor
        rx = pb.x2
        try_add(rx, pb.y, pb, "right", "flush_bot")
        try_add(rx, pb.y2 - nh, pb, "right", "flush_top")
        try_add(rx, pb.cy - nh / 2, pb, "right", "center")

        # LEFT of anchor
        lx = pb.x - nw
        try_add(lx, pb.y, pb, "left", "flush_bot")
        try_add(lx, pb.y2 - nh, pb, "left", "flush_top")
        try_add(lx, pb.cy - nh / 2, pb, "left", "center")

        # ABOVE anchor
        ty = pb.y2
        try_add(pb.x, ty, pb, "above", "flush_left")
        try_add(pb.x2 - nw, ty, pb, "above", "flush_right")
        try_add(pb.cx - nw / 2, ty, pb, "above", "center")

        # BELOW anchor
        by_pos = pb.y - nh
        try_add(pb.x, by_pos, pb, "below", "flush_left")
        try_add(pb.x2 - nw, by_pos, pb, "below", "flush_right")
        try_add(pb.cx - nw / 2, by_pos, pb, "below", "center")

        # Corner tucks
        for pb2 in placed:
            if pb2 is pb:
                continue
            if abs(pb.x2 - pb2.x) < TOL or abs(pb.y2 - pb2.y) < TOL:
                try_add(pb.x2, pb.y2, pb, "corner", "tuck_tr")
                try_add(pb.x2, pb.y2 - nh, pb, "corner", "tuck_r")
            if abs(pb.x - pb2.x2) < TOL or abs(pb.y2 - pb2.y) < TOL:
                try_add(pb.x - nw, pb.y2, pb, "corner", "tuck_tl")
                try_add(pb.x - nw, pb.y2 - nh, pb, "corner", "tuck_l")

        # Boundary-flush positions
        try_add(bx1, pb.y, pb, "boundary", "left_f")
        try_add(bx1, pb.y2, pb, "boundary", "left_a")
        try_add(bx1, pb.y - nh, pb, "boundary", "left_b")
        try_add(bx2 - nw, pb.y, pb, "boundary", "right_f")
        try_add(bx2 - nw, pb.y2, pb, "boundary", "right_a")
        try_add(bx2 - nw, pb.y - nh, pb, "boundary", "right_b")
        try_add(pb.x, by1, pb, "boundary", "bot_f")
        try_add(pb.x2, by1, pb, "boundary", "bot_r")
        try_add(pb.x, by2 - nh, pb, "boundary", "top_f")
        try_add(pb.x2 - nw, by2 - nh, pb, "boundary", "top_r")

    # Zone-column projections: for each placed block, generate positions
    # at zone-appropriate y levels directly below/above it.
    # These don't require touching the anchor — they're zone seeds.
    total_h = by2 - by1
    zone_y_bands = {
        "front":  (by1 + total_h * 0.65, by2),
        "middle": (by1 + total_h * 0.35, by1 + total_h * 0.65),
        "rear":   (by1, by1 + total_h * 0.40),
    }
    pref_zone = ZONE_PREF.get(new_blk.type, None)
    if pref_zone and pref_zone in zone_y_bands:
        band_bot, band_top = zone_y_bands[pref_zone]
        band_cy = (band_bot + band_top) / 2
        ty = round(band_cy - nh / 2, 4)
        ty = max(by1, min(ty, by2 - nh))
        for pb in placed:
            # Project new block into correct zone aligned with placed block
            for tx in [pb.x, pb.cx - nw/2, pb.x2 - nw,
                       pb.x - nw, pb.x2]:
                tx = round(tx, 4)
                tx = max(bx1, min(tx, bx2 - nw))
                key = (tx, ty)
                if key not in seen:
                    seen.add(key)
                    if tx < bx1 - TOL or ty < by1 - TOL:
                        continue
                    if tx + nw > bx2 + TOL or ty + nh > by2 + TOL:
                        continue
                    test = Block("_t", nw, nh)
                    test.place_at(tx, ty)
                    overlap = any(
                        test.x + 0.001 < p.x2 and test.x2 - 0.001 > p.x and
                        test.y + 0.001 < p.y2 and test.y2 - 0.001 > p.y
                        for p in placed
                    )
                    if not overlap:
                        positions.append((tx, ty, pb, "zone_proj", "zone_band"))

    return positions


# ══════════════════════════════════════════════════════════════════════════
# DOCK SCORING
# ══════════════════════════════════════════════════════════════════════════

def _score_dock(new_blk, x, y, anchor, placed, bx1, by1, bx2, by2):
    """Score a dock position. Higher = better."""
    nb = Block("_t", new_blk.w, new_blk.h)
    nb.place_at(x, y)
    score = 0.0
    total_h = by2 - by1

    touching = [p for p in placed if nb.shares_wall(p)]
    touching_names = [t.name.lower() for t in touching]
    all_touching = [p for p in placed if nb.touches(p)]

    # W1: Adjacency (×4.0)
    adj_targets = new_blk.adjacent_to
    if adj_targets:
        matched = sum(1 for t in adj_targets
                      if any(t.lower() in tn for tn in touching_names))
        adj_s = 10.0 * matched / len(adj_targets)
    else:
        adj_s = 5.0
        nt = new_blk.type
        if nt == "kitchen" and any("dining" in t for t in touching_names):
            adj_s = 9.0
        elif nt == "dining" and any("living" in t for t in touching_names):
            adj_s = 8.5
        elif nt == "dining" and any("kitchen" in t for t in touching_names):
            adj_s = 9.0
    score += adj_s * 4.0

    # W2: Zone placement — ABSOLUTE boundaries (×5.0)
    # front = top 40%, middle = middle 30%, rear = bottom 40%
    # Hard zones: if room is outside its zone, score heavily penalised
    pref = ZONE_PREF.get(new_blk.type, "any")
    room_cy = y + new_blk.h / 2
    rel_y = (room_cy - by1) / total_h if total_h > 0 else 0.5  # 0=rear, 1=front

    if pref == "front":
        if rel_y >= 0.60:
            zone_s = 10.0
        elif rel_y >= 0.45:
            zone_s = 6.0
        else:
            zone_s = 0.0   # hard penalty: front room in rear zone
    elif pref == "rear":
        if rel_y <= 0.40:
            zone_s = 10.0
        elif rel_y <= 0.55:
            zone_s = 6.0
        else:
            zone_s = 0.0   # hard penalty: bedroom in front zone
    elif pref == "middle":
        if 0.35 <= rel_y <= 0.65:
            zone_s = 10.0
        elif 0.25 <= rel_y <= 0.75:
            zone_s = 5.0
        else:
            zone_s = 2.0
    else:
        zone_s = 7.0
    score += zone_s * 5.0

    # W3: Wall sharing (×2.5)
    total_shared = sum(nb.shared_length(p) for p in all_touching)
    max_perim = 2 * (new_blk.w + new_blk.h)
    share_ratio = total_shared / max_perim if max_perim > 0 else 0
    score += min(10.0, share_ratio * 20) * 2.5

    # W4: Plumbing (×2.0)
    if new_blk.is_wet or new_blk.plumbing:
        wet_t = [t for t in touching if t.is_wet or t.plumbing]
        if wet_t:
            plumb_s = 10.0
        else:
            wet_p = [p for p in placed if p.is_wet or p.plumbing]
            if wet_p:
                min_d = min(math.hypot(nb.cx - w.cx, nb.cy - w.cy) for w in wet_p)
                plumb_s = max(0, 10.0 - min_d * 1.5)
            else:
                plumb_s = 5.0
    else:
        plumb_s = 6.0
    score += plumb_s * 2.0

    # W5: Circulation access (×2.0)
    if new_blk.is_circ:
        circ_s = 9.0
        if any(t.is_circ for t in touching):
            circ_s = 10.0
    else:
        circ_t = any(t.is_circ for t in touching)
        if circ_t:
            circ_s = 10.0
        else:
            one_hop = False
            for t in touching:
                for p in placed:
                    if p.is_circ and t.shares_wall(p):
                        one_hop = True
                        break
                if one_hop:
                    break
            circ_s = 6.0 if one_hop else 2.0
    score += circ_s * 2.0

    # W6: External wall (×1.5)
    ext_count = sum([
        abs(x - bx1) < TOL,
        abs(x + new_blk.w - bx2) < TOL,
        abs(y - by1) < TOL,
        abs(y + new_blk.h - by2) < TOL,
    ])
    if new_blk.has_window:
        ext_s = [0.0, 8.0, 10.0, 10.0, 10.0][min(ext_count, 4)]
    else:
        ext_s = 7.0
    score += ext_s * 1.5

    # W7: Compactness (×4.0) — CRITICAL: rooms must stay clustered
    if placed:
        all_xs = [p.x for p in placed] + [p.x2 for p in placed]
        all_ys = [p.y for p in placed] + [p.y2 for p in placed]
        cur_bbox_w = max(all_xs) - min(all_xs)
        cur_bbox_h = max(all_ys) - min(all_ys)

        new_xs = all_xs + [x, x + new_blk.w]
        new_ys = all_ys + [y, y + new_blk.h]
        new_bbox_w = max(new_xs) - min(new_xs)
        new_bbox_h = max(new_ys) - min(new_ys)
        bbox_area = new_bbox_w * new_bbox_h

        used_area = sum(p.area for p in placed) + new_blk.area
        fill = used_area / bbox_area if bbox_area > 0 else 0
        compact_s = min(10, fill * 14)

        # Penalise expanding the bounding box significantly
        expansion = (new_bbox_w * new_bbox_h) - (cur_bbox_w * cur_bbox_h)
        if expansion > new_blk.area * 2.5:
            compact_s *= 0.3   # severe penalty: room floats far from cluster
        elif expansion > new_blk.area * 1.5:
            compact_s *= 0.6

        # Penalise extreme aspect ratios
        bbox_ratio = new_bbox_w / new_bbox_h if new_bbox_h > 0 else 1
        if bbox_ratio < 0.4 or bbox_ratio > 2.5:
            compact_s *= 0.6
        elif bbox_ratio < 0.5 or bbox_ratio > 2.0:
            compact_s *= 0.8
    else:
        compact_s = 5.0
    score += compact_s * 4.0

    # W8: Multi-touch bonus (×2.5) — reward rooms touching multiple neighbours
    interlock_s = min(10.0, len(touching) * 3.5)
    score += interlock_s * 2.5

    # W9: Suite (×1.5)
    suite_s = 5.0
    nl = new_blk.name.lower()
    if "attach" in nl or "ensuite" in nl:
        if any("master" in t for t in touching_names):
            suite_s = 10.0
        else:
            suite_s = 0.0
    elif new_blk.type == "master":
        suite_s = 7.0
    score += suite_s * 1.5

    # W10: Alignment (×0.5)
    aligned = 0
    for p in placed:
        if abs(x - p.x) < TOL or abs(nb.x2 - p.x2) < TOL:
            aligned += 1
        if abs(y - p.y) < TOL or abs(nb.y2 - p.y2) < TOL:
            aligned += 1
    score += min(10.0, aligned * 2.0) * 0.5

    return round(score, 3)


# ══════════════════════════════════════════════════════════════════════════
# PLACEMENT ORDER
# ══════════════════════════════════════════════════════════════════════════

def _placement_order(blocks):
    """Order blocks: anchors first, dependencies after their targets."""
    priority = {
        "foyer": 100, "entrance": 100,
        "living": 90, "dining": 80,
        "kitchen": 75, "master": 70,
        "staircase": 65,
    }

    def key(b):
        base = priority.get(b.type, 30)
        nl = b.name.lower()
        if "attach" in nl or "ensuite" in nl:
            base = 69
        elif b.type == "bedroom":
            base = max(base, 50)
        elif b.type in ("bathroom", "toilet") and "attach" not in nl:
            base = max(base, 40)
        elif b.type in ("store", "utility", "wash", "pooja"):
            base = min(base, 20)
        return -base

    return sorted(blocks, key=key)


# ══════════════════════════════════════════════════════════════════════════
# MAIN PLACEMENT ENGINE
# ══════════════════════════════════════════════════════════════════════════

def _place_blocks(blocks, bx1, by1, bx2, by2):
    """
    Place blocks one by one using zone-seeded dock-and-score.

    Strategy:
    - Foyer anchors at top-center (front/road side)
    - Each block gets a zone seed position as a strong starting candidate
    - Then dock-and-score finds the best position near that seed
    """
    placed = []
    bw = bx2 - bx1
    bh = by2 - by1
    ordered = _placement_order(blocks)

    # Zone seed y-centres (relative to buildable):
    # front = top 30%, middle = middle 30%, rear = bottom 30%
    zone_seed_y = {
        "front":  by1 + bh * 0.80,   # top 20% band centre
        "middle": by1 + bh * 0.50,   # middle band centre
        "rear":   by1 + bh * 0.20,   # bottom 30% band centre
    }
    zone_seed_x = bx1 + bw / 2   # horizontal centre

    for block in ordered:
        if not placed:
            # Foyer: flush at top-centre
            fx = round(bx1 + (bw - block.w) / 2, 4)
            fy = round(by2 - block.h, 4)
            block.place_at(fx, fy)
            placed.append(block)
            print(f"    Anchor: {block.name:20s} at "
                  f"({block.x:.1f},{block.y:.1f}) "
                  f"{block.w:.1f}×{block.h:.1f}")
            continue

        # Generate dock positions from placed rooms
        docks = _dock_positions(block, placed, bx1, by1, bx2, by2)

        # SPECIAL RULE: Living Room must dock directly below the Foyer,
        # not sideways. Override dock candidates to only allow "below foyer"
        # positions for the living room.
        if block.type == "living":
            foyer = next((p for p in placed if "foyer" in p.name.lower()
                         or p.is_circ), None)
            if foyer:
                # Force below-foyer position: x-aligned with foyer, touching below
                below_y = round(foyer.y - block.h, 4)
                below_x = round(foyer.x + foyer.w / 2 - block.w / 2, 4)
                below_x = max(bx1, min(below_x, bx2 - block.w))
                below_y = max(by1, min(below_y, by2 - block.h))
                # Check no overlap
                test = Block("_t", block.w, block.h)
                test.place_at(below_x, below_y)
                ok = all(not (test.x+0.001 < p.x2 and test.x2-0.001 > p.x and
                              test.y+0.001 < p.y2 and test.y2-0.001 > p.y)
                         for p in placed)
                if ok:
                    # Keep only below-foyer docks + zone projections
                    docks_filtered = [(dx, dy, a, s, al) for dx,dy,a,s,al in docks
                                      if s in ("zone_proj", "zone_band", "below")]
                    docks_filtered.append((below_x, below_y, foyer, "below_foyer", "center"))
                    if docks_filtered:
                        docks = docks_filtered

        # Also inject zone-seeded candidate positions (not anchored to a
        # specific room, but scored normally so the best one wins)
        seed_cy = zone_seed_y.get(block.zone, zone_seed_y["middle"])
        seed_x = round(zone_seed_x - block.w / 2, 4)
        seed_y = round(seed_cy - block.h / 2, 4)
        seed_y = max(by1, min(seed_y, by2 - block.h))
        seed_x = max(bx1, min(seed_x, bx2 - block.w))

        # Find placed room closest to seed to use as fake anchor for seeded pos
        if placed:
            fake_anchor = min(placed,
                key=lambda p: abs(p.cy - seed_cy))
            # Only add seed docks if they don't overlap anything placed
            for sx_off in [0, block.w, -block.w, block.w*1.5, -block.w*1.5]:
                sx = round(seed_x + sx_off, 4)
                sx = max(bx1, min(sx, bx2 - block.w))
                test = Block("_t", block.w, block.h)
                test.place_at(sx, seed_y)
                if (test.fits_in(bx1, by1, bx2, by2) and
                        all(not (test.x + 0.001 < p.x2 and
                                 test.x2 - 0.001 > p.x and
                                 test.y + 0.001 < p.y2 and
                                 test.y2 - 0.001 > p.y)
                            for p in placed)):
                    docks.append((sx, seed_y, fake_anchor, "zone_seed", "center"))

        if not docks:
            # Try rotated
            lim = ROOM_LIMITS.get(block.type, ROOM_LIMITS["bedroom"])
            rot_w, rot_h = block.h, block.w
            if (rot_w >= lim["min_w"] and rot_w <= lim["max_w"]
                    and rot_h >= lim["min_d"] and rot_h <= lim["max_d"]):
                block.w, block.h = rot_w, rot_h
                docks = _dock_positions(block, placed, bx1, by1, bx2, by2)

        if not docks:
            # Shrink to minimum
            lim = ROOM_LIMITS.get(block.type, ROOM_LIMITS["bedroom"])
            block.w = lim["min_w"]
            block.h = lim["min_d"]
            docks = _dock_positions(block, placed, bx1, by1, bx2, by2)

        if not docks:
            print(f"    ⚠ FORCE: {block.name} — no valid dock")
            last = placed[-1]
            candidates = [
                (last.x2, last.y), (last.x - block.w, last.y),
                (last.x, last.y2), (last.x, last.y - block.h),
            ]
            for cx, cy in candidates:
                test = Block("_t", block.w, block.h)
                test.place_at(cx, cy)
                if test.fits_in(bx1, by1, bx2, by2):
                    if all(not test.overlaps(p) for p in placed):
                        block.place_at(cx, cy)
                        placed.append(block)
                        break
            else:
                block.place_at(bx1, by1)
                placed.append(block)
            continue

        # Score all positions — zone-seeded ones also get scored
        scored = []
        for (dx, dy, anchor, side, align) in docks:
            s = _score_dock(block, dx, dy, anchor,
                            placed, bx1, by1, bx2, by2)
            scored.append((s, dx, dy, anchor, side, align))
        scored.sort(key=lambda t: -t[0])

        best = scored[0]
        block.place_at(best[1], best[2])
        placed.append(block)

        touching = [p.name for p in placed[:-1] if block.shares_wall(p)]
        ext = sum([
            abs(block.x - bx1) < TOL, abs(block.x2 - bx2) < TOL,
            abs(block.y - by1) < TOL, abs(block.y2 - by2) < TOL,
        ])
        print(f"    Place: {block.name:20s} at "
              f"({block.x:.1f},{block.y:.1f}) "
              f"{block.w:.1f}×{block.h:.1f}  "
              f"score={best[0]:6.1f}  dock={best[4]:12s}  "
              f"ext={ext}  touch=[{', '.join(touching)}]")

    return placed


# ══════════════════════════════════════════════════════════════════════════
# CORRIDOR GENERATION
# ══════════════════════════════════════════════════════════════════════════

def _find_corridor_gap(placed, bx1, by1, bx2, by2):
    """Find gap between rooms for corridor. Falls back to insertion."""
    non_circ = [b for b in placed if not b.is_circ]
    if len(non_circ) < 3:
        return None

    corr_thickness = 1.2
    best = None
    best_touches = 0

    # Horizontal candidates
    y_edges = sorted(set(
        round(v, 2) for b in placed for v in [b.y, b.y2]
    ))
    for i in range(len(y_edges) - 1):
        gap_bot = y_edges[i]
        gap_top = y_edges[i + 1]
        gap_h = gap_top - gap_bot
        if gap_h < corr_thickness - TOL or gap_h > corr_thickness * 2:
            continue

        rooms_above = [b for b in non_circ if abs(b.y - gap_top) < TOL]
        rooms_below = [b for b in non_circ if abs(b.y2 - gap_bot) < TOL]
        if not rooms_above or not rooms_below:
            # Need rooms on BOTH sides to form a meaningful corridor
            continue

        # Corridor spans only the x-overlap between rooms above and rooms below
        above_x1 = min(b.x for b in rooms_above)
        above_x2 = max(b.x2 for b in rooms_above)
        below_x1 = min(b.x for b in rooms_below)
        below_x2 = max(b.x2 for b in rooms_below)

        cx1 = min(above_x1, below_x1)
        cx2 = max(above_x2, below_x2)

        corr = Block("Corridor", cx2 - cx1, corr_thickness)
        corr.place_at(cx1, gap_bot)
        corr.is_circ = True

        if not corr.fits_in(bx1, by1, bx2, by2):
            continue
        if any(corr.overlaps(b) for b in placed):
            continue

        touches = sum(1 for b in non_circ if corr.touches(b))
        if touches > best_touches:
            best_touches = touches
            best = Block("Corridor", corr.w, corr.h)
            best.place_at(corr.x, corr.y)
            best.is_circ = True

    # Vertical candidates
    x_edges = sorted(set(
        round(v, 2) for b in placed for v in [b.x, b.x2]
    ))
    for i in range(len(x_edges) - 1):
        gap_left = x_edges[i]
        gap_right = x_edges[i + 1]
        gap_w = gap_right - gap_left
        if gap_w < corr_thickness - TOL or gap_w > corr_thickness * 2:
            continue

        rooms_right = [b for b in non_circ if abs(b.x - gap_right) < TOL]
        rooms_left  = [b for b in non_circ if abs(b.x2 - gap_left) < TOL]
        if not rooms_right and not rooms_left:
            continue

        relevant = rooms_right + rooms_left
        cy1 = min(b.y for b in relevant)
        cy2 = max(b.y2 for b in relevant)

        corr = Block("Corridor", corr_thickness, cy2 - cy1)
        corr.place_at(gap_left, cy1)
        corr.is_circ = True

        if not corr.fits_in(bx1, by1, bx2, by2):
            continue
        if any(corr.overlaps(b) for b in placed):
            continue

        touches = sum(1 for b in non_circ if corr.touches(b))
        if touches > best_touches:
            best_touches = touches
            best = Block("Corridor", corr.w, corr.h)
            best.place_at(corr.x, corr.y)
            best.is_circ = True

    # Fallback: insert below foyer by shifting rooms down
    if best is None:
        foyer = next((b for b in placed if "foyer" in b.name.lower()), None)
        if foyer:
            corr_y = foyer.y - corr_thickness
            cx1 = min(b.x for b in placed)
            cx2 = max(b.x2 for b in placed)

            corr = Block("Corridor", cx2 - cx1, corr_thickness)
            corr.place_at(cx1, corr_y)
            corr.is_circ = True

            if corr.fits_in(bx1, by1, bx2, by2):
                overlap_rooms = [b for b in placed
                                 if corr.overlaps(b) and b is not foyer]
                if overlap_rooms:
                    shift = corr_thickness + TOL
                    for b in placed:
                        if b is not foyer and not b.is_circ:
                            b.place_at(b.x, b.y - shift)
                    all_fit = all(b.fits_in(bx1, by1, bx2, by2) for b in placed)
                    if all_fit:
                        best = corr
                        best_touches = sum(1 for b in non_circ
                                           if corr.touches(b))

    if best and best_touches >= 1:
        print(f"    Corridor: ({best.x:.1f},{best.y:.1f}) "
              f"{best.w:.1f}×{best.h:.1f}  touches={best_touches}")
        return best
    return None


# ══════════════════════════════════════════════════════════════════════════
# CIRCULATION FIX
# ══════════════════════════════════════════════════════════════════════════

def _fix_circulation(placed, bx1, by1, bx2, by2):
    """Check + fix reachability."""
    fixes = []
    circ = [b for b in placed if b.is_circ]
    if not circ:
        return fixes

    n = len(placed)
    adj = {i: set() for i in range(n)}
    for i in range(n):
        for j in range(i + 1, n):
            if placed[i].shares_wall(placed[j]) or placed[i].touches(placed[j]):
                adj[i].add(j)
                adj[j].add(i)

    ci = {i for i, b in enumerate(placed) if b.is_circ}
    reached = set(ci)
    front = set(ci)
    for _ in range(3):
        nxt = set()
        for nd in front:
            for nb_i in adj[nd]:
                if nb_i not in reached:
                    reached.add(nb_i)
                    nxt.add(nb_i)
        front = nxt

    for i in range(n):
        if i in reached or placed[i].is_circ:
            continue
        block = placed[i]
        nearest = min(circ,
                      key=lambda c: math.hypot(c.cx - block.cx,
                                               c.cy - block.cy))
        for dx, dy in [
            (nearest.x2, nearest.y),
            (nearest.x - block.w, nearest.y),
            (nearest.x, nearest.y2),
            (nearest.x, nearest.y - block.h),
            (nearest.x2, nearest.y2 - block.h),
            (nearest.x - block.w, nearest.y2 - block.h),
        ]:
            test = Block("_t", block.w, block.h)
            test.place_at(dx, dy)
            if not test.fits_in(bx1, by1, bx2, by2):
                continue
            if all(not test.overlaps(p) for p in placed if p is not block):
                block.place_at(dx, dy)
                fixes.append(f"Nudged {block.name} → ({dx:.1f},{dy:.1f})")
                break

    return fixes


# ══════════════════════════════════════════════════════════════════════════
# EXTERNAL WALLS / DOORS / WINDOWS
# ══════════════════════════════════════════════════════════════════════════

def _external_walls(block, placed):
    ext = {}
    for wall in ("top", "bottom", "left", "right"):
        coverage = block.wall_coverage(wall, placed)
        ext[wall] = coverage < 0.5
    return ext


def _door_geom(x, y, w, h, dw, wall, ext, is_main=False):
    if wall == "top":
        cx = round(x + (w - dw) / 2, 4)
        return {
            "wall": "top", "external": ext.get("top", False),
            "is_main_entrance": is_main,
            "start": (cx, round(y + h, 4)),
            "end": (round(cx + dw, 4), round(y + h, 4)),
            "width": dw,
            "swing_center": (cx, round(y + h, 4)),
            "swing_radius": dw,
            "swing_start_angle": 180, "swing_end_angle": 270,
        }
    elif wall == "bottom":
        cx = round(x + (w - dw) / 2, 4)
        return {
            "wall": "bottom", "external": ext.get("bottom", False),
            "is_main_entrance": is_main,
            "start": (cx, round(y, 4)),
            "end": (round(cx + dw, 4), round(y, 4)),
            "width": dw,
            "swing_center": (cx, round(y, 4)),
            "swing_radius": dw,
            "swing_start_angle": 0, "swing_end_angle": 90,
        }
    elif wall == "left":
        cy = round(y + (h - dw) / 2, 4)
        return {
            "wall": "left", "external": ext.get("left", False),
            "is_main_entrance": is_main,
            "start": (round(x, 4), cy),
            "end": (round(x, 4), round(cy + dw, 4)),
            "width": dw,
            "swing_center": (round(x, 4), cy),
            "swing_radius": dw,
            "swing_start_angle": 270, "swing_end_angle": 360,
        }
    else:
        cy = round(y + (h - dw) / 2, 4)
        return {
            "wall": "right", "external": ext.get("right", False),
            "is_main_entrance": is_main,
            "start": (round(x + w, 4), cy),
            "end": (round(x + w, 4), round(cy + dw, 4)),
            "width": dw,
            "swing_center": (round(x + w, 4), cy),
            "swing_radius": dw,
            "swing_start_angle": 90, "swing_end_angle": 180,
        }


def _place_door(block, ext, placed, skill_ctx):
    name = block.name.lower()
    x, y, w, h = block.x, block.y, block.w, block.h
    dw = block.door_width

    if block.is_circ and "foyer" not in name and "entrance" not in name:
        return None

    if "foyer" in name or "entrance" in name or "lobby" in name:
        if ext.get("top"):
            wall = "top"
        elif ext.get("left"):
            wall = "left"
        elif ext.get("right"):
            wall = "right"
        else:
            wall = "top"
        return _door_geom(x, y, w, h, dw, wall, ext, is_main=True)

    # Find wall facing circulation
    best_wall = None
    for other in placed:
        if not other.is_circ:
            continue
        edge = block.shares_wall(other)
        if edge is None and block.touches(other):
            if abs(block.x2 - other.x) < TOL:
                edge = "right"
            elif abs(block.x - other.x2) < TOL:
                edge = "left"
            elif abs(block.y2 - other.y) < TOL:
                edge = "top"
            elif abs(block.y - other.y2) < TOL:
                edge = "bottom"
        if edge:
            best_wall = edge
            break

    if best_wall is None:
        for wn in ["top", "bottom", "left", "right"]:
            if not ext.get(wn, True):
                best_wall = wn
                break
    if best_wall is None:
        best_wall = "top"

    return _door_geom(x, y, w, h, dw, best_wall, ext, is_main=False)


def _place_window(block, ext, skill_ctx):
    if not block.has_window:
        return None
    if block.type in ("bathroom", "toilet", "corridor", "store",
                      "wash", "foyer", "entrance"):
        return None

    x, y, w, h = block.x, block.y, block.w, block.h
    ww = skill_ctx.get("door_windows", {}).get("window_min_width", 1.0)

    if block.type in ("living",):
        pref = ["top", "left", "right", "bottom"]
    elif block.type == "dining":
        pref = ["top", "right", "left", "bottom"]
    elif block.type == "kitchen":
        pref = ["left", "bottom", "right", "top"]
    else:
        pref = ["bottom", "left", "right", "top"]

    wall = None
    for wn in pref:
        if ext.get(wn, False):
            wall = wn
            break
    if wall is None:
        return None

    if wall == "top":
        cx = round(x + (w - ww) / 2, 4)
        return {"wall": "top",
                "start": (cx, round(y + h, 4)),
                "end": (round(cx + ww, 4), round(y + h, 4))}
    elif wall == "bottom":
        cx = round(x + (w - ww) / 2, 4)
        return {"wall": "bottom",
                "start": (cx, round(y, 4)),
                "end": (round(cx + ww, 4), round(y, 4))}
    elif wall == "left":
        cy = round(y + (h - ww) / 2, 4)
        return {"wall": "left",
                "start": (round(x, 4), cy),
                "end": (round(x, 4), round(cy + ww, 4))}
    else:
        cy = round(y + (h - ww) / 2, 4)
        return {"wall": "right",
                "start": (round(x + w, 4), cy),
                "end": (round(x + w, 4), round(cy + ww, 4))}


# ══════════════════════════════════════════════════════════════════════════
# SCORING
# ══════════════════════════════════════════════════════════════════════════

def _house_rect(placed):
    if not placed:
        return {"x": 0, "y": 0, "width": 0, "depth": 0}
    return {
        "x": round(min(b.x for b in placed), 4),
        "y": round(min(b.y for b in placed), 4),
        "width": round(max(b.x2 for b in placed) - min(b.x for b in placed), 4),
        "depth": round(max(b.y2 for b in placed) - min(b.y for b in placed), 4),
    }


def _score_layout(placed):
    hr = _house_rect(placed)
    scores = {}
    issues = []
    hy1, hy2 = hr["y"], hr["y"] + hr["depth"]
    hcy = (hy1 + hy2) / 2

    beds = [b for b in placed if b.type in ("bedroom", "master")]
    if beds:
        rear = sum(1 for b in beds if b.cy < hcy)
        scores["S1_privacy"] = round(10 * rear / len(beds), 1)
        if rear < len(beds):
            issues.append(f"S1: {len(beds)-rear} bed(s) not rear")
    else:
        scores["S1_privacy"] = 10.0

    liv = next((b for b in placed if b.type == "living"), None)
    if liv:
        scores["S2_living"] = 10.0 if liv.cy > hcy else 3.0
        if liv.cy <= hcy:
            issues.append("S2: Living not front")
    else:
        scores["S2_living"] = 10.0

    kit = next((b for b in placed if b.type == "kitchen"), None)
    din = next((b for b in placed if b.type == "dining"), None)
    if kit and din:
        adj = kit.shares_wall(din) is not None or kit.touches(din)
        scores["S3_kit_din"] = 10.0 if adj else 3.0
        if not adj:
            issues.append("S3: Kitchen/dining not adjacent")
    else:
        scores["S3_kit_din"] = 10.0

    wet = [b for b in placed if b.is_wet or b.plumbing]
    if len(wet) >= 2:
        xs = [b.x for b in wet] + [b.x2 for b in wet]
        spread = max(xs) - min(xs)
        scores["S4_plumb"] = round(max(0, 10 - max(0, spread - 4) * 1.5), 1)
        if spread > 6:
            issues.append(f"S4: Plumbing {spread:.1f}m")
    else:
        scores["S4_plumb"] = 10.0

    ratio = hr["width"] / hr["depth"] if hr["depth"] > 0 else 1
    if 0.5 <= ratio <= 2.0:
        scores["S5_aspect"] = 10.0
    elif 0.35 <= ratio <= 2.5:
        scores["S5_aspect"] = 5.0
        issues.append(f"S5: Aspect {ratio:.2f}")
    else:
        scores["S5_aspect"] = 1.0
        issues.append(f"S5: Aspect {ratio:.2f}")

    total_adj = met_adj = 0
    for b in placed:
        for t in b.adjacent_to:
            total_adj += 1
            m = next((o for o in placed
                      if t.lower() in o.name.lower() and o is not b), None)
            if m and (b.shares_wall(m) or b.touches(m)):
                met_adj += 1
    if total_adj > 0:
        scores["S6_adj"] = round(10 * met_adj / total_adj, 1)
        if met_adj < total_adj:
            issues.append(f"S6: {total_adj-met_adj}/{total_adj} adj unmet")
    else:
        scores["S6_adj"] = 10.0

    circ_blks = [b for b in placed if b.is_circ]
    non_circ = [b for b in placed if not b.is_circ]
    if circ_blks and non_circ:
        n = len(placed)
        ag = {i: set() for i in range(n)}
        for i in range(n):
            for j in range(i + 1, n):
                if (placed[i].shares_wall(placed[j])
                        or placed[i].touches(placed[j])):
                    ag[i].add(j)
                    ag[j].add(i)
        ci = {i for i, b in enumerate(placed) if b.is_circ}
        reached = set(ci)
        front = set(ci)
        for _ in range(3):
            nxt = set()
            for nd in front:
                for nb_i in ag[nd]:
                    if nb_i not in reached:
                        reached.add(nb_i)
                        nxt.add(nb_i)
            front = nxt
        unr = [i for i in range(n)
               if i not in reached and not placed[i].is_circ]
        scores["S7_circ"] = round(
            10 * (len(non_circ) - len(unr)) / len(non_circ), 1
        )
        if unr:
            issues.append(
                f"S7: Unreachable: "
                f"{', '.join(placed[i].name for i in unr)}"
            )
    else:
        scores["S7_circ"] = 5.0

    foy = next((b for b in placed if "foyer" in b.name.lower()), None)
    if foy:
        scores["S8_foyer"] = 10.0 if foy.cy > hcy else 3.0
    else:
        scores["S8_foyer"] = 2.0
        issues.append("S8: No foyer")

    olaps = sum(1 for i in range(len(placed))
                for j in range(i + 1, len(placed))
                if placed[i].overlaps(placed[j]))
    scores["S9_overlap"] = 10.0 if olaps == 0 else max(0, 10 - olaps * 5)
    if olaps:
        issues.append(f"S9: {olaps} overlap(s)")

    master = next((b for b in placed if b.type == "master"), None)
    attach = next((b for b in placed
                   if "attach" in b.name.lower()
                   or "ensuite" in b.name.lower()), None)
    if master and attach:
        adj = (master.shares_wall(attach) is not None
               or master.touches(attach))
        scores["S10_suite"] = 10.0 if adj else 0.0
        if not adj:
            issues.append("S10: Suite not adjacent")
    else:
        scores["S10_suite"] = 10.0

    if non_circ:
        avg_t = sum(
            sum(1 for o in placed
                if o is not b and (b.shares_wall(o) or b.touches(o)))
            for b in non_circ
        ) / len(non_circ)
        scores["S11_interlock"] = round(min(10, avg_t * 3.0), 1)
    else:
        scores["S11_interlock"] = 5.0

    total = round(
        sum(scores.values()) / len(scores) * 10, 1
    ) if scores else 0
    return {
        "total": min(total, 100),
        "breakdown": scores,
        "issues": issues,
    }


# ══════════════════════════════════════════════════════════════════════════
# ROOM GEOMETRY OUTPUT
# ══════════════════════════════════════════════════════════════════════════

def _room_geom(block, placed, skill_ctx):
    ext = _external_walls(block, placed)
    is_f = ("foyer" in block.name.lower()
            or "entrance" in block.name.lower())

    door = None
    if not (block.is_circ and not is_f):
        door = _place_door(block, ext, placed, skill_ctx)

    window = _place_window(block, ext, skill_ctx)

    return {
        "name": block.name,
        "type": block.type,
        "label": block.label,
        "x": block.x, "y": block.y,
        "width": block.w, "depth": block.h,
        "area": block.area,
        "zone": block.zone,
        "inner_poly": [
            (block.x, block.y), (block.x2, block.y),
            (block.x2, block.y2), (block.x, block.y2),
        ],
        "external_walls": ext,
        "door": door,
        "window": window,
        "has_window": window is not None,
        "plumbing": block.plumbing or block.is_wet,
        "is_corridor": (block.is_circ
                        and "corridor" in block.name.lower()),
        "is_foyer": is_f,
        "is_circulation": block.is_circ,
        "adjacent_to": block.adjacent_to,
    }


# ══════════════════════════════════════════════════════════════════════════
# ASCII MAP
# ══════════════════════════════════════════════════════════════════════════

def _ascii_map(placed):
    if not placed:
        return ""
    hr = _house_rect(placed)
    if hr["width"] <= 0 or hr["depth"] <= 0:
        return ""

    target_cols = 60
    scale_x = target_cols / hr["width"]
    scale_y = scale_x * 0.5
    cols = max(int(hr["width"] * scale_x) + 1, 10)
    rows = max(int(hr["depth"] * scale_y) + 1, 5)

    grid = [[" "] * cols for _ in range(rows)]

    for block in placed:
        c1 = max(0, min(int((block.x - hr["x"]) * scale_x), cols - 1))
        c2 = max(c1 + 1, min(int((block.x2 - hr["x"]) * scale_x), cols))
        r1 = max(0, min(int((block.y - hr["y"]) * scale_y), rows - 1))
        r2 = max(r1 + 1, min(int((block.y2 - hr["y"]) * scale_y), rows))

        for c in range(c1, c2):
            if r1 < rows:
                grid[r1][c] = "─"
            if r2 - 1 < rows:
                grid[r2 - 1][c] = "─"
        for r in range(r1, r2):
            if c1 < cols:
                grid[r][c1] = "│"
            if c2 - 1 < cols:
                grid[r][c2 - 1] = "│"

        if r1 < rows and c1 < cols:
            grid[r1][c1] = "┌"
        if r1 < rows and c2 - 1 < cols:
            grid[r1][c2 - 1] = "┐"
        if r2 - 1 < rows and c1 < cols:
            grid[r2 - 1][c1] = "└"
        if r2 - 1 < rows and c2 - 1 < cols:
            grid[r2 - 1][c2 - 1] = "┘"

        fill = "░" if block.is_circ else " "
        for r in range(r1 + 1, r2 - 1):
            for c in range(c1 + 1, c2 - 1):
                if r < rows and c < cols:
                    grid[r][c] = fill

        label = block.label
        inner_w = c2 - c1 - 2
        inner_h = r2 - r1 - 2
        if inner_w >= 2 and inner_h >= 1:
            if len(label) > inner_w:
                label = label[:inner_w]
            mid_r = r1 + 1 + inner_h // 2
            mid_c = c1 + 1 + (inner_w - len(label)) // 2
            for ci, ch in enumerate(label):
                gc = mid_c + ci
                if 0 <= mid_r < rows and 0 <= gc < cols:
                    grid[mid_r][gc] = ch

            dim = f"{block.w:.1f}x{block.h:.1f}"
            dim_r = mid_r + 1
            if dim_r < r2 - 1 and len(dim) <= inner_w:
                dim_c = c1 + 1 + (inner_w - len(dim)) // 2
                for ci, ch in enumerate(dim):
                    gc = dim_c + ci
                    if 0 <= dim_r < rows and 0 <= gc < cols:
                        grid[dim_r][gc] = ch

    lines = ["    ← FRONT (road) ──────────────────────────────────"]
    for r in reversed(range(rows)):
        lines.append("    " + "".join(grid[r]))
    lines.append("    ← REAR (garden) ─────────────────────────────────")
    return "\n".join(lines)


# ══════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ══════════════════════════════════════════════════════════════════════════

def layout_plan(rooms, buildable):
    ox = buildable["origin_x"]
    oy = buildable["origin_y"]
    bw = buildable["width"]
    bd = buildable["depth"]
    bx1, by1, bx2, by2 = ox, oy, ox + bw, oy + bd

    print(f"\n  Honeycomb v9.1 — {len(rooms)} rooms, "
          f"buildable {bw:.1f}×{bd:.1f}m")

    # Create blocks — skip any corridor (generated later)
    blocks = []
    anchor_block = None   # explicit foyer/entrance if present

    for r in rooms:
        name = r.get("name", "Room").lower()
        if "corridor" in name:
            continue        # corridor is auto-generated after placement
        b = make_block(r)
        if "foyer" in name or "entrance" in name or "lobby" in name:
            anchor_block = b   # explicit foyer from user
        else:
            blocks.append(b)

    if anchor_block is not None:
        # User supplied an explicit foyer/entrance — use it as anchor
        all_blocks = [anchor_block] + blocks
    else:
        # No explicit foyer: find Living Room and use it as the front anchor.
        # Mark it is_foyer so DXF draws the entrance marker on it.
        living = next((b for b in blocks if b.type == "living"), None)
        if living:
            living.is_circ = False   # living is not circulation
            living._label = None
            # Create a small virtual foyer *attached* to living room
            # rather than a separate block — just flag living as entry point
            foyer_block = make_block({
                "name": "Foyer", "width": 2.0, "depth": 1.5,
                "zone": "front", "has_window": False, "door_width": 1.0,
            })
            foyer_block.is_circ = True
            # Put foyer at top edge of living room (will be placed first,
            # living room docks directly below it — no gap)
            all_blocks = [foyer_block] + blocks
        else:
            # No living room either — create minimal foyer
            foyer_block = make_block({
                "name": "Foyer", "width": 2.0, "depth": 1.5,
                "zone": "front", "has_window": False, "door_width": 1.0,
            })
            foyer_block.is_circ = True
            all_blocks = [foyer_block] + blocks

    # Place blocks
    placed = _place_blocks(all_blocks, bx1, by1, bx2, by2)

    # Generate corridor
    bedroom_ct = sum(1 for b in placed
                     if b.type in ("bedroom", "master"))
    if bedroom_ct >= 2 or len(placed) >= 4:
        corr = _find_corridor_gap(placed, bx1, by1, bx2, by2)
        if corr:
            placed.append(corr)

    # Fix circulation
    fixes = _fix_circulation(placed, bx1, by1, bx2, by2)
    for f in fixes:
        print(f"    🔧 {f}")

    hr = _house_rect(placed)
    return placed, hr


def process_option(option, skill_ctx):
    plot = option["plot"]
    sb = option["setbacks"]
    w_ext = skill_ctx.get("walls", {}).get("external", 0.23)
    w_int = skill_ctx.get("walls", {}).get("internal", 0.115)

    buildable = buildable_corners(plot["width"], plot["depth"], sb)
    raw_rooms = option.get("floors", [{}])[0].get("rooms", [])

    placed, house_rect = layout_plan(raw_rooms, buildable)

    score = _score_layout(placed)
    print(f"\n  Score: {score['total']}/100")
    for iss in score["issues"]:
        print(f"    ⚠ {iss}")

    geoms = [_room_geom(b, placed, skill_ctx) for b in placed]

    # ASCII map
    map_blocks = []
    for b in placed:
        mb = Block(b.name, b.w, b.h, zone=b.zone,
                   has_window=b.has_window)
        mb.place_at(b.x, b.y)
        mb.is_circ = b.is_circ
        map_blocks.append(mb)
    print("\n" + _ascii_map(map_blocks))

    return {
        "option_id": option.get("option_id", 1),
        "description": option.get("description", ""),
        "plot_corners": plot_corners(plot["width"], plot["depth"]),
        "buildable_corners": buildable,
        "house_rect": house_rect,
        "setback_lines": setback_lines(
            plot["width"], plot["depth"], sb
        ),
        "rooms": geoms,
        "wall_thickness": {"external": w_ext, "internal": w_int},
        "csp": {
            "score": score["total"],
            "breakdown": score["breakdown"],
            "issues": score["issues"],
            "repairs": [],
        },
        "meta": {
            "plot_width": plot["width"],
            "plot_depth": plot["depth"],
            "house_width": round(house_rect["width"], 2),
            "house_depth": round(house_rect["depth"], 2),
            "total_rooms": len(geoms),
            "total_area": round(
                sum(r["area"] for r in geoms), 2
            ),
            "max_built_up": option.get("max_built_up", 0),
        },
    }


def process_plan(plan, skill_path=None):
    ctx = (get_full_skill_context(skill_path)
           if skill_path else get_full_skill_context())
    return {
        "geometry_options": [
            process_option(o, ctx)
            for o in plan.get("options", [])
        ]
    }


# ══════════════════════════════════════════════════════════════════════════
# TEST
# ══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    test = {
        "options": [{
            "option_id": 1,
            "description": "2BHK test",
            "plot": {"width": 40.0, "depth": 40.0},
            "setbacks": {
                "front": 3.0, "rear": 2.0,
                "left": 1.5, "right": 1.5
            },
            "far": 1.5, "max_built_up": 2400.0,
            "floors": [{"level": 0, "rooms": [
                {"name": "Living Room", "width": 5.0,
                 "depth": 5.0, "zone": "front",
                 "has_window": True, "door_width": 1.0,
                 "adjacent_to": ["dining"]},
                {"name": "Kitchen", "width": 3.5,
                 "depth": 4.0, "zone": "middle",
                 "has_window": True, "door_width": 0.8,
                 "plumbing": True},
                {"name": "Bedroom 1", "width": 4.0,
                 "depth": 4.0, "zone": "rear",
                 "has_window": True, "door_width": 0.8},
                {"name": "Bedroom 2", "width": 4.0,
                 "depth": 4.0, "zone": "rear",
                 "has_window": True, "door_width": 0.8},
                {"name": "Bathroom", "width": 2.0,
                 "depth": 2.5, "zone": "middle",
                 "has_window": False, "door_width": 0.7,
                 "plumbing": True},
            ]}]
        }]
    }

    result = process_plan(test)
    geo = result["geometry_options"][0]

    print("\n" + "=" * 70)
    print("HONEYCOMB LAYOUT v9.1 (complete)")
    print("=" * 70)
    hr = geo["house_rect"]
    print(f"House: {hr['width']:.1f}m × {hr['depth']:.1f}m  "
          f"ratio={hr['width']/max(hr['depth'],0.1):.2f}")
    print(f"Area: {geo['meta']['total_area']} sqm")
    print(f"Score: {geo['csp']['score']}/100")

    hdr = (f"{'Room':<22} {'Label':<10} {'Zone':<8} "
           f"{'Position':<28} {'Size':<10} {'Area':<7} "
           f"{'Ext':<16} {'Door':<8} {'Win':<8}")
    print(f"\n{hdr}")
    print("-" * 120)

    for r in geo["rooms"]:
        pos = (f"({r['x']:.1f},{r['y']:.1f})→"
               f"({r['x']+r['width']:.1f},"
               f"{r['y']+r['depth']:.1f})")
        sz = f"{r['width']:.1f}×{r['depth']:.1f}"
        ext = (" ".join(
            k for k, v in r["external_walls"].items() if v
        ) or "—")
        dw = r["door"]["wall"] if r["door"] else "—"
        wn = r["window"]["wall"] if r["window"] else "—"
        circ = " ★" if r.get("is_circulation") else ""
        print(f"{r['name']:<22} "
              f"{r.get('label',''):<10} "
              f"{r['zone']:<8} "
              f"{pos:<28} {sz:<10} {r['area']:<7.1f} "
              f"{ext:<16} {dw:<8} {wn:<8}{circ}")

    print("\n" + "=" * 70)
    if geo["csp"]["issues"]:
        print("ISSUES:")
        for iss in geo["csp"]["issues"]:
            print(f"  ⚠ {iss}")
    print("=" * 70)