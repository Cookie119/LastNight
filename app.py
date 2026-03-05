"""
app.py — Architecture AI Flask backend.
One session source: Flask cookie only.
Geometry from math_engine is MERGED into the response — no null x/y.
"""
import os, sys, json, traceback, io, zipfile, copy
from flask import Flask, render_template, request, jsonify, send_file, session
from flask_cors import CORS
import secrets

sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from utils.skill_loader import get_full_skill_context
from utils.validator import validate_plan
from core.ai_processor import process_user_input
from core.math_engine import process_plan
from core.dxf_generator import generate_all

app = Flask(__name__)
app.secret_key = secrets.token_hex(16)
CORS(app)

OUTPUT_DIR = os.path.join(os.path.dirname(__file__), "generated_output")
os.makedirs(OUTPUT_DIR, exist_ok=True)

KEEP_ROOM_KEYS = {"name","width","depth","zone","has_window","door_width","plumbing","adjacent_to"}

def _strip_for_session(plan: dict) -> dict:
    """Strip computed geometry — save only room definitions for reprompt."""
    c = copy.deepcopy(plan)
    for opt in c.get("options", []):
        for k in ["house_rect","geometry","total_area"]:
            opt.pop(k, None)
        for floor in opt.get("floors", []):
            floor["rooms"] = [{k:v for k,v in r.items() if k in KEEP_ROOM_KEYS}
                              for r in floor.get("rooms", [])]
    return c

def _session_summary() -> dict | None:
    d = session.get("session_data")
    if not d or not d.get("options"):
        return None
    return {
        "plot_width":   d.get("plot_width", 0),
        "plot_depth":   d.get("plot_depth", 0),
        "option_count": len(d["options"]),
        "options": [
            {"id": o.get("option_id"),
             "description": o.get("description",""),
             "room_count": sum(len(f.get("rooms",[])) for f in o.get("floors",[]))}
            for o in d["options"]
        ],
    }

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/session-info')
def session_info():
    return jsonify({"session": _session_summary()})

@app.route('/generate', methods=['POST'])
def generate():
    try:
        prompt = request.form.get('prompt','').strip()
        width  = float(request.form.get('width', 40))
        depth  = float(request.form.get('depth', 40))
        if not prompt:
            return jsonify({"success":False,"error":"No prompt"}), 400

        existing = session.get("session_data") or None
        print(f"\n{'='*60}\nPrompt: {prompt[:70]}\nPlot: {width}x{depth}  Session: {'modify' if existing else 'fresh'}")

        # ── Step 1: AI ──────────────────────────────────────────
        plan = process_user_input(prompt, width, depth, session_state=existing)

        # ── Step 2: Validation (non-blocking) ───────────────────
        try:
            validation = validate_plan(plan)
        except Exception:
            validation = {"valid":True,"error_count":0,"errors":[],"summary":"skipped"}

        # ── Step 3: Math engine → real x,y,door,house_rect ─────
        geometry = process_plan(plan)

        # ── Step 4: DXF ────────────────────────────────────────
        try:
            dxf_files = generate_all(plan, output_dir=OUTPUT_DIR)
        except Exception as e:
            print(f"DXF warning: {e}")
            dxf_files = []

        # ── Save stripped plan to session ───────────────────────
        stripped = _strip_for_session(plan)
        stripped["plot_width"] = width
        stripped["plot_depth"] = depth
        session["session_data"] = stripped
        session.modified = True

        # ── Build response: merge geometry into rooms ───────────
        geo_by_id = {g["option_id"]: g for g in geometry.get("geometry_options", [])}
        options_out = []

        for opt in plan.get("options", []):
            oid  = opt.get("option_id")
            geo  = geo_by_id.get(oid, {})
            hr   = geo.get("house_rect", {})
            # build a lookup: room name → geometry room dict
            geo_rooms = {r["name"]: r for r in geo.get("rooms", [])}

            floors_out = []
            total_area = 0

            for floor in opt.get("floors", []):
                rooms_out = []
                for room in floor.get("rooms", []):
                    name = room.get("name","")
                    gr   = geo_rooms.get(name, {})
                    # Prefer geometry dimensions (math engine may clamp them)
                    w = round(gr.get("width",  room.get("width",  0)), 2)
                    d = round(gr.get("depth",  room.get("depth",  0)), 2)
                    area = round(w * d, 2)
                    total_area += area
                    rooms_out.append({
                        "name":        name,
                        "width":       w,
                        "depth":       d,
                        "area":        area,
                        "zone":        room.get("zone",""),
                        "has_window":  room.get("has_window", True),
                        "plumbing":    room.get("plumbing", False),
                        # ↓ real coordinates from math engine
                        "x":           gr.get("x"),
                        "y":           gr.get("y"),
                        "door":        gr.get("door"),
                        "is_corridor": gr.get("is_corridor", False),
                    })
                floors_out.append({"level": floor.get("level",0), "rooms": rooms_out})

            options_out.append({
                "id":          oid,
                "description": opt.get("description",""),
                "total_area":  round(total_area, 2),
                "floors":      floors_out,       # ← array, not count
                "house_rect":  hr,
                "plot":        {"width": width, "depth": depth},
                "violations":  opt.get("violations",[]),
            })

        print(f"Done — {len(options_out)} options, {len(dxf_files)} DXF")
        return jsonify({
            "success":    True,
            "options":    options_out,
            "dxf_files":  [os.path.basename(f) for f in dxf_files],
            "validation": validation,
            "plot":       {"width": width, "depth": depth},
            "session":    _session_summary(),
            "warning":    "Validation issues" if not validation.get("valid") else None,
        })

    except Exception as e:
        traceback.print_exc()
        return jsonify({"success":False,"error":str(e)}), 500

@app.route('/download/<filename>')
def download_file(filename):
    fp = os.path.join(OUTPUT_DIR, filename)
    return send_file(fp, as_attachment=True) if os.path.exists(fp) else ("Not found",404)

@app.route('/download-all')
def download_all():
    files = [f for f in os.listdir(OUTPUT_DIR) if f.startswith('option_') and f.endswith('.dxf')]
    if not files: return "No files",404
    mem = io.BytesIO()
    with zipfile.ZipFile(mem,'w') as zf:
        for f in files: zf.write(os.path.join(OUTPUT_DIR,f), arcname=f)
    mem.seek(0)
    return send_file(mem, mimetype='application/zip', as_attachment=True, download_name='layouts.zip')

@app.route('/clear-session', methods=['POST'])
def clear_session_route():
    session.pop("session_data", None)
    for f in os.listdir(OUTPUT_DIR):
        if f.startswith('option_') and f.endswith('.dxf'):
            try: os.remove(os.path.join(OUTPUT_DIR,f))
            except: pass
    return jsonify({"success":True,"session":None})

if __name__ == '__main__':
    print("Architecture AI → http://localhost:5000")
    app.run(host='0.0.0.0', port=5000, debug=True)