"""
math_engine.py v5.1
--------------------
Architecturally intelligent room placement:
- Three-zone system (front/middle/rear)
- Enforces room relationships and adjacency
- Plumbing core alignment
- External wall detection for windows
- Corridor placement for circulation
- Fixed: corridor width clamped, door placement respects wing side
"""

import os, sys, math
sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from utils.skill_loader import get_full_skill_context

TOL = 0.02  # tolerance for coordinate comparisons


# ── Helpers ───────────────────────────────────────────────────────────────

def plot_corners(w, d):
    return {
        "bottom_left": (0, 0),
        "bottom_right": (w, 0),
        "top_right": (w, d),
        "top_left": (0, d)
    }


def buildable_corners(pw, pd, sb):
    x1, y1 = sb["left"], sb["rear"]
    x2, y2 = pw - sb["right"], pd - sb["front"]
    return {
        "bottom_left": (x1, y1),
        "bottom_right": (x2, y1),
        "top_right": (x2, y2),
        "top_left": (x1, y2),
        "width": round(x2 - x1, 4),
        "depth": round(y2 - y1, 4),
        "origin_x": x1,
        "origin_y": y1,
    }


def setback_lines(pw, pd, sb):
    f, r, l, ri = sb["front"], sb["rear"], sb["left"], sb["right"]
    return [
        {"label": "front", "start": (0, pd - f), "end": (pw, pd - f)},
        {"label": "rear", "start": (0, r), "end": (pw, r)},
        {"label": "left", "start": (l, 0), "end": (l, pd)},
        {"label": "right", "start": (pw - ri, 0), "end": (pw - ri, pd)},
    ]


# ── Zone assignment ───────────────────────────────────────────────────────

def assign_zones(rooms, buildable_depth):
    """
    Assign y-coordinates based on zone:
    - Front zone: top 1/3 (facing road)
    - Middle zone: middle 1/3
    - Rear zone: bottom 1/3 (private/garden)
    """
    zone_height = buildable_depth / 3.0
    
    for room in rooms:
        zone = room.get("zone", "middle").lower()
        
        if zone == "front":
            room["y"] = 2 * zone_height  # top
        elif zone == "rear":
            room["y"] = 0  # bottom
        else:  # middle
            room["y"] = zone_height
    
    return rooms


def validate_zone_compliance(rooms):
    """
    Check if any room violates zone rules and auto-correct.
    Returns (corrected_rooms, violations)
    """
    violations = []
    
    for room in rooms:
        name = room.get("name", "").lower()
        zone = room.get("zone", "").lower()
        
        # Living room must be front
        if "living" in name and zone != "front":
            violations.append(f"Living room must be in front zone, correcting")
            room["zone"] = "front"
        
        # Bedrooms must be rear
        if "bedroom" in name and zone != "rear":
            violations.append(f"Bedroom must be in rear zone, correcting")
            room["zone"] = "rear"
        
        # Kitchen should not be front
        if "kitchen" in name and zone == "front":
            violations.append(f"Kitchen should not be in front zone, moving to middle")
            room["zone"] = "middle"
        
        # Bathroom not front
        if "bathroom" in name and zone == "front":
            violations.append(f"Bathroom cannot be in front zone, moving to rear")
            room["zone"] = "rear"
        
        # Corridor typically middle
        if "corridor" in name and zone not in ["middle", "rear"]:
            room["zone"] = "middle"
    
    return rooms, violations


# ── Adjacency enforcement ─────────────────────────────────────────────────

def group_adjacent_rooms(rooms):
    """
    Group rooms that need to be adjacent based on 'adjacent_to' field.
    Returns a list of room groups that should be placed together.
    """
    # Create adjacency graph — initialise ALL indices first
    adj_map = {i: set() for i in range(len(rooms))}
    for i, room in enumerate(rooms):
        if "adjacent_to" in room:
            targets = room["adjacent_to"]
            for j, other in enumerate(rooms):
                if i != j and any(t in other.get("name", "").lower() for t in targets):
                    adj_map[i].add(j)
                    adj_map[j].add(i)
    
    # Find connected components
    visited = set()
    groups = []
    
    for i in range(len(rooms)):
        if i not in visited:
            group = []
            stack = [i]
            while stack:
                node = stack.pop()
                if node not in visited:
                    visited.add(node)
                    group.append(node)
                    stack.extend(adj_map[node] - visited)
            if group:
                groups.append(group)
    
    return groups


