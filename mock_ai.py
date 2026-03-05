#!/usr/bin/env python3
"""
mock_ai.py
Generates mock house layout JSON as if from Groq AI, for testing when API tokens are exhausted.
Usage: python mock_ai.py [--output mock_plan.json] [--plot_width 40] [--plot_depth 40]
"""

import json
import random
import argparse
import sys
import os

# Add parent directory to path to import skill_loader
sys.path.append(os.path.join(os.path.dirname(__file__), ".."))
from utils.skill_loader import get_full_skill_context, calculate_buildable_area, calculate_max_built_up

def generate_option(option_id, plot_width, plot_depth, skill_ctx, variation=0):
    """Generate one layout option with slight variations."""
    setbacks = skill_ctx["setbacks"]
    buildable = calculate_buildable_area(plot_width, plot_depth, setbacks)
    max_built_up = calculate_max_built_up(plot_width, plot_depth, skill_ctx["far"])

    # Base room sizes from skill file (required rooms)
    required = skill_ctx["rooms"]["required"]
    # We'll always include living, kitchen, bedroom(s), bathroom
    # For 2 bedrooms, we need two bedroom instances
    rooms = []

    # Living room
    living = required["living_room"]
    lw = round(random.uniform(living["min_width"], living["max_width"]), 1)
    ld = round(random.uniform(living["min_depth"], living["max_depth"]), 1)
    rooms.append({
        "name": "Living Room",
        "width": lw,
        "depth": ld,
        "position": living["position"],
        "has_window": living["must_have_window"],
        "door_width": round(random.uniform(0.9, 1.1), 1),
        "door_wall": "top",  # main entrance on top
        "window_wall": "top" if living.get("window_wall") == "top" else random.choice(["top","left","right"])
    })

    # Kitchen
    kitchen = required["kitchen"]
    kw = round(random.uniform(kitchen["min_width"], kitchen["max_width"]), 1)
    kd = round(random.uniform(kitchen["min_depth"], kitchen["max_depth"]), 1)
    rooms.append({
        "name": "Kitchen",
        "width": kw,
        "depth": kd,
        "position": kitchen["position"],
        "has_window": kitchen["must_have_window"],
        "door_width": round(random.uniform(0.8, 0.9), 1),
        "door_wall": random.choice(["left","right","bottom"]),
        "window_wall": random.choice(["bottom","left","right"]) if kitchen["must_have_window"] else None
    })

    # Bedrooms – create 2
    bedroom = required["bedroom"]
    for i in range(1, 3):
        bw = round(random.uniform(bedroom["min_width"], bedroom["max_width"]), 1)
        bd = round(random.uniform(bedroom["min_depth"], bedroom["max_depth"]), 1)
        rooms.append({
            "name": f"Bedroom {i}",
            "width": bw,
            "depth": bd,
            "position": bedroom["position"],
            "has_window": bedroom["must_have_window"],
            "door_width": round(random.uniform(0.8, 0.9), 1),
            "door_wall": random.choice(["left","right","bottom","top"]),
            "window_wall": random.choice(["bottom","left","right","top"])
        })

    # Bathroom
    bath = required["bathroom"]
    baw = round(random.uniform(bath["min_width"], bath["max_width"]), 1)
    bad = round(random.uniform(bath["min_depth"], bath["max_depth"]), 1)
    rooms.append({
        "name": "Bathroom",
        "width": baw,
        "depth": bad,
        "position": bath["position"],
        "has_window": bath["must_have_window"],
        "door_width": round(random.uniform(0.8, 0.9), 1),
        "door_wall": random.choice(["left","right","bottom","top"])
    })

    # Optionally add a corridor for variation 2
    if variation == 1:
        corridor = skill_ctx["rooms"]["optional"].get("corridor", {})
        if corridor:
            cw = round(random.uniform(corridor.get("min_width", 1.2), corridor.get("max_width", 1.8)), 1)
            cd = round(random.uniform(2.0, 4.0), 1)  # depth varied
            rooms.append({
                "name": "Corridor",
                "width": cw,
                "depth": cd,
                "position": "middle",
                "has_window": False,
                "door_width": 0.9,
                "door_wall": "left"
            })

    # Optionally make living larger for variation 3
    if variation == 2:
        # increase living room size
        rooms[0]["width"] = min(rooms[0]["width"] * 1.2, living["max_width"])
        rooms[0]["depth"] = min(rooms[0]["depth"] * 1.2, living["max_depth"])

    # Shuffle rooms to avoid order bias (optional)
    random.shuffle(rooms)

    # Compute total area to ensure <= max_built_up (AI should respect this, but we'll check)
    total = sum(r["width"] * r["depth"] for r in rooms)
    if total > max_built_up * 0.95:  # leave some margin
        # scale down rooms proportionally (simplistic)
        scale = (max_built_up * 0.9 / total) ** 0.5
        for r in rooms:
            r["width"] = round(r["width"] * scale, 1)
            r["depth"] = round(r["depth"] * scale, 1)

    option = {
        "option_id": option_id,
        "description": f"Mock layout option {option_id}",
        "plot": {"width": plot_width, "depth": plot_depth},
        "setbacks": setbacks,
        "buildable_area": buildable,
        "far": skill_ctx["far"],
        "max_built_up": max_built_up,
        "floors": [
            {
                "level": 0,
                "rooms": rooms
            }
        ],
        "violations": []
    }
    return option

def main():
    parser = argparse.ArgumentParser(description="Generate mock house plan JSON")
    parser.add_argument("--output", default="mock_plan.json", help="Output JSON file")
    parser.add_argument("--plot_width", type=float, default=40.0, help="Plot width")
    parser.add_argument("--plot_depth", type=float, default=40.0, help="Plot depth")
    parser.add_argument("--num_options", type=int, default=3, help="Number of layout options")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for reproducibility")
    args = parser.parse_args()

    if args.seed is not None:
        random.seed(args.seed)

    # Load skill context to get room rules
    skill_ctx = get_full_skill_context()

    options = []
    for i in range(1, args.num_options + 1):
        # Vary each option slightly by using variation index
        opt = generate_option(i, args.plot_width, args.plot_depth, skill_ctx, variation=(i % 3))
        options.append(opt)

    plan = {
        "options": options,
        "plot_width": args.plot_width,
        "plot_depth": args.plot_depth
    }

    with open(args.output, "w") as f:
        json.dump(plan, f, indent=2)

    print(f"Mock plan generated with {len(options)} options, saved to {args.output}")

if __name__ == "__main__":
    main()