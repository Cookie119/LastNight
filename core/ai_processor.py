"""
ai_processor.py
---------------
Uses Groq API to call various LLM models.
"""

import json
import os
import sys
import re

sys.path.append(os.path.join(os.path.dirname(__file__), ".."))


def load_dotenv():
    base = os.path.join(os.path.dirname(__file__), "..")
    env_path = os.path.join(base, ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    os.environ.setdefault(key.strip(), val.strip())

load_dotenv()

try:
    from groq import Groq
    GROQ_SDK_AVAILABLE = True
except ImportError:
    GROQ_SDK_AVAILABLE = False
    print("⚠️  groq SDK not installed. Run: pip install groq")

from utils.skill_loader import get_full_skill_context, calculate_buildable_area, calculate_max_built_up


# Groq configuration
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
# ✅ Fixed default model to a valid Groq model
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile")


SYSTEM_PROMPT_TEMPLATE = """
You are an expert architect AI. Convert natural language housing requests into structured JSON.

CRITICAL: Output ONLY valid JSON. No markdown, no comments, no explanation before or after.

=== ZONE RULES (ABSOLUTE — never violate) ===
FRONT zone  (faces road):   Living Room, Dining Room, Entrance
MIDDLE zone (semi-private): Kitchen, Corridor, Study Room
REAR zone   (private):      ALL Bedrooms, ALL Bathrooms, Store Room

❌ NEVER: Bedroom/Bathroom in front or middle zone
❌ NEVER: Living Room in middle or rear zone
❌ NEVER: Kitchen in rear zone
✅ ALWAYS: Bedrooms in rear, Living Room in front, Corridor in middle

=== ROOM SIZE LIMITS ===
Living Room:       width 4–6m,  depth 4–7m
Dining Room:       width 3–5m,  depth 3.5–5m
Kitchen:           width 2.5–5m, depth 3–5m
Bedroom:           width 3–5m,  depth 3.5–5.5m
Master Bedroom:    width 4–6m,  depth 4–6m
Bathroom:          width 1.5–2.5m, depth 2–3m
Attached Bathroom: width 1.5–2.5m, depth 2–3m
Corridor:          width 1.2–1.8m, depth 1.5 (math engine sets the real depth)
Study Room:        width 2.5–4m, depth 2.5–4m
Store Room:        width 1.5–3m, depth 1.5–3m

=== COMPLETE EXAMPLE — 3 bedroom house (copy this pattern) ===
{{
  "options": [
    {{
      "option_id": 1,
      "description": "Compact 3-bedroom layout",
      "floors": [{{
        "level": 0,
        "rooms": [
          {{"name":"Living Room","width":5.0,"depth":4.5,"zone":"front","has_window":true,"door_width":1.0,"plumbing":false,"adjacent_to":["Corridor","Dining Room"]}},
          {{"name":"Dining Room","width":3.5,"depth":4.0,"zone":"front","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Kitchen","Living Room"]}},
          {{"name":"Corridor","width":1.5,"depth":1.5,"zone":"middle","has_window":false,"door_width":0,"plumbing":false,"adjacent_to":["Living Room","Dining Room","Kitchen","Master Bedroom","Bedroom 1","Bedroom 2","Common Bathroom"]}},
          {{"name":"Kitchen","width":3.5,"depth":4.0,"zone":"middle","has_window":true,"door_width":0.9,"plumbing":true,"adjacent_to":["Corridor","Dining Room"]}},
          {{"name":"Master Bedroom","width":4.5,"depth":4.5,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Attached Bathroom"]}},
          {{"name":"Attached Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Master Bedroom"]}},
          {{"name":"Bedroom 1","width":3.5,"depth":4.0,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Bedroom 2","width":3.5,"depth":4.0,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Common Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Corridor"]}}
        ]
      }}],
      "violations": []
    }},
    {{
      "option_id": 2,
      "description": "Standard 3-bedroom layout",
      "floors": [{{
        "level": 0,
        "rooms": [
          {{"name":"Living Room","width":5.5,"depth":5.0,"zone":"front","has_window":true,"door_width":1.0,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Dining Room","width":4.0,"depth":4.0,"zone":"front","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Kitchen"]}},
          {{"name":"Corridor","width":1.5,"depth":1.5,"zone":"middle","has_window":false,"door_width":0,"plumbing":false,"adjacent_to":["Living Room","Dining Room","Kitchen","Master Bedroom","Bedroom 1","Bedroom 2","Common Bathroom"]}},
          {{"name":"Kitchen","width":4.0,"depth":4.0,"zone":"middle","has_window":true,"door_width":0.9,"plumbing":true,"adjacent_to":["Corridor","Dining Room"]}},
          {{"name":"Master Bedroom","width":5.0,"depth":5.0,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Attached Bathroom"]}},
          {{"name":"Attached Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Master Bedroom"]}},
          {{"name":"Bedroom 1","width":4.0,"depth":4.5,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Bedroom 2","width":4.0,"depth":4.5,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Common Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Corridor"]}}
        ]
      }}],
      "violations": []
    }},
    {{
      "option_id": 3,
      "description": "Spacious 3-bedroom layout",
      "floors": [{{
        "level": 0,
        "rooms": [
          {{"name":"Living Room","width":6.0,"depth":5.5,"zone":"front","has_window":true,"door_width":1.0,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Dining Room","width":4.5,"depth":4.5,"zone":"front","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Kitchen"]}},
          {{"name":"Corridor","width":1.5,"depth":1.5,"zone":"middle","has_window":false,"door_width":0,"plumbing":false,"adjacent_to":["Living Room","Dining Room","Kitchen","Study Room","Master Bedroom","Bedroom 1","Bedroom 2","Common Bathroom"]}},
          {{"name":"Kitchen","width":4.0,"depth":4.5,"zone":"middle","has_window":true,"door_width":0.9,"plumbing":true,"adjacent_to":["Corridor","Dining Room"]}},
          {{"name":"Study Room","width":3.0,"depth":3.5,"zone":"middle","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Master Bedroom","width":5.0,"depth":5.0,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor","Attached Bathroom"]}},
          {{"name":"Attached Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Master Bedroom"]}},
          {{"name":"Bedroom 1","width":4.0,"depth":4.5,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Bedroom 2","width":4.0,"depth":4.5,"zone":"rear","has_window":true,"door_width":0.9,"plumbing":false,"adjacent_to":["Corridor"]}},
          {{"name":"Common Bathroom","width":2.0,"depth":2.5,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":true,"adjacent_to":["Corridor"]}},
          {{"name":"Store Room","width":2.0,"depth":2.0,"zone":"rear","has_window":false,"door_width":0.8,"plumbing":false,"adjacent_to":["Corridor"]}}
        ]
      }}],
      "violations": []
    }}
  ]
}}

MANDATORY RULES:
- Output ONLY the JSON. Nothing before or after it.
- NO x, y coordinates. Math engine calculates all positions.
- NO comments inside JSON.
- Include EVERY room the user requested — never skip rooms.
- Adjust room counts and sizes to match the actual request.
- 3 options MUST differ: compact vs standard vs spacious.
- Corridor depth must always be 1.5.
- NEVER put Kitchen, Bedroom, or Bathroom in front zone.
- NEVER put Living Room or Dining Room in rear zone.
"""


def _strip_geometry(session_state: dict) -> dict:
    """
    Strip all computed geometry (x, y, area, door, window, _corr_x, is_corridor)
    from session_state before sending back to the AI.
    The AI only needs room definitions — name, zone, sizes, plumbing, has_window, door_width.
    """
    import copy
    clean = copy.deepcopy(session_state)
    KEEP = {"name", "width", "depth", "zone", "has_window", "door_width", "plumbing", "adjacent_to"}
    STRIP_OPTION = {"house_rect", "geometry", "buildable_area", "plot", "setbacks", "far",
                    "max_built_up", "total_area", "violations"}

    for option in clean.get("options", []):
        # Remove computed option-level fields
        for k in list(option.keys()):
            if k in STRIP_OPTION and k not in ("violations",):
                del option[k]
        for floor in option.get("floors", []):
            for room in floor.get("rooms", []):
                for k in list(room.keys()):
                    if k not in KEEP:
                        del room[k]
    return clean


def build_user_message(user_input: str, session_state, buildable: dict, max_built_up: float) -> str:
    """Build the user message with plot constraints and any existing plan state."""
    msg  = f"Request: {user_input}\n\n"
    msg += f"Plot constraints:\n"
    msg += f"  Buildable area: {buildable['width']}m wide x {buildable['depth']}m deep = {buildable['area']} sqm\n"
    msg += f"  Max built-up area: {max_built_up} sqm\n"
    msg += f"  (Total room areas across all floors must not exceed {max_built_up} sqm)\n\n"

    if session_state and session_state.get("options"):
        clean_state = _strip_geometry(session_state)
        msg += "EXISTING PLAN (modify only what the user asked, keep everything else identical):\n"
        msg += json.dumps(clean_state, indent=2)
        msg += "\n\nReturn the full updated plan with all 3 options. Output ONLY JSON."
    else:
        msg += "Generate 3 fresh layout options. Each option must be meaningfully different:\n"
        msg += "  Option 1: Compact/efficient — smaller rooms, minimal footprint\n"
        msg += "  Option 2: Standard — balanced room sizes\n"
        msg += "  Option 3: Spacious — larger key rooms (living, master bedroom)\n\n"
        msg += "Return ONLY the JSON object. No markdown, no comments, no explanations."

    return msg


def call_groq_api(system_prompt: str, user_message: str) -> str:
    """Call Groq API."""
    
    if not GROQ_SDK_AVAILABLE:
        raise ImportError("groq SDK not installed. Run: pip install groq")
    
    if not GROQ_API_KEY:
        raise EnvironmentError("GROQ_API_KEY not set in environment variables.")
    
    client = Groq(api_key=GROQ_API_KEY)
    
    print(f"Calling Groq with model: {GROQ_MODEL}")
    
    try:
        response = client.chat.completions.create(
            model=GROQ_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message}
            ],
            max_tokens=4096,
            temperature=0.7,
        )
        
        return response.choices[0].message.content
        
    except Exception as e:
        raise Exception(f"Groq API request failed: {e}")


