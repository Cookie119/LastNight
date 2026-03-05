"""
main.py
-------
Entry point for the Architecture AI system.
"""

import os
import sys
import json
import traceback

# Auto-load .env file if present
def load_dotenv(path=".env"):
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, _, val = line.partition("=")
                    os.environ.setdefault(key.strip(), val.strip())

load_dotenv()

from utils.skill_loader import get_full_skill_context
from utils.validator    import validate_plan
from core.ai_processor  import process_user_input
from core.math_engine   import process_plan
from core.dxf_generator import generate_all


SESSION_FILE = os.path.join(os.path.dirname(__file__), "memory", "session_state.json")
OUTPUT_DIR   = os.path.join(os.path.dirname(__file__), "output")


# ──────────────────────────────────────────────
# SESSION STATE
# ──────────────────────────────────────────────

def load_session() -> dict:
    if os.path.exists(SESSION_FILE):
        try:
            with open(SESSION_FILE, "r") as f:
                content = f.read().strip()
                return json.loads(content) if content else {}
        except (json.JSONDecodeError, ValueError):
            return {}
    return {}


def save_session(plan: dict):
    os.makedirs(os.path.dirname(SESSION_FILE), exist_ok=True)
    with open(SESSION_FILE, "w") as f:
        json.dump(plan, f, indent=2)


def clear_session():
    if os.path.exists(SESSION_FILE):
        os.remove(SESSION_FILE)
    print("🗑️  Session cleared. Starting fresh.\n")


# ──────────────────────────────────────────────
# DISPLAY HELPERS
# ──────────────────────────────────────────────

def print_banner():
    print("=" * 60)
    print("   🏠  ARCHITECTURE AI — Simple House Generator")
    print("   Powered by OpenRouter + Architect Skill File")
    print("=" * 60)
    print()


def print_plan_summary(plan: dict):
    print("\n📐 LAYOUT OPTIONS GENERATED:")
    print("-" * 40)
    for option in plan.get("options", []):
        print(f"\n  Option {option['option_id']}: {option.get('description', '')}")
        ba = option.get("buildable_area", {})
        print(f"  Buildable Area : {ba.get('width')}m x {ba.get('depth')}m")
        print(f"  Max Built-Up   : {option.get('max_built_up')} sqm")
        for floor in option.get("floors", []):
            print(f"  Floor {floor['level']} Rooms:")
            for room in floor.get("rooms", []):
                w = room.get("width", 0)
                d = room.get("depth", 0)
                print(f"    • {room['name']:<20} {w}m x {d}m = {round(w*d, 2)} sqm")
        violations = option.get("violations", [])
        if violations:
            print(f"  ⚠️  Violations adjusted: {violations}")
    print()


def print_validation_result(result: dict):
    """Safely print validation result even if result is None"""
    if result is None:
        print("\n🔍 VALIDATION: ❌ Validation returned None")
        return
        
    print(f"\n🔍 VALIDATION: {result.get('summary', 'No summary available')}")
    if not result.get("valid", False):
        for err in result.get("errors", []):
            print(f"   ⚠️  {err}")
    print()


def print_dxf_result(files: list):
    print("\n📁 DXF FILES GENERATED:")
    for f in files:
        print(f"   ✅ {f}")
    print()


# ──────────────────────────────────────────────
# CORE PIPELINE
# ──────────────────────────────────────────────

def run_pipeline(user_input: str, plot_width: float, plot_depth: float, session: dict) -> dict:
    print("\n" + "="*70)
    print("🔍 DEBUG: Starting pipeline")
    print(f"🔍 DEBUG: User input: {user_input}")
    print(f"🔍 DEBUG: Plot: {plot_width}m x {plot_depth}m")
    print(f"🔍 DEBUG: Session exists: {session is not None and bool(session)}")
    if session and session.get("options"):
        print(f"🔍 DEBUG: Session has {len(session['options'])} existing options")
    print("="*70)
    
    print("\n⏳ Step 1/4 — Sending to OpenRouter...")
    
    # Force clear any cached responses by adding a timestamp to the prompt
    import time
    timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
    modified_input = f"{user_input} (generated at {timestamp})"
    
    print(f"🔍 DEBUG: Calling OpenRouter with modified input: {modified_input[:100]}...")
    
    try:
        plan = process_user_input(
            user_input    = modified_input,
            plot_width    = plot_width,
            plot_depth    = plot_depth,
            session_state = session if session else None
        )
        print(f"🔍 DEBUG: OpenRouter returned plan with {len(plan.get('options', []))} options")
        
        # Save raw response for inspection
        if os.path.exists("last_response.txt"):
            with open("last_response.txt", "r") as f:
                raw = f.read()
                print(f"🔍 DEBUG: Raw response preview (first 500 chars):")
                print("-"*40)
                print(raw[:500])
                print("-"*40)
        
    except Exception as e:
        print(f"❌ CRITICAL: OpenRouter call failed: {e}")
        import traceback
        traceback.print_exc()
        return session
    
    print_plan_summary(plan)

    print("⏳ Step 2/4 — Validating plan against skill file rules...")
    try:
        validation = validate_plan(plan)
        print_validation_result(validation)
        print(f"🔍 DEBUG: Validation found {validation.get('error_count', 0)} errors")
    except Exception as e:
        print(f"❌ Validation crashed: {e}")
        traceback.print_exc()
        validation = {"valid": False, "errors": [str(e)], "summary": "❌ Validation crashed"}

    print("⏳ Step 3/4 — Calculating coordinates (math engine)...")
    try:
        print(f"🔍 DEBUG: Calling process_plan with plan having {len(plan.get('options', []))} options")
        geometry = process_plan(plan)
        
        opt_count = len(geometry.get('geometry_options', []))
        print(f"🔍 DEBUG: Math engine returned {opt_count} geometry options")
        
        if opt_count > 0:
            # Show first room coordinates for debugging
            first_geo = geometry['geometry_options'][0]
            if first_geo.get('rooms') and len(first_geo['rooms']) > 0:
                first_room = first_geo['rooms'][0]
                print(f"🔍 DEBUG: First room '{first_room['name']}' at ({first_room['x']}, {first_room['y']})")
                
                # Check corridor if exists
                corridors = [r for r in first_geo['rooms'] if r.get('is_corridor')]
                if corridors:
                    corr = corridors[0]
                    print(f"🔍 DEBUG: Corridor: {corr['width']}m wide x {corr['depth']}m deep")
                    if corr['width'] > 1.8:
                        print(f"⚠️  WARNING: Corridor width {corr['width']}m exceeds maximum 1.8m!")
                
                # Check doors
                for room in first_geo['rooms'][:3]:  # Check first 3 rooms
                    if room.get('door'):
                        door = room['door']
                        print(f"🔍 DEBUG: {room['name']} door on {door['wall']} wall (external: {door.get('external', False)})")
        
        print(f"   ✅ Coordinates calculated for {opt_count} option(s).")
    except Exception as e:
        print(f"❌ Math engine crashed: {e}")
        traceback.print_exc()
        geometry = {"geometry_options": []}

    print("⏳ Step 4/4 — Generating DXF files...")
    try:
        files = generate_all(plan, output_dir=OUTPUT_DIR)
        print_dxf_result(files)
        print(f"🔍 DEBUG: Generated {len(files)} DXF files")
    except ImportError:
        print("   ⚠️  ezdxf not installed. Skipping DXF generation.")
        print("   👉  Run: pip install ezdxf  then re-run.\n")
    except Exception as e:
        print(f"❌ DXF generation crashed: {e}")
        traceback.print_exc()

    return plan


