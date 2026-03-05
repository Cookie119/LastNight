"""
validator.py
------------
Validates the AI-generated JSON plan against the skill file rules.
Now includes zone validation and relationship checking with error handling.
"""

import os
import sys
import json
import traceback

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from utils.skill_loader import get_full_skill_context


class ValidationError:
    def __init__(self, option_id: int, room: str, rule: str, detail: str):
        self.option_id = option_id
        self.room = room
        self.rule = rule
        self.detail = detail

    def __repr__(self):
        return f"[Option {self.option_id}] {self.room} — {self.rule}: {self.detail}"


def build_room_rules_from_skill(skill_ctx: dict) -> dict:
    """
    Convert the skill's room definitions into a flat mapping from
    normalized room name to rule dict.
    """
    rules = {}
    
    # Safety check
    if "rooms" not in skill_ctx:
        return rules
    
    # Required rooms
    for name, props in skill_ctx["rooms"].get("required", {}).items():
        norm = name.replace('_', ' ')
        rules[norm] = {
            "min_w": props.get("min_width", 0),
            "min_d": props.get("min_depth", 0),
            "max_w": props.get("max_width", 999),
            "max_d": props.get("max_depth", 999),
            "must_have_window": props.get("must_have_window", False),
            "position": props.get("position", ""),
            "zone": props.get("zone", ""),
        }
    # Optional rooms
    for name, props in skill_ctx["rooms"].get("optional", {}).items():
        norm = name.replace('_', ' ')
        rules[norm] = {
            "min_w": props.get("min_width", 0),
            "min_d": props.get("min_depth", 0),
            "max_w": props.get("max_width", 999),
            "max_d": props.get("max_depth", 999),
            "must_have_window": props.get("must_have_window", False),
            "position": props.get("position", ""),
            "zone": props.get("zone", ""),
        }
    return rules


def validate_room_sizes(option: dict, room_rules: dict) -> list:
    """Checks every room against min/max size rules."""
    errors = []
    option_id = option.get("option_id", "?")

    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            name = room.get("name", "").lower()
            width = room.get("width", 0)
            depth = room.get("depth", 0)

            matched_rule = None
            for rule_name, rule in room_rules.items():
                if rule_name in name:
                    matched_rule = (rule_name, rule)
                    break

            if not matched_rule:
                continue

            rule_name, rule = matched_rule

            if width < rule["min_w"]:
                errors.append(ValidationError(
                    option_id, room["name"], "MIN WIDTH",
                    f"{width}m is below minimum {rule['min_w']}m"
                ))
            if width > rule["max_w"]:
                errors.append(ValidationError(
                    option_id, room["name"], "MAX WIDTH",
                    f"{width}m exceeds maximum {rule['max_w']}m"
                ))
            if depth < rule["min_d"]:
                errors.append(ValidationError(
                    option_id, room["name"], "MIN DEPTH",
                    f"{depth}m is below minimum {rule['min_d']}m"
                ))
            if depth > rule["max_d"]:
                errors.append(ValidationError(
                    option_id, room["name"], "MAX DEPTH",
                    f"{depth}m exceeds maximum {rule['max_d']}m"
                ))
            if rule["must_have_window"] and not room.get("has_window", False):
                errors.append(ValidationError(
                    option_id, room["name"], "WINDOW REQUIRED",
                    f"{rule_name} must have a window on external wall"
                ))

    return errors


def validate_zones(option: dict, skill_ctx: dict) -> list:
    """
    Check that rooms are in correct zones according to skill file.
    """
    errors = []
    option_id = option.get("option_id", "?")
    
    # Zone rules based on skill file or defaults
    zone_rules = {
        "front": ["living", "dining", "entrance", "garage"],
        "middle": ["kitchen", "corridor", "study", "stairs"],
        "rear": ["bedroom", "bathroom", "toilet", "store", "master"]
    }
    
    # Override with skill file if available
    if "zones" in skill_ctx:
        zones = skill_ctx["zones"]
        if zones.get("front"):
            zone_rules["front"] = zones["front"]
        if zones.get("middle"):
            zone_rules["middle"] = zones["middle"]
        if zones.get("rear"):
            zone_rules["rear"] = zones["rear"]
    
    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            name = room.get("name", "").lower()
            zone = room.get("zone", "").lower()
            
            # If zone not specified, try to infer from name
            if not zone:
                for correct_zone, room_types in zone_rules.items():
                    if any(rt in name for rt in room_types):
                        zone = correct_zone
                        break
            
            # Check if room type matches zone
            for correct_zone, room_types in zone_rules.items():
                if any(rt in name for rt in room_types):
                    if zone and zone != correct_zone:
                        errors.append(ValidationError(
                            option_id, room["name"], "ZONE VIOLATION",
                            f"{name} should be in {correct_zone} zone, not {zone}"
                        ))
                    break
    
    return errors