def clean_json_response(raw_text: str) -> str:
    """
    Clean the AI response to make it valid JSON.
    """
    # Remove markdown code blocks
    text = re.sub(r'```json\s*|\s*```', '', raw_text)
    
    # Remove any explanatory text before the first {
    first_brace = text.find('{')
    if first_brace > 0:
        text = text[first_brace:]
    
    # Remove any text after the last }
    last_brace = text.rfind('}')
    if last_brace > 0 and last_brace < len(text) - 1:
        text = text[:last_brace + 1]
    
    # Remove JavaScript-style comments (// ...)
    lines = text.split('\n')
    cleaned_lines = []
    for line in lines:
        # Remove // comments, but be careful with URLs
        if '//' in line:
            # Check if it's likely a comment (not a URL)
            parts = line.split('//')
            if len(parts) > 1 and not ('http' in parts[1] or 'https' in parts[1]):
                line = parts[0].rstrip()
        cleaned_lines.append(line)
    text = '\n'.join(cleaned_lines)
    
    # Remove trailing commas before closing braces (common JSON error)
    text = re.sub(r',\s*}', '}', text)
    text = re.sub(r',\s*]', ']', text)
    
    return text


def extract_json(raw_text: str) -> dict:
    """
    Extract JSON from AI response, handling various formats.
    """
    # First, try to clean the response
    cleaned = clean_json_response(raw_text)
    
    # Try to parse the cleaned JSON
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as e:
        print(f"⚠️  Initial JSON parse failed: {e}")
        print("   Attempting alternative extraction methods...")
    
    # If that fails, try to find all JSON-like structures
    json_objects = []
    pos = 0
    while True:
        start = cleaned.find('{', pos)
        if start == -1:
            break
        # Count braces to find matching closing brace
        brace_count = 1
        i = start + 1
        while i < len(cleaned) and brace_count > 0:
            if cleaned[i] == '{':
                brace_count += 1
            elif cleaned[i] == '}':
                brace_count -= 1
            i += 1
        if brace_count == 0:
            json_str = cleaned[start:i]
            try:
                obj = json.loads(json_str)
                json_objects.append(obj)
            except:
                pass
            pos = i
        else:
            pos = start + 1
    
    if not json_objects:
        raise ValueError(f"No valid JSON objects found in response:\n{raw_text}")
    
    # If we found multiple objects, try to combine them intelligently
    if len(json_objects) == 1:
        return json_objects[0]
    
    # Multiple objects found - try to combine
    if all('options' in obj for obj in json_objects):
        # Each object has an 'options' array
        combined = {"options": []}
        for obj in json_objects:
            combined["options"].extend(obj.get("options", []))
        return combined
    elif all('option_id' in obj for obj in json_objects):
        # Each object is a single option
        return {"options": json_objects}
    else:
        # Return the first valid object
        print(f"⚠️  Found {len(json_objects)} JSON objects, using first one")
        return json_objects[0]