def place_adjacent_rooms(rooms, groups, start_x, zone_y, zone_width):
    """
    Place rooms within a zone, ensuring adjacent groups stay together.
    """
    placed = []
    x_cursor = start_x
    
    # Process groups first
    grouped_indices = set()
    for group in groups:
        if len(group) > 1:  # Only groups with multiple rooms
            group_rooms = [rooms[i] for i in group]
            group_width = sum(r.get("width", 3.0) for r in group_rooms)
            
            if x_cursor + group_width <= zone_width:
                for room in group_rooms:
                    room["x"] = x_cursor
                    placed.append(room)
                    x_cursor += room["width"]
                    grouped_indices.add(rooms.index(room))
    
    # Place remaining rooms
    for i, room in enumerate(rooms):
        if i not in grouped_indices:
            room["x"] = x_cursor
            placed.append(room)
            x_cursor += room["width"]
    
    return placed


# ── Plumbing core alignment ───────────────────────────────────────────────

def align_plumbing_core(rooms):
    """
    Align bathrooms and kitchen along shared walls for plumbing efficiency.
    """
    plumbing_rooms = [r for r in rooms if r.get("plumbing", False)]
    
    if len(plumbing_rooms) >= 2:
        # Sort by x-coordinate to group them
        plumbing_rooms.sort(key=lambda r: r.get("x", 0))
        
        # Ensure they are adjacent horizontally
        for i in range(1, len(plumbing_rooms)):
            prev = plumbing_rooms[i-1]
            curr = plumbing_rooms[i]
            
            # If not adjacent, adjust x position
            expected_x = prev["x"] + prev["width"]
            if abs(curr["x"] - expected_x) > TOL:
                curr["x"] = expected_x
    
    return rooms


# ── Main layout function ──────────────────────────────────────────────────

# ── Room size limits (architectural standards) ───────────────────────────
ROOM_SIZE_LIMITS = {
    "living":   {"min_w":4.0,"max_w":7.0,"min_d":4.0,"max_d":7.0},
    "dining":   {"min_w":3.0,"max_w":5.0,"min_d":3.5,"max_d":5.0},
    "kitchen":  {"min_w":2.5,"max_w":5.0,"min_d":3.0,"max_d":5.0},
    "bedroom":  {"min_w":3.0,"max_w":5.0,"min_d":3.5,"max_d":5.5},
    "master":   {"min_w":4.0,"max_w":6.0,"min_d":4.0,"max_d":6.0},
    "bathroom": {"min_w":1.5,"max_w":3.0,"min_d":2.0,"max_d":3.5},
    "toilet":   {"min_w":1.2,"max_w":2.0,"min_d":1.5,"max_d":2.5},
    "study":    {"min_w":2.5,"max_w":4.0,"min_d":2.5,"max_d":4.0},
    "store":    {"min_w":1.5,"max_w":3.0,"min_d":1.5,"max_d":3.0},
    "corridor": {"min_w":1.2,"max_w":1.8,"min_d":1.2,"max_d":1.8},
    "entrance": {"min_w":2.0,"max_w":4.0,"min_d":2.0,"max_d":4.0},
    "foyer":    {"min_w":2.0,"max_w":3.5,"min_d":2.0,"max_d":3.5},
    "garage":   {"min_w":3.0,"max_w":6.0,"min_d":5.0,"max_d":7.0},
}


def clamp_room_sizes(rooms):
    """Enforce min/max room sizes. Prevents AI from generating 53sqm bedrooms."""
    for room in rooms:
        name = room.get("name","").lower()
        for key, lim in ROOM_SIZE_LIMITS.items():
            if key in name:
                w = room.get("width", lim["min_w"])
                d = room.get("depth", lim["min_d"])
                room["width"] = round(max(lim["min_w"], min(w, lim["max_w"])), 2)
                room["depth"] = round(max(lim["min_d"], min(d, lim["max_d"])), 2)
                break
    return rooms


