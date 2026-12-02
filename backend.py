from flask import Flask, render_template, request, jsonify, redirect, url_for
import mysql.connector

app = Flask(__name__)

# Helper untuk connect DB
def get_db():
    return mysql.connector.connect(
        host="localhost",
        user="root",
        password="",
        database="its"
    )

# Route untuk paparkan ticket page ikut student_id
@app.route("/ticket/<int:student_id>")
def ticket(student_id):
    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()
    cursor.close()
    conn.close()

    if not student:
        return "❌ Student not found", 404

    return render_template("ticket.html", student=student)

# Route untuk submit ticket
@app.route("/submit_ticket", methods=["POST"])
def submit_ticket():
    student_id = request.form.get("student_id")
    section = request.form.get("section")
    description = request.form.get("description")

    if not all([student_id, section, description]):
        return jsonify({"success": False, "message": "Missing fields"}), 400

    conn = get_db()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT person_status FROM students WHERE id = %s", (student_id,))
    student = cursor.fetchone()
    person_status = student["person_status"] if student else "Unknown"
    cursor.close()

    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO tickets (student_id, person_status, section, description)
        VALUES (%s, %s, %s, %s)
    """, (student_id, person_status, section, description))
    conn.commit()
    cursor.close()
    conn.close()

    # ✅ return JSON (bukan redirect)
    return jsonify({"success": True, "message": "Ticket submitted successfully!"})

# Dummy kamera route (supaya redirect tak error)
@app.route("/")
def camera_page():
    return "<h2>📷 Kamera OpenCV di sini</h2>"

if __name__ == "__main__":
    app.run(debug=True)
