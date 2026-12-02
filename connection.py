import mysql.connector

conn = mysql.connector.connect(
    host="localhost",
    user="root",        # username MySQL (default laragon = root)
    password="",        # password MySQL (laragon biasanya kosong)
    database="its"      # nama database awak
)
cursor = conn.cursor(dictionary=True)