def split_left_right(zone_rooms):
    """
    Split rooms into LEFT and RIGHT wings around the center corridor.

    Rules:
    - Attached Bathroom always goes on the SAME side as Master Bedroom
    - Common Bathroom goes on the RIGHT (opposite to master suite)
    - Kitchen goes LEFT (same side as service/plumbing stack)
    - Dining Room goes RIGHT (balances kitchen)
    - Remaining bedrooms split evenly by count, balancing total width
    - Result: both wings have roughly equal width so the house looks rectangular
    """
    if not zone_rooms:
        return [], []

    left, right = [], []
    assigned = set()
    names = {i: r.get("name","").lower() for i,r in enumerate(zone_rooms)}

    def is_type(name, *keywords):
        return any(k in name for k in keywords)

    # ── Rule 1: Master Bedroom + Attached Bathroom → LEFT together ────────
    master_idx = next((i for i,n in names.items() if "master" in n), None)
    attach_idx = next((i for i,n in names.items() if "attach" in n or "ensuite" in n), None)

    if master_idx is not None:
        left.append(zone_rooms[master_idx])
        assigned.add(master_idx)
    if attach_idx is not None:
        left.append(zone_rooms[attach_idx])
        assigned.add(attach_idx)

    # ── Rule 2: Kitchen → LEFT (wet wall with attached bathroom) ─────────
    kitchen_idx = next((i for i,n in names.items() if i not in assigned and "kitchen" in n), None)
    if kitchen_idx is not None:
        left.append(zone_rooms[kitchen_idx])
        assigned.add(kitchen_idx)

    # ── Rule 3: Dining Room → RIGHT (opposite to kitchen) ────────────────
    dining_idx = next((i for i,n in names.items() if i not in assigned and "dining" in n), None)
    if dining_idx is not None:
        right.append(zone_rooms[dining_idx])
        assigned.add(dining_idx)

    # ── Rule 4: Study/Store → RIGHT ───────────────────────────────────────
    for i, n in names.items():
        if i not in assigned and is_type(n, "study", "store"):
            right.append(zone_rooms[i])
            assigned.add(i)

    # ── Rule 5: Common Bathroom → RIGHT (shared between bedrooms on right) 
    common_bath_idx = next(
        (i for i,n in names.items()
         if i not in assigned and "bathroom" in n and "attach" not in n and "ensuite" not in n),
        None
    )
    if common_bath_idx is not None:
        right.append(zone_rooms[common_bath_idx])
        assigned.add(common_bath_idx)

    # ── Rule 6: Remaining bedrooms — distribute to balance wing widths ────
    remaining_beds = [(i, zone_rooms[i]) for i in range(len(zone_rooms))
                      if i not in assigned and "bedroom" in names[i]]

    # Sort largest bedroom first so it goes to the wider-needed side
    remaining_beds.sort(key=lambda x: -(x[1].get("width",3) * x[1].get("depth",3)))

    left_w  = sum(r.get("width",3.0) for r in left)
    right_w = sum(r.get("width",3.0) for r in right)

    for idx, room in remaining_beds:
        if left_w <= right_w:
            left.append(room)
            left_w += room.get("width", 3.0)
        else:
            right.append(room)
            right_w += room.get("width", 3.0)
        assigned.add(idx)

    # ── Rule 7: Any unassigned rooms — fill to balance ────────────────────
    unassigned = [(i, zone_rooms[i]) for i in range(len(zone_rooms)) if i not in assigned]
    left_w  = sum(r.get("width",3.0) for r in left)
    right_w = sum(r.get("width",3.0) for r in right)
    for idx, room in unassigned:
        if left_w <= right_w:
            left.append(room)
            left_w += room.get("width", 3.0)
        else:
            right.append(room)
            right_w += room.get("width", 3.0)

    return left, right