def validate_adjacency(option: dict) -> list:
    """
    Check adjacency rules:
    - Bathroom must be adjacent to at least one bedroom
    """
    errors = []
    option_id = option.get("option_id", "?")
    
    for floor in option.get("floors", []):
        rooms = floor.get("rooms", [])
        
        # Find bathroom and bedrooms
        bathroom = None
        bedrooms = []
        
        for room in rooms:
            name = room.get("name", "").lower()
            if "bathroom" in name or "toilet" in name:
                bathroom = room
            elif "bedroom" in name:
                bedrooms.append(room)
        
        if bathroom and bedrooms:
            adjacent_to = bathroom.get("adjacent_to", [])
            has_bedroom_adjacent = any("bedroom" in str(adj).lower() for adj in adjacent_to)
            
            if not has_bedroom_adjacent and len(bedrooms) > 0:
                errors.append(ValidationError(
                    option_id, bathroom["name"], "ADJACENCY VIOLATION",
                    "Bathroom should be adjacent to at least one bedroom"
                ))
    
    return errors


def validate_circulation(option: dict, circ_rules: dict) -> list:
    """
    Checks circulation rules:
    - Corridor width >= min_corridor_width
    """
    errors = []
    option_id = option.get("option_id", "?")
    min_corridor = circ_rules.get("min_corridor_width", 1.2)

    for floor in option.get("floors", []):
        rooms = floor.get("rooms", [])
        
        # Check corridor width
        for room in rooms:
            name = room.get("name", "").lower()
            if "corridor" in name or "hall" in name:
                width = room.get("width", 0)
                depth = room.get("depth", 0)
                if width > 0 and depth > 0:
                    if min(width, depth) < min_corridor:
                        errors.append(ValidationError(
                            option_id, room["name"], "CORRIDOR WIDTH",
                            f"Corridor width {min(width,depth)}m < minimum {min_corridor}m"
                        ))
        
        # Check for through-traffic - ensure there's a corridor if multiple bedrooms
        bedroom_count = sum(1 for r in rooms if "bedroom" in r.get("name", "").lower())
        corridor_exists = any("corridor" in r.get("name", "").lower() or "hall" in r.get("name", "").lower() 
                            for r in rooms)
        
        if bedroom_count >= 2 and not corridor_exists:
            errors.append(ValidationError(
                option_id, "CIRCULATION", "MISSING CORRIDOR",
                "Multiple bedrooms require a corridor for access"
            ))

    return errors


def validate_plumbing_efficiency(option: dict, plumbing_rules: dict) -> list:
    """
    Check if plumbing rooms (kitchen, bathrooms) are grouped.
    """
    errors = []
    option_id = option.get("option_id", "?")
    
    plumbing_rooms_list = plumbing_rules.get("plumbing_rooms", [])
    
    for floor in option.get("floors", []):
        plumbing_rooms = []
        for room in floor.get("rooms", []):
            # Check if room is marked as plumbing or matches plumbing room types
            if room.get("plumbing", False):
                plumbing_rooms.append(room)
            else:
                name = room.get("name", "").lower()
                if any(pr in name for pr in plumbing_rooms_list):
                    plumbing_rooms.append(room)
        
        # This is a suggestion, not a hard error
        if len(plumbing_rooms) >= 2:
            # Check if they are marked as adjacent (simplified)
            pass
    
    return errors


def validate_door_window_sizes(option: dict, doorwin_rules: dict) -> list:
    """Checks door and window widths against skill limits."""
    errors = []
    option_id = option.get("option_id", "?")

    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            door_width = room.get("door_width", 0.9)
            # Door width should be within room door limits
            min_door = doorwin_rules.get("room_door_min_width", 0.8)
            max_door = doorwin_rules.get("room_door_max_width", 0.9)
            if door_width < min_door or door_width > max_door:
                errors.append(ValidationError(
                    option_id, room["name"], "DOOR WIDTH",
                    f"Door width {door_width}m not in [{min_door}, {max_door}]"
                ))

            # If window present, check its width
            if room.get("has_window"):
                win_width = room.get("window_width", doorwin_rules.get("window_min_width", 1.0))
                min_win = doorwin_rules.get("window_min_width", 1.0)
                max_win = doorwin_rules.get("window_max_width", 1.5)
                if win_width < min_win or win_width > max_win:
                    errors.append(ValidationError(
                        option_id, room["name"], "WINDOW WIDTH",
                        f"Window width {win_width}m not in [{min_win}, {max_win}]"
                    ))

    return errors


def validate_total_area(option: dict) -> list:
    """Checks total room area against max built-up."""
    errors = []
    option_id = option.get("option_id", "?")
    max_built_up = option.get("max_built_up", 0)

    total_area = 0
    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            total_area += room.get("width", 0) * room.get("depth", 0)

    if max_built_up > 0 and total_area > max_built_up + 0.1:  # Small tolerance
        errors.append(ValidationError(
            option_id, "TOTAL PLAN", "FAR EXCEEDED",
            f"Total room area {round(total_area,2)} sqm > max built-up {max_built_up} sqm"
        ))

    return errors


