import firebase_admin
from firebase_admin import credentials, db
from dotenv import load_dotenv
import os

load_dotenv()

FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL")

cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred, {"databaseURL": FIREBASE_DB_URL})

db.reference("sales").delete()
db.reference("inventory").delete()
db.reference("customer_activity").delete()

print(" Firebase reset complete: /sales, /inventory, /customer_activity cleared.")