def layout_plan(rooms, buildable):
    """
    CENTER-CORRIDOR layout — zone-row stacking.

    ┌─────────────┬──────┬─────────────┐  ← FRONT (road)
    │ Living Room │      │ Dining Room │
    ├─────────────┤ CORR ├─────────────┤  ← MIDDLE
    │   Kitchen   │      │  Study Room │
    ├─────────────┤      ├─────────────┤  ← REAR
    │Master+Bath  │      │  Bedroom 1  │
    ├─────────────┤      ├─────────────┤  ← REAR
    │  Bedroom 2  │      │ Com.Bathroom│
    └─────────────┴──────┴─────────────┘

    Rules:
    - Rooms stacked rear-first (bottom), middle, front-last (top/road)
    - Within each zone, rooms split LEFT/RIGHT via split_left_right()
    - Each sub-row in a zone: one LEFT room + one RIGHT room sharing same y/depth
    - Corridor spans full height, every room touches it
    """
    # 1. Clamp room sizes
    rooms = clamp_room_sizes(rooms)

    # 2. Auto-add corridor if 2+ bedrooms
    bedroom_count = sum(1 for r in rooms if "bedroom" in r.get("name","").lower())
    has_corridor  = any("corridor" in r.get("name","").lower() for r in rooms)
    if bedroom_count >= 2 and not has_corridor:
        rooms.append({
            "name":"Corridor","width":1.5,"depth":1.5,"zone":"middle",
            "has_window":False,"door_width":0,"plumbing":False,
        })

    # 3. Zone validation
    rooms, zone_violations = validate_zone_compliance(rooms)
    for v in zone_violations:
        print(f"Zone fix: {v}")

    # 4. Separate corridor
    corridor = next((r for r in rooms if "corridor" in r.get("name","").lower()), None)
    corr_w   = 1.5
    if corridor:
        corridor["width"] = max(1.2, min(corridor.get("width", 1.5), 1.8))
        corr_w = round(corridor["width"], 4)

    non_corr     = [r for r in rooms if "corridor" not in r.get("name","").lower()]
    rear_rooms   = [r for r in non_corr if r.get("zone") == "rear"]
    middle_rooms = [r for r in non_corr if r.get("zone") == "middle"]
    front_rooms  = [r for r in non_corr if r.get("zone") == "front"]

    # 5. Merge Master Bedroom + Attached Bathroom into a suite
    #    [attach, master] order → when right-justified, master is closest to corridor
    def merge_suite(room_list):
        master_i = next((i for i,r in enumerate(room_list) if "master" in r.get("name","").lower()), None)
        attach_i = next((i for i,r in enumerate(room_list)
                         if "attach" in r.get("name","").lower() or "ensuite" in r.get("name","").lower()), None)
        if master_i is None or attach_i is None:
            return room_list
        master = room_list[master_i]
        attach = room_list[attach_i]
        out = [r for i,r in enumerate(room_list) if i not in (master_i, attach_i)]
        out.insert(min(master_i, attach_i), [attach, master])
        return out

    rear_rooms = merge_suite(rear_rooms)

    # 6. Calculate wing width = max needed across all zones
    def zone_wing_w(zone_rooms):
        """Widest single room OR suite total in this zone."""
        if not zone_rooms:
            return 4.0
        suite_w = 0.0
        for slot in zone_rooms:
            if isinstance(slot, list):
                total = sum(min(r.get("width",3), ROOM_SIZE_LIMITS.get(
                    next((k for k in ROOM_SIZE_LIMITS if k in r.get("name","").lower()), ""),
                    {"max_w":6})["max_w"]) for r in slot)
                suite_w = max(suite_w, total)
        single_ws = []
        for slot in zone_rooms:
            if isinstance(slot, list):
                continue
            r = slot
            w = r.get("width", 3.0)
            name = r.get("name","").lower()
            for key, lim in ROOM_SIZE_LIMITS.items():
                if key in name:
                    w = min(w, lim["max_w"])
                    break
            single_ws.append(max(w, 1.2))
        return max(max(single_ws, default=4.0), suite_w, 4.0)

    def split_zone_rows(zone_rooms):
        """Split zone's room list into (left_list, right_list) using split_left_right."""
        # Flatten suites for split_left_right, then re-merge
        flat = []
        suite_map = {}
        for slot in zone_rooms:
            if isinstance(slot, list):
                for r in slot:
                    suite_map[id(r)] = slot
                    flat.append(r)
            else:
                flat.append(slot)

        left_flat, right_flat = split_left_right(flat)

        def rebuild(flat_list):
            result = []
            seen_suite_ids = set()
            for r in flat_list:
                if id(r) in suite_map:
                    suite = suite_map[id(r)]
                    sid = id(suite)
                    if sid not in seen_suite_ids:
                        seen_suite_ids.add(sid)
                        result.append(suite)
                else:
                    result.append(r)
            return result

        return rebuild(left_flat), rebuild(right_flat)

    # Calculate wing_w from all zones
    all_zone_rooms = rear_rooms + middle_rooms + front_rooms
    wing_w_raw = max(zone_wing_w(rear_rooms), zone_wing_w(middle_rooms),
                     zone_wing_w(front_rooms), 4.0)
    wing_w = round(min(wing_w_raw, buildable["width"] * 0.38), 2)
    b_width = round(min(wing_w * 2 + corr_w, buildable["width"] * 0.85), 2)
    wing_w  = round((b_width - corr_w) / 2, 4)

    ox = buildable["origin_x"]
    oy = buildable["origin_y"]
    corr_x = ox + wing_w

    placed_rooms = []
    cursor_y     = oy

    def clamp_depth(room, raw_d):
        name = room.get("name","").lower()
        for key, lim in ROOM_SIZE_LIMITS.items():
            if key in name:
                return round(max(lim["min_d"], min(raw_d, lim["max_d"])), 2)
        return round(max(2.5, min(raw_d, 7.0)), 2)

    def place_zone(zone_rooms):
        """Place one zone's rooms as sub-rows, each row = one slot from left + one from right."""
        nonlocal cursor_y
        if not zone_rooms:
            return

        left_slots, right_slots = split_zone_rows(zone_rooms)
        n = max(len(left_slots), len(right_slots))

        for i in range(n):
            l_slot = left_slots[i]  if i < len(left_slots)  else None
            r_slot = right_slots[i] if i < len(right_slots) else None

            def slot_depth(slot):
                if slot is None: return 2.5
                rs = slot if isinstance(slot, list) else [slot]
                return max(clamp_depth(r, r.get("depth", 3.5)) for r in rs)

            row_depth = round(max(slot_depth(l_slot), slot_depth(r_slot), 2.5), 4)

            def place_slot(slot, is_left):
                if slot is None:
                    return
                rooms_in = slot if isinstance(slot, list) else [slot]

                raw_ws = []
                for r in rooms_in:
                    rw = r.get("width", 3.0)
                    name = r.get("name","").lower()
                    for key, lim in ROOM_SIZE_LIMITS.items():
                        if key in name:
                            rw = max(lim["min_w"], min(rw, lim["max_w"]))
                            break
                    raw_ws.append(max(rw, 1.2))

                if len(rooms_in) == 1:
                    r = rooms_in[0]
                    name = r.get("name","").lower()
                    max_w = wing_w
                    for key, lim in ROOM_SIZE_LIMITS.items():
                        if key in name:
                            max_w = lim["max_w"]
                            break
                    final_ws = [round(min(wing_w, max_w), 4)]
                else:
                    total_raw = sum(raw_ws)
                    scale = wing_w / total_raw if total_raw > 0 else 1.0
                    final_ws = [round(max(w * scale, 1.0), 4) for w in raw_ws]
                    diff = wing_w - sum(final_ws)
                    if abs(diff) > 0.01:
                        final_ws[-1] = round(final_ws[-1] + diff, 4)

                if is_left:
                    acc_x = corr_x
                    for r, rw in zip(reversed(rooms_in), reversed(final_ws)):
                        acc_x -= rw
                        r["x"] = round(acc_x, 4); r["y"] = round(cursor_y, 4)
                        r["width"] = rw; r["depth"] = row_depth
                        r["_corr_x"] = corr_x
                        placed_rooms.append(r)
                else:
                    acc_x = corr_x + corr_w
                    for r, rw in zip(rooms_in, final_ws):
                        r["x"] = round(acc_x, 4); r["y"] = round(cursor_y, 4)
                        r["width"] = rw; r["depth"] = row_depth
                        r["_corr_x"] = corr_x
                        placed_rooms.append(r)
                        acc_x += rw

            place_slot(l_slot, is_left=True)
            place_slot(r_slot, is_left=False)
            cursor_y = round(cursor_y + row_depth, 4)

    # Stack: rear (bottom) → middle → front (top/road)
    place_zone(rear_rooms)
    place_zone(middle_rooms)
    place_zone(front_rooms)
    total_depth = cursor_y

    # 8. Place corridor spanning full height
    if corridor:
        corridor["x"]          = round(corr_x, 4)
        corridor["y"]          = round(oy, 4)
        corridor["width"]      = corr_w
        corridor["depth"]      = round(total_depth - oy, 4)
        corridor["is_corridor"] = True
        placed_rooms.append(corridor)

    house_w = round(b_width, 4)
    house_d = round(total_depth - oy, 4)

    # 9. Center house — single shift for ALL rooms including corridor
    cx      = buildable["origin_x"] + buildable["width"]  / 2
    cy      = buildable["origin_y"] + buildable["depth"] / 2
    shift_x = round(cx - house_w / 2 - ox, 4)
    shift_y = round(cy - house_d / 2 - oy, 4)

    for room in placed_rooms:
        room["x"] = round(room["x"] + shift_x, 4)
        room["y"] = round(room["y"] + shift_y, 4)
        if "_corr_x" in room:
            room["_corr_x"] = round(room["_corr_x"] + shift_x, 4)

    return placed_rooms, {
        "x":     round(ox + shift_x, 4),
        "y":     round(oy + shift_y, 4),
        "width": house_w,
        "depth": house_d,
    }

