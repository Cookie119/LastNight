"""
skill_loader.py
---------------
Loads and parses the architect_skill.md file.
Now includes full room definitions (required/optional) with all attributes.
Fixed regex patterns to handle any section numbering.
"""

import os
import re


SKILL_FILE_PATH = os.path.join(os.path.dirname(__file__), "../skill/architect_skill.md")


def load_skill_file(path: str = SKILL_FILE_PATH) -> str:
    """Reads the raw skill file and returns it as a string."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Skill file not found at: {path}")

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    return content


def parse_setbacks(skill_text: str) -> dict:
    """Parses setback values from the skill file."""
    setbacks = {}
    patterns = {
        "front":  r"front_setback:\s*([\d.]+)",
        "rear":   r"rear_setback:\s*([\d.]+)",
        "left":   r"left_setback:\s*([\d.]+)",
        "right":  r"right_setback:\s*([\d.]+)",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, skill_text)
        if match:
            setbacks[key] = float(match.group(1))
        else:
            raise ValueError(f"Missing setback value: {key}")
    return setbacks


def parse_far(skill_text: str) -> float:
    """Parses the FAR (Floor Area Ratio) value."""
    match = re.search(r"default_far:\s*([\d.]+)", skill_text)
    if not match:
        raise ValueError("Missing FAR value in skill file")
    return float(match.group(1))


def parse_wall_thickness(skill_text: str) -> dict:
    """Parses wall thickness values."""
    walls = {}
    patterns = {
        "external": r"external_wall_thickness:\s*([\d.]+)",
        "internal": r"internal_wall_thickness:\s*([\d.]+)",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, skill_text)
        if match:
            walls[key] = float(match.group(1))
        else:
            raise ValueError(f"Missing wall thickness: {key}")
    return walls


def parse_door_window_rules(skill_text: str) -> dict:
    """Parses door and window dimension rules."""
    rules = {}
    patterns = {
        "main_door_min_width":  r"main_door_min_width:\s*([\d.]+)",
        "main_door_max_width":  r"main_door_max_width:\s*([\d.]+)",
        "room_door_min_width":  r"room_door_min_width:\s*([\d.]+)",
        "room_door_max_width":  r"room_door_max_width:\s*([\d.]+)",
        "window_min_width":     r"window_min_width:\s*([\d.]+)",
        "window_max_width":     r"window_max_width:\s*([\d.]+)",
        "window_height":        r"window_height:\s*([\d.]+)",
        "window_sill_height":   r"window_sill_height:\s*([\d.]+)",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, skill_text)
        if match:
            rules[key] = float(match.group(1))
    return rules


def parse_rooms(skill_text: str) -> dict:
    """
    Parses the ROOMS section from the skill file.
    Returns a dict: {"required": {...}, "optional": {...}}
    where each value is a dict mapping room name (lowercase, underscore) to its properties.
    """
    rooms = {"required": {}, "optional": {}}

    # More flexible pattern to find the ROOMS section - any number before ROOMS
    rooms_section_match = re.search(r"##\s*\d+\.\s*ROOMS\n(.*?)(?=\n##\s*\d+\.|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    if not rooms_section_match:
        # Try alternative pattern without number
        rooms_section_match = re.search(r"##\s*ROOMS\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
        if not rooms_section_match:
            # Try one more pattern with just the word ROOMS
            rooms_section_match = re.search(r"ROOMS\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
            if not rooms_section_match:
                raise ValueError("ROOMS section not found in skill file")

    rooms_section = rooms_section_match.group(1)

    # Split into required and optional subsections
    required_match = re.search(r"required:\n(.*?)(?=\n\S|\Z)", rooms_section, re.DOTALL | re.IGNORECASE)
    optional_match = re.search(r"optional:\n(.*?)(?=\n\S|\Z)", rooms_section, re.DOTALL | re.IGNORECASE)

    def parse_room_block(block_text: str) -> dict:
        """Parses a block of room definitions like 'living_room:\n    min_width: 4.0'."""
        room_dict = {}
        lines = block_text.split('\n')
        i = 0
        while i < len(lines):
            line = lines[i]
            if not line.strip() or line.strip().startswith('#'):
                i += 1
                continue
            # Check if line ends with colon (room name)
            if line.strip().endswith(':'):
                room_name = line.strip()[:-1].strip()
                room_props = {}
                i += 1
                # Read indented properties
                while i < len(lines) and (lines[i].startswith('    ') or lines[i].startswith('\t')):
                    prop_line = lines[i].strip()
                    if prop_line and ':' in prop_line and not prop_line.startswith('#'):
                        key, val = prop_line.split(':', 1)
                        key = key.strip()
                        val = val.strip()
                        # Convert types: numeric, bool, string
                        if re.match(r'^[\d.]+$', val):
                            if '.' in val:
                                val = float(val)
                            else:
                                val = int(val)
                        elif val.lower() == 'true':
                            val = True
                        elif val.lower() == 'false':
                            val = False
                        room_props[key] = val
                    i += 1
                room_dict[room_name] = room_props
            else:
                i += 1
        return room_dict

    if required_match:
        rooms["required"] = parse_room_block(required_match.group(1))
    if optional_match:
        rooms["optional"] = parse_room_block(optional_match.group(1))

    return rooms


def parse_room_relationships(skill_text: str) -> dict:
    """Parses the ROOM_RELATIONSHIPS section into a dict."""
    # Try different patterns
    rel_section = re.search(r"##\s*\d+\.\s*ROOM_RELATIONSHIPS\n(.*?)(?=\n##\s*\d+\.|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    if not rel_section:
        rel_section = re.search(r"##\s*ROOM_RELATIONSHIPS\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    
    relationships = {}
    if rel_section:
        lines = rel_section.group(1).strip().split('\n')
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if ':' in line:
                room, rel = line.split(':', 1)
                relationships[room.strip()] = rel.strip()
    return relationships


def parse_plumbing_rules(skill_text: str) -> dict:
    """Parses the PLUMBING_CORE section for plumbing room definitions."""
    plumbing = {"plumbing_rooms": [], "rules": {}}
    
    plumbing_section = re.search(r"##\s*\d+\.\s*PLUMBING_CORE\n(.*?)(?=\n##\s*\d+\.|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    if not plumbing_section:
        plumbing_section = re.search(r"##\s*PLUMBING_CORE\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    
    if plumbing_section:
        lines = plumbing_section.group(1).strip().split('\n')
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip()
                val = val.strip()
                plumbing["rules"][key] = val
            elif "plumbing_required: true" in line:
                # Extract room name from lines like "- bathroom: plumbing_required: true"
                room_match = re.search(r'-\s*(\w+):', line)
                if room_match:
                    plumbing["plumbing_rooms"].append(room_match.group(1))
    
    return plumbing


def parse_circulation_rules(skill_text: str) -> dict:
    """Parses the CIRCULATION section for rules like min_corridor_width."""
    circ_section = re.search(r"##\s*\d+\.\s*CIRCULATION\n(.*?)(?=\n##\s*\d+\.|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    if not circ_section:
        circ_section = re.search(r"##\s*CIRCULATION\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    
    rules = {}
    if circ_section:
        lines = circ_section.group(1).strip().split('\n')
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if ':' in line:
                key, val = line.split(':', 1)
                key = key.strip()
                val = val.strip()
                if re.match(r'^[\d.]+$', val):
                    if '.' in val:
                        val = float(val)
                    else:
                        val = int(val)
                rules[key] = val
    return rules


def parse_zones(skill_text: str) -> dict:
    """Parses the ZONES section for zone definitions."""
    zones = {"front": [], "middle": [], "rear": []}
    
    zones_section = re.search(r"##\s*\d+\.\s*ZONES\n(.*?)(?=\n##\s*\d+\.|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    if not zones_section:
        zones_section = re.search(r"##\s*ZONES\n(.*?)(?=\n##|\Z)", skill_text, re.DOTALL | re.IGNORECASE)
    
    if zones_section:
        content = zones_section.group(1)
        # Look for FRONT_ZONE, MIDDLE_ZONE, REAR_ZONE lists
        front_match = re.search(r"FRONT_ZONE:\s*(.*?)(?=\n\S|\Z)", content, re.DOTALL | re.IGNORECASE)
        middle_match = re.search(r"MIDDLE_ZONE:\s*(.*?)(?=\n\S|\Z)", content, re.DOTALL | re.IGNORECASE)
        rear_match = re.search(r"REAR_ZONE:\s*(.*?)(?=\n\S|\Z)", content, re.DOTALL | re.IGNORECASE)
        
        if front_match:
            zones["front"] = [r.strip() for r in front_match.group(1).split(',')]
        if middle_match:
            zones["middle"] = [r.strip() for r in middle_match.group(1).split(',')]
        if rear_match:
            zones["rear"] = [r.strip() for r in rear_match.group(1).split(',')]
    
    return zones


def get_full_skill_context(path: str = SKILL_FILE_PATH) -> dict:
    """
    Master function — loads and parses everything from the skill file.
    Returns a structured dict for the entire system.
    """
    raw = load_skill_file(path)

    context = {
        "raw_skill_text": raw,
        "setbacks":       parse_setbacks(raw),
        "far":            parse_far(raw),
        "walls":          parse_wall_thickness(raw),
        "door_windows":   parse_door_window_rules(raw),
        "rooms":          parse_rooms(raw),
        "relationships":  parse_room_relationships(raw),
        "plumbing":       parse_plumbing_rules(raw),
        "circulation":    parse_circulation_rules(raw),
        "zones":          parse_zones(raw),
    }

    return context


def calculate_buildable_area(plot_width: float, plot_depth: float, setbacks: dict) -> dict:
    buildable_width = plot_width - (setbacks["left"] + setbacks["right"])
    buildable_depth = plot_depth - (setbacks["front"] + setbacks["rear"])
    if buildable_width <= 0 or buildable_depth <= 0:
        raise ValueError(
            f"Plot too small for setbacks. "
            f"Buildable area would be {buildable_width}m x {buildable_depth}m"
        )
    return {
        "width": round(buildable_width, 3),
        "depth": round(buildable_depth, 3),
        "area":  round(buildable_width * buildable_depth, 3),
    }


def calculate_max_built_up(plot_width: float, plot_depth: float, far: float) -> float:
    plot_area = plot_width * plot_depth
    return round(plot_area * far, 3)


# Quick test
if __name__ == "__main__":
    print("Loading skill file...\n")
    ctx = get_full_skill_context()
    print("✅ Setbacks:", ctx["setbacks"])
    print("✅ FAR:", ctx["far"])
    print("✅ Walls:", ctx["walls"])
    print("✅ Door/Window Rules:", ctx["door_windows"])
    print("✅ Rooms (required):", list(ctx["rooms"]["required"].keys()))
    print("✅ Rooms (optional):", list(ctx["rooms"]["optional"].keys()))
    print("✅ Relationships:", ctx["relationships"])
    print("✅ Plumbing:", ctx["plumbing"])
    print("✅ Circulation:", ctx["circulation"])
    print("✅ Zones:", ctx["zones"])
    print("\n✅ skill_loader.py working perfectly.")