def remove_coordinates(plan: dict) -> dict:
    """
    Remove any x, y coordinates that the AI might have added.
    """
    if "options" in plan:
        for option in plan["options"]:
            if "floors" in option:
                for floor in option["floors"]:
                    if "rooms" in floor:
                        for room in floor["rooms"]:
                            # Remove any coordinate fields
                            room.pop("x", None)
                            room.pop("y", None)
                            room.pop("X", None)
                            room.pop("Y", None)
    return plan


def process_user_input(user_input, plot_width, plot_depth, session_state=None, skill_path=None):
    skill_ctx    = get_full_skill_context(skill_path) if skill_path else get_full_skill_context()
    buildable    = calculate_buildable_area(plot_width, plot_depth, skill_ctx["setbacks"])
    max_built_up = calculate_max_built_up(plot_width, plot_depth, skill_ctx["far"])

    # System prompt is self-contained — no skill file injection needed
    system_prompt = SYSTEM_PROMPT_TEMPLATE
    user_message  = build_user_message(user_input, session_state, buildable, max_built_up)
    raw_response  = call_groq_api(system_prompt, user_message)
    
    # Save raw response for debugging
    with open("last_response.txt", "w") as f:
        f.write(raw_response)
    
    plan = extract_json(raw_response)
    
    # Remove any coordinates the AI might have added
    plan = remove_coordinates(plan)

    # Ensure the plan has the expected structure
    if "options" not in plan:
        if isinstance(plan, list):
            plan = {"options": plan}
        elif isinstance(plan, dict) and "option_id" in plan:
            plan = {"options": [plan]}
        else:
            plan = {"options": []}
    
    # Ensure we have 3 options for new plans, or keep existing count for modifications
    if not session_state and len(plan["options"]) < 3:
        print(f"⚠️  AI only generated {len(plan['options'])} options. Padding with copies...")
        while len(plan["options"]) < 3:
            if plan["options"]:
                # Copy the last option
                import copy
                new_option = copy.deepcopy(plan["options"][-1])
                new_option["option_id"] = len(plan["options"]) + 1
                new_option["description"] = f"Variant {len(plan['options']) + 1} of main layout"
                plan["options"].append(new_option)
            else:
                # No options at all - create a minimal one
                plan["options"].append({
                    "option_id": len(plan["options"]) + 1,
                    "description": f"Auto-generated layout",
                    "floors": [{"level": 0, "rooms": []}],
                    "violations": []
                })
    
    # Add calculated values to each option
    for option in plan.get("options", []):
        option["plot"]           = {"width": plot_width, "depth": plot_depth}
        option["setbacks"]       = skill_ctx["setbacks"]
        option["buildable_area"] = buildable
        option["far"]            = skill_ctx["far"]
        option["max_built_up"]   = max_built_up

    return plan


if __name__ == "__main__":
    print("Testing ai_processor.py with Groq...\n")
    api_key = os.environ.get("GROQ_API_KEY", "")
    if api_key:
        print(f"🔄 Calling Groq API with model: {GROQ_MODEL}...")
        try:
            result = process_user_input(
                "Build me a 2 bedroom house with kitchen, living room and bathroom.",
                40.0, 60.0
            )
            print(json.dumps(result, indent=2))
        except Exception as e:
            print(f"❌ Error: {e}")
    else:
        print("⚠️  Set GROQ_API_KEY in .env file to test.") 