# ── External wall detection ───────────────────────────────────────────────

def get_external_walls(room, hr):
    """Determine which walls of a room are external."""
    hx = hr["x"]
    hy = hr["y"]
    hx2 = round(hx + hr["width"], 4)
    hy2 = round(hy + hr["depth"], 4)
    rx = room["x"]
    ry = room["y"]
    rx2 = round(rx + room["width"], 4)
    ry2 = round(ry + room["depth"], 4)

    is_corridor = "corridor" in room.get("name","").lower()

    ext = {
        "top": abs(ry2 - hy2) < TOL,
        "bottom": abs(ry - hy) < TOL,
        "left": abs(rx - hx) < TOL,
        "right": abs(rx2 - hx2) < TOL,
    }

    # For corridor: top and bottom are OPEN passages, not external walls
    if is_corridor:
        ext["top"] = False
        ext["bottom"] = False

    return ext


# ── Door placement ────────────────────────────────────────────────────────

def place_door(room, ext, is_living, skill_ctx):
    """
    Place door on the correct internal wall.

    Rules:
    - Living room: main entrance on TOP (road-facing external wall)
    - All other rooms: door on the INTERNAL wall facing the corridor.
      Corridor is a vertical strip; rooms on left wing use RIGHT wall,
      rooms on right wing use LEFT wall.
    - If that wall is external (shouldn't happen), fall back to other internal walls.
    """
    x = room["x"]; y = room["y"]; w = room["width"]; d = room["depth"]
    dw = room.get("door_width", skill_ctx["door_windows"].get("room_door_min_width", 0.9))
    
    # Handle corridors (no doors)
    if dw <= 0 or "corridor" in room.get("name", "").lower():
        return None
    
    name = room.get("name", "").lower()

    # Main entrance — living room or entrance lobby
    if is_living or "entrance" in name:
        cx = round(x + (w - dw) / 2, 4)
        return {
            "wall": "top",
            "external": True,
            "is_main_entrance": True,
            "start": (cx, round(y + d, 4)),
            "end": (round(cx + dw, 4), round(y + d, 4)),
            "width": dw,
            "swing_center": (cx, round(y + d, 4)),
            "swing_radius": dw,
            "swing_start_angle": 180,
            "swing_end_angle": 270
        }

    # Determine which side of corridor this room is on
    corr_x_hint = room.get("_corr_x", None)
    
    # If no corridor hint, try to find corridor in the room list (this is a fallback)
    # But for now, assume left wing if no hint
    if corr_x_hint is None:
        # Try to determine from position - if x < building center, assume left wing
        # This is a rough fallback
        if x < 20:  # Rough center of plot
            on_left_wing = True
        else:
            on_left_wing = False
    else:
        room_center_x = x + w / 2
        on_left_wing = room_center_x < corr_x_hint

    # Debug door placement

    # Preferred door wall based on wing
    if on_left_wing:
        # Left wing: door on RIGHT wall (faces corridor)
        preferred = ["right", "top", "bottom", "left"]
    else:
        # Right wing: door on LEFT wall (faces corridor)
        preferred = ["left", "top", "bottom", "right"]

    # Find first internal wall in preferred order
    wall = None
    for wl in preferred:
        if not ext.get(wl, False):   # internal wall (not external boundary)
            wall = wl
            break

    # Fallback if all walls external (shouldn't happen in valid layout)
    if wall is None:
        wall = "right" if on_left_wing else "left"

    # Generate door geometry
    if wall == "bottom":
        cx = round(x + (w - dw) / 2, 4)
        return {
            "wall": "bottom",
            "external": ext["bottom"],
            "is_main_entrance": False,
            "start": (cx, y),
            "end": (round(cx + dw, 4), y),
            "width": dw,
            "swing_center": (cx, y),
            "swing_radius": dw,
            "swing_start_angle": 0,
            "swing_end_angle": 90
        }
    elif wall == "top":
        cx = round(x + (w - dw) / 2, 4)
        return {
            "wall": "top",
            "external": ext["top"],
            "is_main_entrance": False,
            "start": (cx, round(y + d, 4)),
            "end": (round(cx + dw, 4), round(y + d, 4)),
            "width": dw,
            "swing_center": (cx, round(y + d, 4)),
            "swing_radius": dw,
            "swing_start_angle": 180,
            "swing_end_angle": 270
        }
    elif wall == "left":
        cy = round(y + (d - dw) / 2, 4)
        return {
            "wall": "left",
            "external": ext["left"],
            "is_main_entrance": False,
            "start": (x, cy),
            "end": (x, round(cy + dw, 4)),
            "width": dw,
            "swing_center": (x, cy),
            "swing_radius": dw,
            "swing_start_angle": 270,
            "swing_end_angle": 360
        }
    else:  # right
        cy = round(y + (d - dw) / 2, 4)
        return {
            "wall": "right",
            "external": ext["right"],
            "is_main_entrance": False,
            "start": (round(x + w, 4), cy),
            "end": (round(x + w, 4), round(cy + dw, 4)),
            "width": dw,
            "swing_center": (round(x + w, 4), cy),
            "swing_radius": dw,
            "swing_start_angle": 90,
            "swing_end_angle": 180
        }


