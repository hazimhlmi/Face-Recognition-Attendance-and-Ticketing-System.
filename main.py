import cv2
import face_recognition
import numpy as np
import os
import mysql.connector
from datetime import datetime, timedelta
import webbrowser
from flask import Flask, jsonify, render_template, request, redirect

from backend import get_db

# --------------------------
# Settings
# --------------------------
CAMERA_ID = 0
THRESHOLD = 0.45
PROCESS_EVERY_N_FRAMES = 6
COOLDOWN_SECONDS = 10
FACE_DETECTED_DELAY = 2   # seconds
USE_DIRECTSHOW = True

# --------------------------
# Flask app
# --------------------------
app = Flask(__name__)

# --------------------------
# Connect MySQL
# --------------------------
conn = mysql.connector.connect(
    host="localhost",
    user="root",        # username MySQL
    password="",        # password MySQL
    database="its"      # nama database
)
cursor = conn.cursor(dictionary=True)

# --------------------------
# Load student data + encodings
# --------------------------
cursor.execute("SELECT id, name, person_status, matric_no, course, image_path FROM students")
students = cursor.fetchall()

known_encodings = []
known_infos = []

print("Memuat data pelajar dan membuat encodings...")
for row in students:
    img_path = str(row["image_path"]).strip().strip('"')
    if not os.path.isabs(img_path):
        img_path = os.path.join(os.getcwd(), img_path)
    if not os.path.exists(img_path):
        print(f"  ⚠️ Gambar tidak ditemui untuk '{row['name']}' -> {img_path}  (abaikan)")
        continue

    img = face_recognition.load_image_file(img_path)
    enc = face_recognition.face_encodings(img)
    if not enc:
        print(f"  ⚠️ Tiada muka dikesan dalam imej '{img_path}' untuk {row['name']}")
        continue

    known_encodings.append(enc[0])
    known_infos.append({
        "id": row["id"],
        "name": row["name"],
        "person_status": row["person_status"],
        "matric_no": row["matric_no"],
        "course": row["course"]
    })

print(f"  ✅ Loaded Data untuk student")

if not known_encodings:
    print("Tiada encodings berjaya dimuat. Semak gambar dalam database.")
    raise SystemExit

# --------------------------
# Attendance logging
# --------------------------
last_logged = {}  # matric_no -> datetime
face_detected_state = {}  # matric_no -> time when detected

def log_event_to_db(info, status):
    ts = datetime.now()
    date_str = ts.strftime("%Y-%m-%d")
    time_str = ts.strftime("%H:%M:%S")

    cursor.execute("SELECT id FROM attendance WHERE student_id = %s", (info["id"],))
    existing = cursor.fetchone()

    if existing:
        query = """
            UPDATE attendance
            SET status = %s, date = %s, time = %s
            WHERE student_id = %s
        """
        cursor.execute(query, (status, date_str, time_str, info["id"]))
    else:
        query = """
            INSERT INTO attendance (student_id, status, date, time)
            VALUES (%s, %s, %s, %s)
        """
        cursor.execute(query, (info["id"], status, date_str, time_str))

    conn.commit()
    print(f"[LOG] {date_str} {time_str} - {status} - {info['name']}")

# --------------------------
# Flask routes
# --------------------------
@app.route("/ticket/<int:student_id>")
def ticket(student_id):
    cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()
    return render_template("ticket.html", student=student)

