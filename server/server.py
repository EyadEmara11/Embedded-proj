import threading
import time
import re

from flask import Flask, request, jsonify, Response
from flask_cors import CORS
import serial
import cv2

# ====================== SERIAL TO PICO ===========================
PICO_PORT = "COM3"   # change to your port if needed
PICO_BAUD = 115200

ser = serial.Serial(PICO_PORT, PICO_BAUD, timeout=0.01)

# Countdown / matching config
COUNTDOWN_SECONDS = 3.0       # TA: show countdown while matched
PARAM_TOLERANCE = 0.02        # same as firmware ±2%

status_lock = threading.Lock()
pico_status = {
    "state": 0,
    "hat": 0,                 # raw value from Pico STAT line
    "hat_worn": False,        # derived, reversed logic (object detected = True)
    "ai": 0,
    "At": 0.0,
    "Ac": 0.0,
    "Ft": 0.0,
    "Fc": 0.0,
    "Pt": 0.0,
    "Pc": 0.0,
    # derived extras for UI / TA requirements:
    "wave_ok": False,
    "countdown_active": False,
    "countdown_seconds": COUNTDOWN_SECONDS,
    "proximity_active": False,
    "signal_decrypted": False,
    "message": "",
    "target_ready": False,    # only true after a code is sent
}

# Internal timers / flags
match_start_time = None
signal_decrypted_flag = False
target_ready_flag = False      # gate for countdown logic


def within_tol(target: float, value: float, tol: float = PARAM_TOLERANCE) -> bool:
    """Relative tolerance check similar to firmware."""
    if abs(target) < 1e-6:
        return abs(value) < 1e-3
    return abs(value - target) / abs(target) <= tol


def parse_status_line(line: str):
    # Example:
    # STAT state=5 hat=1 ai=1 At=0.700 Ac=0.680 Ft=5.120 Fc=5.200 Pt=180.000 Pc=175.000
    global match_start_time, signal_decrypted_flag, target_ready_flag

    if not line.startswith("STAT"):
        return
    parts = line.strip().split()
    data = {}
    for p in parts[1:]:
        if '=' in p:
            k, v = p.split('=', 1)
            try:
                if k in ("state", "hat", "ai"):
                    data[k] = int(v)
                else:
                    data[k] = float(v)
            except ValueError:
                pass

    now = time.time()

    with status_lock:
        # -------- basic fields from Pico ----------
        if "state" in data:
            pico_status["state"] = data["state"]
        for key_map in [
            ("hat", "hat"), ("ai", "ai"),
            ("At", "At"), ("Ac", "Ac"),
            ("Ft", "Ft"), ("Fc", "Fc"),
            ("Pt", "Pt"), ("Pc", "Pc")
        ]:
            src, dst = key_map
            if src in data:
                pico_status[dst] = data[src]

        # --------- derived logic for TA -----------

        # 1) Reverse hat logic:
        #    For your KY-033 wiring:
        #       0 -> object detected (hat physically present)
        #       1 -> nothing detected
        #    You want: object detected = "hat worn".
        hat_raw = pico_status["hat"]
        hat_worn = (hat_raw == 1)      # <<<<<< THIS IS THE IMPORTANT LINE
        pico_status["hat_worn"] = hat_worn

        # 2) Waveform match (on server, same logic as firmware)
        At = pico_status["At"]
        Ac = pico_status["Ac"]
        Ft = pico_status["Ft"]
        Fc = pico_status["Fc"]
        Pt = pico_status["Pt"]
        Pc = pico_status["Pc"]
        ai = pico_status["ai"]

        wave_ok = (
            within_tol(At, Ac) and
            within_tol(Ft, Fc) and
            within_tol(Pt, Pc)
        )
        pico_status["wave_ok"] = wave_ok

        # 3) Countdown + proximity + messages

        # Once decrypted, stay decrypted until a new code / reset (simplified)
        if signal_decrypted_flag:
            pico_status["countdown_active"] = False
            pico_status["countdown_seconds"] = 0.0
            pico_status["proximity_active"] = hat_worn
            pico_status["signal_decrypted"] = True
            if pico_status["message"] != "SIGNAL DECRYPTED":
                pico_status["message"] = "SIGNAL DECRYPTED"
            return

        # If no code has been entered yet, we do NOT run countdown logic.
        if not target_ready_flag:
            pico_status["countdown_active"] = False
            pico_status["countdown_seconds"] = COUNTDOWN_SECONDS
            pico_status["signal_decrypted"] = False
            pico_status["proximity_active"] = hat_worn
            if not hat_worn:
                pico_status["message"] = "Proximity DEACTIVATED (hat not worn)"
            else:
                pico_status["message"] = ""
            return

        # Only after CODE entered (target_ready_flag == True) we allow timer:
        if hat_worn and wave_ok and ai == 1:
            if match_start_time is None:
                match_start_time = now
            elapsed = now - match_start_time
            remaining = max(0.0, COUNTDOWN_SECONDS - elapsed)

            pico_status["countdown_active"] = True
            pico_status["countdown_seconds"] = remaining
            pico_status["proximity_active"] = True

            if remaining <= 0.0:
                # countdown finished: success
                signal_decrypted_flag = True
                pico_status["signal_decrypted"] = True
                pico_status["message"] = "SIGNAL DECRYPTED"
            else:
                pico_status["signal_decrypted"] = False
                pico_status["message"] = f"HOLD MATCH… {remaining:0.1f}s"
        else:
            # Any break in conditions -> reset countdown
            match_start_time = None
            pico_status["countdown_active"] = False
            pico_status["countdown_seconds"] = COUNTDOWN_SECONDS
            pico_status["signal_decrypted"] = False
            pico_status["proximity_active"] = hat_worn
            if not hat_worn:
                pico_status["message"] = "Proximity DEACTIVATED (hat not worn)"
            else:
                # hat worn but mismatch / AI off
                pico_status["message"] = ""