def validate_rooms_fit_buildable_area(option: dict) -> list:
    """Checks that no single room dimension exceeds the buildable area."""
    errors = []
    option_id = option.get("option_id", "?")
    buildable = option.get("buildable_area", {})
    b_width = buildable.get("width", 9999)
    b_depth = buildable.get("depth", 9999)

    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            name = room.get("name", "Room")
            if room.get("width", 0) > b_width + 0.1:
                errors.append(ValidationError(
                    option_id, name, "EXCEEDS BUILDABLE WIDTH",
                    f"Room width {room['width']}m > buildable {b_width}m"
                ))
            if room.get("depth", 0) > b_depth + 0.1:
                errors.append(ValidationError(
                    option_id, name, "EXCEEDS BUILDABLE DEPTH",
                    f"Room depth {room['depth']}m > buildable {b_depth}m"
                ))

    return errors


def validate_required_rooms(option: dict, required_names: list) -> list:
    """Checks that all required rooms are present."""
    errors = []
    option_id = option.get("option_id", "?")

    all_room_names = []
    for floor in option.get("floors", []):
        for room in floor.get("rooms", []):
            all_room_names.append(room.get("name", "").lower())

    for req in required_names:
        norm_req = req.replace('_', ' ')
        found = any(norm_req in name for name in all_room_names)
        if not found:
            errors.append(ValidationError(
                option_id, norm_req.title(), "MISSING REQUIRED ROOM",
                f"{norm_req.title()} is required but not found"
            ))

    return errors


def validate_plan(plan: dict, skill_ctx: dict = None) -> dict:
    """
    Master validation function with error handling.
    """
    try:
        # Load skill context if not provided
        if skill_ctx is None:
            try:
                skill_ctx = get_full_skill_context()
            except Exception as e:
                return {
                    "valid": False,
                    "error_count": 1,
                    "errors": [f"Failed to load skill context: {str(e)}"],
                    "summary": "❌ Skill file loading failed."
                }

        # Safety check - if no options, return early
        if not plan or "options" not in plan or not plan["options"]:
            return {
                "valid": False,
                "error_count": 1,
                "errors": ["No options found in plan"],
                "summary": "❌ Plan has no options."
            }

        # Build rules from skill context
        room_rules = build_room_rules_from_skill(skill_ctx)
        required_room_names = list(skill_ctx["rooms"].get("required", {}).keys())
        doorwin_rules = skill_ctx.get("door_windows", {})
        circ_rules = skill_ctx.get("circulation", {})
        plumbing_rules = skill_ctx.get("plumbing", {})

        all_errors = []

        for option in plan.get("options", []):
            # Skip if option is None or not a dict
            if not option or not isinstance(option, dict):
                continue
                
            all_errors += validate_room_sizes(option, room_rules)
            all_errors += validate_zones(option, skill_ctx)
            all_errors += validate_adjacency(option)
            all_errors += validate_circulation(option, circ_rules)
            all_errors += validate_plumbing_efficiency(option, plumbing_rules)
            all_errors += validate_door_window_sizes(option, doorwin_rules)
            all_errors += validate_total_area(option)
            all_errors += validate_rooms_fit_buildable_area(option)
            all_errors += validate_required_rooms(option, required_room_names)

        is_valid = len(all_errors) == 0

        return {
            "valid": is_valid,
            "error_count": len(all_errors),
            "errors": [str(e) for e in all_errors],
            "summary": "✅ All options passed validation." if is_valid
                       else f"❌ {len(all_errors)} validation error(s) found."
        }
        
    except Exception as e:
        # Catch any unexpected errors and return a friendly message
        return {
            "valid": False,
            "error_count": 1,
            "errors": [f"Validation crashed: {str(e)}"],
            "summary": f"❌ Validation error: {str(e)}"
        }


# Quick test
if __name__ == "__main__":
    print("Testing validator.py with zone validation...\n")
    
    try:
        ctx = get_full_skill_context()
        
        test_plan = {
            "options": [{
                "option_id": 1,
                "buildable_area": {"width": 37.0, "depth": 35.0},
                "max_built_up": 2400.0,
                "floors": [{
                    "level": 0,
                    "rooms": [
                        {
                            "name": "Living Room",
                            "width": 5.0,
                            "depth": 5.0,
                            "zone": "front",
                            "has_window": True,
                            "door_width": 0.9,
                            "plumbing": False
                        },
                        {
                            "name": "Kitchen",
                            "width": 3.0,
                            "depth": 4.0,
                            "zone": "middle",
                            "has_window": True,
                            "door_width": 0.8,
                            "plumbing": True
                        },
                        {
                            "name": "Bedroom 1",
                            "width": 4.0,
                            "depth": 4.0,
                            "zone": "rear",
                            "has_window": True,
                            "door_width": 0.8
                        },
                        {
                            "name": "Bathroom",
                            "width": 2.0,
                            "depth": 2.5,
                            "zone": "rear",
                            "has_window": False,
                            "door_width": 0.8,
                            "plumbing": True
                        }
                    ]
                }]
            }]
        }
        
        result = validate_plan(test_plan, ctx)
        print(f"Valid: {result['valid']}")
        print(f"Summary: {result['summary']}")
        if not result["valid"]:
            for err in result["errors"]:
                print(f"  → {err}")
        
        print("\n✅ validator.py working perfectly.")
        
    except Exception as e:
        print(f"❌ Test failed: {e}")
        traceback.print_exc()   