@app.route("/submit_ticket", methods=["POST"])
def submit_ticket():
    student_id = request.form.get("student_id")
    section = request.form.get("section")
    description = request.form.get("description")

    if not all([student_id, section, description]):
        return jsonify({"success": False, "message": "Missing fields"}), 400

    # ✅ buka connection baru setiap kali request
    conn = get_db()

    # --- Ambil person_status dari students ---
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT person_status FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()
    person_status = student["person_status"] if student else "Unknown"
    cursor.close()

    # --- Insert ke tickets termasuk person_status ---
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO tickets (student_id, person_status, section, description)
        VALUES (%s, %s, %s, %s)
    """, (student_id, person_status, section, description))
    conn.commit()
    cursor.close()
    conn.close()  # ✅ close connection elok²

    # --- Return JSON supaya fetch boleh parse ---
    return jsonify({"success": True, "message": "Ticket submitted successfully!"})


# --------------------------
# Face recognition loop
# --------------------------
def run_camera():
    cap_flag = cv2.CAP_DSHOW if USE_DIRECTSHOW else 0
    cap = cv2.VideoCapture(CAMERA_ID, cap_flag) if USE_DIRECTSHOW else cv2.VideoCapture(CAMERA_ID)
    if not cap.isOpened():
        print(f"❌ Kamera ID {CAMERA_ID} tidak dapat dibuka.")
        return

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    print("📷 Kamera dibuka. Tekan 'q' untuk keluar.")

    frame_count = 0
    last_recognized_locations = []
    last_display_text = "No face detected"
    last_display_color = (0, 0, 255)

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                print("❌ Gagal membaca frame.")
                break

            frame_count += 1
            small_frame = cv2.resize(frame, (0, 0), fx=0.25, fy=0.25)
            rgb_small = cv2.cvtColor(small_frame, cv2.COLOR_BGR2RGB)

            current_display_text = last_display_text
            current_color = last_display_color
            current_boxes = last_recognized_locations

            if frame_count % PROCESS_EVERY_N_FRAMES == 0:
                face_locs = face_recognition.face_locations(rgb_small, model="hog")
                face_encs = face_recognition.face_encodings(rgb_small, face_locs)

                current_boxes = []
                if face_locs:
                    for (top, right, bottom, left), enc in zip(face_locs, face_encs):
                        dists = face_recognition.face_distance(known_encodings, enc)
                        best_i = int(np.argmin(dists))
                        best_dist = float(dists[best_i]) if len(dists) > 0 else 1.0

                        top_o, right_o, bottom_o, left_o = top*4, right*4, bottom*4, left*4

                        if best_dist < THRESHOLD:
                            info = known_infos[best_i]
                            now = datetime.now()
                            last_time = last_logged.get(info["matric_no"])

                            if (last_time is None) or (now - last_time > timedelta(seconds=COOLDOWN_SECONDS)):
                                log_event_to_db(info, "Approved")
                                last_logged[info["matric_no"]] = now
                                face_detected_state[info["matric_no"]] = now
                                current_display_text = f"Selamat datang, {info['name']}!"

                                # 🚀 Open browser with ticket page
                                webbrowser.open(f"http://127.0.0.1:5000/ticket/{info['id']}")

                            current_color = (0, 255, 0)
                            current_boxes.append((left_o, top_o, right_o, bottom_o, current_display_text, current_color))

                        else:
                            label = "Muka Tidak Dikenali"
                            color = (0, 0, 255)
                            current_boxes.append((left_o, top_o, right_o, bottom_o, label, color))
                            current_display_text = label
                            current_color = color
                else:
                    current_display_text = "No face detected"
                    current_color = (0, 0, 255)

                last_display_text = current_display_text
                last_display_color = current_color
                last_recognized_locations = current_boxes

            for (l, t, r, b, label, color) in current_boxes:
                cv2.rectangle(frame, (l, t), (r, b), color, 2)
                cv2.rectangle(frame, (l, t-28), (r, t), color, cv2.FILLED)
                cv2.putText(frame, label, (l+6, t-8), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255,255,255), 1)

            cv2.rectangle(frame, (10, 8), (850, 48), (0,0,0), cv2.FILLED)
            cv2.putText(frame, current_display_text, (20, 40), cv2.FONT_HERSHEY_SIMPLEX, 0.8, current_color, 2)

            cv2.imshow("Ticket Face System", frame)

            key = cv2.waitKey(1) & 0xFF
            if key == ord('q'):
                break

    finally:
        cap.release()
        cv2.destroyAllWindows()
        print("Stopped.")

# --------------------------
# Run Flask + Camera
# --------------------------
if __name__ == "__main__":
    import threading

    # Run Flask on background thread
    threading.Thread(target=lambda: app.run(debug=True, use_reloader=False)).start()

    # Run camera loop
    run_camera()
