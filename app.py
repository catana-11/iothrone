from flask import Flask, request, jsonify, render_template, Response
import json
import time
from datetime import datetime

app = Flask(__name__)


ward_state = {
    "bed1": {
        "occupied": False,
        "temperature_c": None,
        "heart_rate_bpm": None,
        "rgb": {"r": 0, "g": 255, "b": 0},
        "alert": "NORMAL",  #normal or nurse_call or code_blue
        "buzzer": False,
        "last_update": None,
        "last_temp_update": None,
        "last_hr_update": None,
    },
    "bed2": {
        "occupied": False,
        "temperature_c": None,
        "heart_rate_bpm": None,
        "rgb": {"r": 0, "g": 255, "b": 0},
        "alert": "NORMAL",
        "buzzer": False,
        "last_update": None,
        "last_temp_update": None,
        "last_hr_update": None,
    }
}


last_event_id = 0

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def validate_payload(payload: dict):
    """
    expected from nodemcu:
    {
      "bed": 1,
      "occupied": 0/1,
      "temp": 36.7,            
      "hr": 82,                
      "alert": "NORMAL"|"NURSE_CALL"|"CODE_BLUE", 
      "buzzer": 0/1,           
      "rgb": {"r":0,"g":255,"b":0} 
    }
    """
    if "bed" not in payload:
        return False, "Missing 'bed'"
    if payload["bed"] not in [1, 2]:
        return False, "Invalid bed number (use 1 or 2)"
    return True, None


def compute_rgb_from_alert(alert: str, occupied: bool):

    if not occupied:
        return {"r": 0, "g": 255, "b": 0}  # green

    if alert == "NURSE_CALL":
        return {"r": 255, "g": 200, "b": 0}  # yellow
    if alert == "CODE_BLUE":
        return {"r": 255, "g": 0, "b": 0}  # red

    #normal but occupied
    return {"r": 40, "g": 120, "b": 255}  # blue


def bump_event():
    global last_event_id
    last_event_id += 1


#--------------------------------------------------------------------
@app.get("/")
def dashboard():
    return render_template("dashboard.html")


@app.get("/api/state")
def api_state():
    return jsonify({
        "ok": True,
        "server_time": now_str(),
        "state": ward_state
    })


@app.post("/api/update")
def api_update():

    payload = request.get_json(silent=True) or {}
    valid, err = validate_payload(payload)
    if not valid:
        return jsonify({"ok": False, "error": err}), 400

    bed_key = "bed1" if payload["bed"] == 1 else "bed2"
    bed = ward_state[bed_key]

    #occupancy
    if "occupied" in payload:
        bed["occupied"] = bool(payload["occupied"])

    #alert
    if "alert" in payload:
        bed["alert"] = payload["alert"]

    #temperature 
    if "temp" in payload and payload["temp"] is not None:
        bed["temperature_c"] = float(payload["temp"])
        bed["last_temp_update"] = now_str()

    #heart rate
    if "hr" in payload and payload["hr"] is not None:
        bed["heart_rate_bpm"] = int(payload["hr"])
        bed["last_hr_update"] = now_str()

    #buzzer
    if "buzzer" in payload:
        bed["buzzer"] = bool(payload["buzzer"])

    #rgb handling
    if "rgb" in payload and isinstance(payload["rgb"], dict):
        rgb = payload["rgb"]
        bed["rgb"] = {
            "r": int(rgb.get("r", 0)),
            "g": int(rgb.get("g", 0)),
            "b": int(rgb.get("b", 0)),
        }
    else:
        bed["rgb"] = compute_rgb_from_alert(bed["alert"], bed["occupied"])

    bed["last_update"] = now_str()

    bump_event()
    return jsonify({"ok": True, "bed": bed_key, "state": bed})


@app.post("/api/ack")
def api_ack(): #nurse acknowledges

    payload = request.get_json(silent=True) or {}
    bed_no = payload.get("bed")
    if bed_no not in [1, 2]:
        return jsonify({"ok": False, "error": "bed must be 1 or 2"}), 400

    bed_key = "bed1" if bed_no == 1 else "bed2"
    bed = ward_state[bed_key]

    #means stop buzzer and clear alerts
    bed["alert"] = "NORMAL"
    bed["buzzer"] = False
    bed["rgb"] = compute_rgb_from_alert(bed["alert"], bed["occupied"])
    bed["last_update"] = now_str()

    bump_event()
    return jsonify({"ok": True, "message": f"Acknowledged {bed_key}", "state": bed})


@app.get("/api/commands")
def api_commands():

    commands = {
        "bed1": [],
        "bed2": []
    }
    for bed_key in ["bed1", "bed2"]:
        bed = ward_state[bed_key]
        if bed["alert"] == "CODE_BLUE":
            commands[bed_key].append("CODE_BLUE")
        elif bed["alert"] == "NURSE_CALL":
            commands[bed_key].append("NURSE_CALL")

        if bed["buzzer"]:
            commands[bed_key].append("BUZZER_ON")
        else:
            commands[bed_key].append("BUZZER_OFF")

        commands[bed_key].append({"RGB": bed["rgb"]})

    return jsonify({"ok": True, "commands": commands})


@app.get("/events")
def sse_events():

    def event_stream():
        last_sent = -1
        while True:
            global last_event_id
            if last_event_id != last_sent:
                last_sent = last_event_id
                data = json.dumps({
                    "server_time": now_str(),
                    "state": ward_state
                })
                yield f"id: {last_sent}\n"
                yield f"data: {data}\n\n"
            time.sleep(0.5)

    return Response(event_stream(), mimetype="text/event-stream")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