# ── Window placement ──────────────────────────────────────────────────────

def place_window(room, ext, skill_ctx):
    """Place window on external wall only."""
    if not room.get("has_window"):
        return None

    name = room.get("name", "").lower()
    x = room["x"]
    y = room["y"]
    w = room["width"]
    d = room["depth"]
    ww = skill_ctx["door_windows"].get("window_min_width", 1.0)
    ww = room.get("window_width", ww)

    # Rooms that never get windows
    if any(t in name for t in ["bathroom", "toilet", "corridor", "store", "garage"]):
        return None

    # Preferred external walls by room type
    if "living" in name or "entrance" in name or "foyer" in name:
        preferred = ["top", "left", "bottom", "right"]   # top = road-facing
    elif "dining" in name:
        preferred = ["top", "left", "bottom", "right"]
    elif "kitchen" in name:
        preferred = ["left", "bottom", "top", "right"]   # left or rear garden
    else:
        # bedrooms, study, etc — prefer rear garden (bottom) or side
        preferred = ["bottom", "left", "right", "top"]

    # Find first external wall
    wall = None
    for wl in preferred:
        if ext.get(wl, False):
            wall = wl
            break
    if wall is None:
        return None

    # Generate window geometry
    if wall == "top":
        cx = round(x + (w - ww) / 2, 4)
        return {
            "wall": "top",
            "start": (cx, round(y + d, 4)),
            "end": (round(cx + ww, 4), round(y + d, 4))
        }
    elif wall == "bottom":
        cx = round(x + (w - ww) / 2, 4)
        return {
            "wall": "bottom",
            "start": (cx, y),
            "end": (round(cx + ww, 4), y)
        }
    elif wall == "left":
        cy = round(y + (d - ww) / 2, 4)
        return {
            "wall": "left",
            "start": (x, cy),
            "end": (x, round(cy + ww, 4))
        }
    else:  # right
        cy = round(y + (d - ww) / 2, 4)
        return {
            "wall": "right",
            "start": (round(x + w, 4), cy),
            "end": (round(x + w, 4), round(cy + ww, 4))
        }


