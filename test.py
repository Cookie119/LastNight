import ezdxf
from ezdxf.enums import TextEntityAlignment

# 1. THE INPUT: This is what the AI (Claude/GPT) gives you
# Note: In a real app, you'd calculate these X/Y coordinates using a packing algorithm
house_data = {
    "rooms": [
        {"id": "master_bed", "label": "Master Bedroom", "x": 0, "y": 0, "w": 6000, "h": 5000},
        {"id": "attached_bath", "label": "Bath", "x": 6000, "y": 0, "w": 2000, "h": 3000},
        {"id": "corridor", "label": "Corridor", "x": 0, "y": 5000, "w": 8000, "h": 1200},
        {"id": "living", "label": "Living Room", "x": 0, "y": 6200, "w": 5000, "h": 5000},
        {"id": "kitchen", "label": "Kitchen", "x": 5000, "y": 6200, "w": 3000, "h": 5000}
    ]
}

def create_floorplan_dxf(json_data, filename="my_house.dxf"):
    # 2. SETUP: Create the CAD document
    # DXF R2010 is a safe, compatible version for almost all CAD software
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()

    # 3. LAYERS: Good CAD practice requires layers
    # We create a BLUE layer for Walls and a RED layer for Text
    doc.layers.new(name="WALLS", dxfattribs={"color": 5}) # 5 = Blue
    doc.layers.new(name="TEXT", dxfattribs={"color": 1})  # 1 = Red

    print(f"Drawing {len(json_data['rooms'])} rooms...")

    for room in json_data["rooms"]:
        # Extract data (assuming units are in millimeters)
        x = room["x"]
        y = room["y"]
        w = room["w"]
        h = room["h"]

        # 4. DRAW WALLS (Using Polylines)
        # A polyline is better than 4 separate lines because it's a single object
        points = [
            (x, y),         # Bottom Left
            (x + w, y),     # Bottom Right
            (x + w, y + h), # Top Right
            (x, y + h),     # Top Left
            (x, y)          # Close the loop
        ]
        
        # Add the rectangle to the modelspace on the 'WALLS' layer
        msp.add_lwpolyline(points, dxfattribs={"layer": "WALLS"})

        # 5. DRAW TEXT (Room Labels)
        # Calculate center of the room for text placement
        center_x = x + (w / 2)
        center_y = y + (h / 2)

        msp.add_text(
            room["label"],
            height=250, # Text height in mm
            dxfattribs={"layer": "TEXT"}
        ).set_placement(
            (center_x, center_y),
            align=TextEntityAlignment.MIDDLE_CENTER
        )

    # 6. SAVE
    doc.saveas(filename)
    print(f"Success! File saved as {filename}")

# Run the function
if __name__ == "__main__":
    create_floorplan_dxf(house_data)