def serial_reader_thread():
    buf = b""
    while True:
        try:
            chunk = ser.read(128)
            if chunk:
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        s = line.decode(errors="ignore")
                        parse_status_line(s)
                    except Exception:
                        pass
        except Exception as e:
            print("Serial read error:", e)
            time.sleep(1)


def send_code_to_pico(code: str):
    # Whenever we start a new code, reset countdown + decrypted flag
    global match_start_time, signal_decrypted_flag, target_ready_flag
    match_start_time = None
    signal_decrypted_flag = False
    target_ready_flag = True  # targets are now meaningful
    with status_lock:
        pico_status["signal_decrypted"] = False
        pico_status["countdown_active"] = False
        pico_status["countdown_seconds"] = COUNTDOWN_SECONDS
        pico_status["message"] = ""
        pico_status["target_ready"] = True

    msg = f"CODE:{code}\n".encode()
    ser.write(msg)


def send_ai_flag_to_pico(flag: int):
    msg = f"AI:{flag}\n".encode()
    ser.write(msg)

# ========================= AI TWIST (CV) =========================

ai_present = False

def ai_thread():
    global ai_present
    cap = cv2.VideoCapture(0)   # default webcam
    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    last_flag = -1
    while True:
        ret, frame = cap.read()
        if not ret:
            time.sleep(0.1)
            continue

        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = face_cascade.detectMultiScale(gray, 1.3, 5)

        ai_present = len(faces) > 0

        flag = 1 if ai_present else 0
        # send only when changed to reduce traffic
        if flag != last_flag:
            send_ai_flag_to_pico(flag)
            last_flag = flag

        # Optional: small window showing detection (for demo)
        for (x, y, w, h) in faces:
            cv2.rectangle(frame, (x, y), (x+w, y+h), (255, 255, 255), 2)
        cv2.imshow("AI Twist - Face Detection", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    cap.release()
    cv2.destroyAllWindows()

# ========================= FLASK APP =============================

app = Flask(__name__)
CORS(app)

HTML_PAGE = """
<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>Bio-Signal Decryptor</title>
    <style>
        body { font-family: Arial, sans-serif; background: #111; color: #eee; }
        .container { max-width: 900px; margin: 0 auto; padding: 20px; }
        .row { display: flex; gap: 20px; }
        .card { background: #222; padding: 15px; border-radius: 8px; flex: 1; }
        button { padding: 10px 14px; margin: 3px; font-size: 16px; }
        #waveCanvas { background: #000; width: 100%; height: 250px; }
        .status-item { margin: 5px 0; }
        .ok { color: #4CAF50; }
        .bad { color: #f44336; }
    </style>
</head>
<body>
<div class="container">
    <h1>Station 4 – Bio-Signal Decryptor</h1>

    <div class="row">
        <div class="card">
            <h2>Clue Keypad</h2>
            <input type="text" id="codeInput" maxlength="4" style="font-size:24px;width:120px;text-align:center;" />
            <div>
                <button onclick="pressDigit('1')">1</button>
                <button onclick="pressDigit('2')">2</button>
                <button onclick="pressDigit('3')">3</button><br/>
                <button onclick="pressDigit('4')">4</button>
                <button onclick="pressDigit('5')">5</button>
                <button onclick="pressDigit('6')">6</button><br/>
                <button onclick="pressDigit('7')">7</button>
                <button onclick="pressDigit('8')">8</button>
                <button onclick="pressDigit('9')">9</button><br/>
                <button onclick="pressDigit('0')">0</button>
                <button onclick="clearCode()">Clear</button>
                <button onclick="sendCode()">Start</button>
            </div>
            <p id="msg"></p>
        </div>
        <div class="card">
            <h2>Status</h2>
            <div class="status-item">State: <span id="stateText">-</span></div>
            <div class="status-item">Hat Sensor: <span id="hatStatus">-</span></div>
            <div class="status-item">Proximity: <span id="proxStatus">-</span></div>
            <div class="status-item">Countdown: <span id="timerStatus">-</span></div>
            <div class="status-item">AI Presence: <span id="aiStatus">-</span></div>
            <div class="status-item">Target (A,F,P): <span id="targetParams">-</span></div>
            <div class="status-item">Current (A,F,P): <span id="currentParams">-</span></div>
            <div class="status-item">Message: <span id="msgStatus">-</span></div>
        </div>
    </div>

    <div class="card" style="margin-top:20px;">
        <h2>Waveforms</h2>
        <canvas id="waveCanvas" width="800" height="250"></canvas>
    </div>
</div>

<script>
let lastStatus = null;

function pressDigit(d) {
    let inp = document.getElementById("codeInput");
    if (inp.value.length < 4) {
        inp.value += d;
    }
}

function clearCode() {
    document.getElementById("codeInput").value = "";
}

function sendCode() {
    let code = document.getElementById("codeInput").value;
    if (code.length !== 4) {
        document.getElementById("msg").innerText = "Enter 4 digits.";
        return;
    }
    fetch("/api/start", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({code: code})
    }).then(r => r.json()).then(data => {
        document.getElementById("msg").innerText = data.message;
    });
}

function stateName(id) {
    const names = {
        0:"INIT",1:"IDLE",2:"AWAIT_HAT",3:"TUNING_READING",
        4:"TUNING_CHECKING",5:"TUNING_MATCH_TIMER",6:"TUNING_MATCHED",
        7:"REWARD_EXTEND",8:"REWARD_UNLOCK",9:"REWARD_RETRACT",10:"ERROR"
    };
    return names[id] || ("STATE_"+id);
}

function drawWaves(status) {
    const canvas = document.getElementById("waveCanvas");
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0,0,canvas.width,canvas.height);

    const At = status.At, Ft = status.Ft, Pt = status.Pt*Math.PI/180.0;
    const Ac = status.Ac, Fc = status.Fc, Pc = status.Pc*Math.PI/180.0;

    const W = canvas.width;
    const H = canvas.height;
    const mid = H/2;

    const samples = 400;
    ctx.lineWidth = 2;

    // Target wave (white)
    ctx.beginPath();
    for (let i=0;i<samples;i++) {
        const t = i / samples * 2*Math.PI;
        const y = At * Math.sin(Ft*t + Pt);
        const xPix = i / samples * W;
        const yPix = mid - y * (H*0.4);
        if (i===0) ctx.moveTo(xPix,yPix); else ctx.lineTo(xPix,yPix);
    }
    ctx.strokeStyle = "#ffffff";
    ctx.stroke();

    // Current wave (cyan)
    ctx.beginPath();
    for (let i=0;i<samples;i++) {
        const t = i / samples * 2*Math.PI;
        const y = Ac * Math.sin(Fc*t + Pc);
        const xPix = i / samples * W;
        const yPix = mid - y * (H*0.4);
        if (i===0) ctx.moveTo(xPix,yPix); else ctx.lineTo(xPix,yPix);
    }
    ctx.strokeStyle = "#00ffff";
    ctx.stroke();
}

function pollStatus() {
    fetch("/api/status")
        .then(r => r.json())
        .then(status => {
            lastStatus = status;
            document.getElementById("stateText").innerText = stateName(status.state);

            // Hat logic is now "hat_worn" (0 from sensor = hat worn)
            document.getElementById("hatStatus").innerHTML =
                status.hat_worn
                  ? "<span class='ok'>Hat WORN</span>"
                  : "<span class='bad'>Hat NOT worn</span>";

            // Proximity indication
            document.getElementById("proxStatus").innerHTML =
                status.proximity_active
                  ? "<span class='ok'>ACTIVE</span>"
                  : "<span class='bad'>DEACTIVATED</span>";

            // Countdown timer
            let timerText = "-";
            if (status.signal_decrypted) {
                timerText = "DONE";
            } else if (status.countdown_active) {
                timerText = status.countdown_seconds.toFixed(1) + " s";
            }
            document.getElementById("timerStatus").innerText = timerText;

            // AI
            document.getElementById("aiStatus").innerHTML =
                status.ai ? "<span class='ok'>OK</span>" : "<span class='bad'>NO FACE</span>";

            // Parameters
            document.getElementById("targetParams").innerText =
                `A=${status.At.toFixed(2)}, F=${status.Ft.toFixed(2)}, P=${status.Pt.toFixed(1)}`;
            document.getElementById("currentParams").innerText =
                `A=${status.Ac.toFixed(2)}, F=${status.Fc.toFixed(2)}, P=${status.Pc.toFixed(1)}`;

            // Message (signal decrypted / proximity deactivated / etc.)
            document.getElementById("msgStatus").innerText = status.message || "";

            drawWaves(status);
        })
        .catch(err => console.error(err))
        .finally(() => {
            setTimeout(pollStatus, 100);
        });
}

pollStatus();
</script>

</body>
</html>
"""

@app.route("/")
def index():
    return Response(HTML_PAGE, mimetype="text/html")

@app.route("/api/start", methods=["POST"])
def api_start():
    data = request.get_json(silent=True) or {}
    code = str(data.get("code", "")).strip()
    if not re.fullmatch(r"\d{4}", code):
        return jsonify({"ok": False, "message": "Invalid code"}), 400
    send_code_to_pico(code)
    return jsonify({"ok": True, "message": f"Code {code} sent to station."})

@app.route("/api/status")
def api_status():
    with status_lock:
        s = dict(pico_status)
    return jsonify(s)

def flask_thread():
    app.run(host="0.0.0.0", port=5000, debug=False)

# ======================== MAIN BOOTSTRAP =========================
if __name__ == "__main__":
    t_serial = threading.Thread(target=serial_reader_thread, daemon=True)
    t_serial.start()

    t_ai = threading.Thread(target=ai_thread, daemon=True)
    t_ai.start()

    flask_thread()