# ── Room geometry ─────────────────────────────────────────────────────────

def room_geometry(room, house_rect, skill_ctx):
    """Generate complete geometry for a room."""
    x = room["x"]
    y = room["y"]
    w = room["width"]
    d = room["depth"]

    # Debug: Show room position relative to corridor
    if "_corr_x" in room:
        corr_x = room["_corr_x"]
        room_center = x + w/2
        side = "LEFT" if room_center < corr_x else "RIGHT"

    ext = get_external_walls(room, house_rect)
    is_living = "living" in room.get("name", "").lower()
    is_corridor = "corridor" in room.get("name","").lower() or room.get("is_corridor", False)
    door = None if is_corridor else place_door(room, ext, is_living, skill_ctx)
    window = place_window(room, ext, skill_ctx) if room.get("has_window") else None

    return {
        "name": room.get("name", "Room"),
        "x": round(x, 4),
        "y": round(y, 4),
        "width": round(w, 4),
        "depth": round(d, 4),
        "area": round(w * d, 4),
        "zone": room.get("zone", "middle"),
        "inner_poly": [
            (round(x, 4), round(y, 4)),
            (round(x + w, 4), round(y, 4)),
            (round(x + w, 4), round(y + d, 4)),
            (round(x, 4), round(y + d, 4))
        ],
        "external_walls": ext,
        "door": door,
        "window": window,
        "has_window": window is not None,
        "plumbing": room.get("plumbing", False),
        "is_corridor": is_corridor,
        "adjacent_to": room.get("adjacent_to", []),
    }


# ── Entry points ──────────────────────────────────────────────────────────

def process_option(option, skill_ctx):
    """Process one layout option."""
    plot = option["plot"]
    sb = option["setbacks"]
    w_ext = skill_ctx["walls"]["external"]
    w_int = skill_ctx["walls"]["internal"]

    buildable = buildable_corners(plot["width"], plot["depth"], sb)
    raw_rooms = option.get("floors", [{}])[0].get("rooms", [])

    # Layout rooms with architectural intelligence
    placed, house_rect = layout_plan(raw_rooms, buildable)

    # Generate room geometries
    geoms = [room_geometry(r, house_rect, skill_ctx) for r in placed]

    return {
        "option_id": option.get("option_id", 1),
        "description": option.get("description", ""),
        "plot_corners": plot_corners(plot["width"], plot["depth"]),
        "buildable_corners": buildable,
        "house_rect": house_rect,
        "setback_lines": setback_lines(plot["width"], plot["depth"], sb),
        "rooms": geoms,
        "wall_thickness": {"external": w_ext, "internal": w_int},
        "meta": {
            "plot_width": plot["width"],
            "plot_depth": plot["depth"],
            "house_width": round(house_rect["width"], 2),
            "house_depth": round(house_rect["depth"], 2),
            "total_rooms": len(geoms),
            "total_area": round(sum(r["area"] for r in geoms), 2),
            "max_built_up": option.get("max_built_up", 0),
        }
    }