# ──────────────────────────────────────────────
# MAIN CONVERSATION LOOP
# ──────────────────────────────────────────────

def main():
    print_banner()
    
    # DEBUG: Check what's in session file
    if os.path.exists(SESSION_FILE):
        print(f"🔍 DEBUG: Session file exists at {SESSION_FILE}")
        try:
            with open(SESSION_FILE, 'r') as f:
                content = f.read()
                print(f"🔍 DEBUG: Session file size: {len(content)} bytes")
                if len(content) > 0:
                    preview = content[:200] + "..." if len(content) > 200 else content
                    print(f"🔍 DEBUG: Session preview: {preview}")
                else:
                    print("🔍 DEBUG: Session file is empty")
        except Exception as e:
            print(f"🔍 DEBUG: Error reading session: {e}")
    else:
        print(f"🔍 DEBUG: No session file at {SESSION_FILE}")

    # Check for OpenRouter API key
    if not os.environ.get("OPENROUTER_API_KEY"):
        print("❌ OPENROUTER_API_KEY not set.")
        print("   Get your free key at: https://openrouter.ai/keys")
        print("   Then add to .env file: OPENROUTER_API_KEY=your_key_here\n")
        print("   Recommended free model: mistralai/mistral-7b-instruct:free")
        sys.exit(1)
    
    print("✅ OpenRouter API key found.")
    print(f"   Using model: {os.environ.get('OPENROUTER_MODEL', 'mistralai/mistral-7b-instruct:free')}\n")
    
    # Load session
    session = load_session()
    if session:
        print("📂 Existing session found. Continuing previous plan.")
        print("   Type 'new' to start fresh | 'show' to see current plan.\n")
    else:
        print("🆕 No existing session. Let's start a new plan.\n")

    # Get plot size
    plot_width = None
    plot_depth = None
    
    if session and session.get("plot_width"):
        plot_width = session["plot_width"]
        plot_depth = session["plot_depth"]
        print(f"📏 Using saved plot: {plot_width}m x {plot_depth}m\n")
    else:
        try:
            plot_width = float(input("📏 Enter plot WIDTH in meters (e.g. 40): "))
            plot_depth = float(input("📏 Enter plot DEPTH in meters (e.g. 60): "))
        except ValueError:
            print("❌ Invalid input. Using default 40x60.")
            plot_width, plot_depth = 40.0, 60.0

    print()
    print("💬 What do you want to build? Examples:")
    print("   'Build me a 2 bedroom house with kitchen and living room'")
    print("   'Make the master bedroom bigger'")
    print("   'Add a study room near the bedroom'")
    print("   Commands: 'new' = fresh start | 'show' = current plan | 'quit' = exit\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\n👋 Goodbye!")
            break

        if not user_input:
            continue

        if user_input.lower() == "quit":
            print("👋 Goodbye!")
            break

        if user_input.lower() == "new":
            clear_session()
            session = {}
            try:
                plot_width = float(input("📏 Enter new plot WIDTH in meters: "))
                plot_depth = float(input("📏 Enter new plot DEPTH in meters: "))
            except ValueError:
                print("❌ Invalid. Using default 40x60.")
                plot_width, plot_depth = 40.0, 60.0
            print()
            continue

        if user_input.lower() == "show":
            if session and session.get("options"):
                print_plan_summary(session)
            else:
                print("   No plan yet. Tell me what to build!\n")
            continue

        print(f"\n{'─'*50}")

        updated_plan = run_pipeline(user_input, plot_width, plot_depth, session)

        # Save session
        updated_plan["plot_width"]  = plot_width
        updated_plan["plot_depth"]  = plot_depth
        save_session(updated_plan)
        session = updated_plan
        print("💾 Session saved.\n")

        print("─" * 50)
        print("💬 What would you like to change? ('show' / 'new' / 'quit')\n")


if __name__ == "__main__":
    main()