def process_plan(plan, skill_path=None):
    """Process all options in a plan."""
    ctx = get_full_skill_context(skill_path) if skill_path else get_full_skill_context()
    return {"geometry_options": [process_option(o, ctx) for o in plan.get("options", [])]}


# ── Test ──────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Test with a sample plan
    test_plan = {
        "options": [{
            "option_id": 1,
            "description": "2 bedroom house with proper zoning",
            "plot": {"width": 40.0, "depth": 40.0},
            "setbacks": {"front": 3.0, "rear": 2.0, "left": 1.5, "right": 1.5},
            "buildable_area": {"width": 37.0, "depth": 35.0},
            "far": 1.5,
            "max_built_up": 2400.0,
            "floors": [{
                "level": 0,
                "rooms": [
                    {
                        "name": "Living Room",
                        "width": 6.0,
                        "depth": 5.0,
                        "zone": "front",
                        "has_window": True,
                        "door_width": 0.9,
                        "door_wall": "top",
                        "window_wall": "top",
                        "plumbing": False
                    },
                    {
                        "name": "Kitchen",
                        "width": 3.5,
                        "depth": 4.0,
                        "zone": "middle",
                        "has_window": True,
                        "door_width": 0.8,
                        "door_wall": "left",
                        "window_wall": "bottom",
                        "plumbing": True,
                        "adjacent_to": ["bathroom"]
                    },
                    {
                        "name": "Corridor",
                        "width": 1.5,
                        "depth": 5.0,
                        "zone": "middle",
                        "has_window": False,
                        "door_width": 0.8,
                        "plumbing": False
                    },
                    {
                        "name": "Bedroom 1",
                        "width": 4.0,
                        "depth": 4.0,
                        "zone": "rear",
                        "has_window": True,
                        "door_width": 0.8,
                        "door_wall": "top",
                        "window_wall": "bottom",
                        "plumbing": False,
                        "adjacent_to": ["bathroom"]
                    },
                    {
                        "name": "Bedroom 2",
                        "width": 4.0,
                        "depth": 4.0,
                        "zone": "rear",
                        "has_window": True,
                        "door_width": 0.8,
                        "door_wall": "top",
                        "window_wall": "bottom",
                        "plumbing": False
                    },
                    {
                        "name": "Bathroom",
                        "width": 2.0,
                        "depth": 2.5,
                        "zone": "rear",
                        "has_window": False,
                        "door_width": 0.8,
                        "door_wall": "left",
                        "plumbing": True,
                        "adjacent_to": ["bedroom", "kitchen"]
                    }
                ]
            }]
        }]
    }

    result = process_plan(test_plan)
    geo = result["geometry_options"][0]

    print("\n" + "="*60)
    print("ARCHITECTURAL LAYOUT RESULT")
    print("="*60)
    print(f"House: {geo['house_rect']['width']:.1f}m wide x {geo['house_rect']['depth']:.1f}m deep")
    print(f"Total Area: {geo['meta']['total_area']} sqm")
    print(f"Rooms: {geo['meta']['total_rooms']}")
    print("\nROOM PLACEMENT:")
    print("-"*60)
    print(f"{'Room':<20} {'Zone':<10} {'Position':<25} {'External Walls':<20} {'Door':<12} {'Window'}")
    print("-"*90)

    for r in geo["rooms"]:
        pos = f"({r['x']:.1f},{r['y']:.1f})→({r['x']+r['width']:.1f},{r['y']+r['depth']:.1f})"
        ext = " ".join([k for k, v in r["external_walls"].items() if v]) or "none"
        door_wall = r["door"]["wall"] if r["door"] else "none"
        win_wall = r["window"]["wall"] if r["window"] else "none"
        print(f"{r['name']:<20} {r['zone']:<10} {pos:<25} {ext:<20} {door_wall:<12} {win_wall}")

    # Verify zone compliance
    front_count = sum(1 for r in geo["rooms"] if r["zone"] == "front")
    middle_count = sum(1 for r in geo["rooms"] if r["zone"] == "middle")
    rear_count = sum(1 for r in geo["rooms"] if r["zone"] == "rear")

    print("\n" + "="*60)
    print("ZONE DISTRIBUTION:")
    print(f"Front zone: {front_count} rooms")
    print(f"Middle zone: {middle_count} rooms")
    print(f"Rear zone: {rear_count} rooms")
    print("="*60)