import time
import requests
import firebase_admin
from firebase_admin import credentials, db
from dotenv import load_dotenv
import os

load_dotenv()

POWERBI_PUSH_URL = os.getenv("POWERBI_PUSH_URL")
FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL")

LOW_STOCK_THRESHOLD = 5

cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred, {"databaseURL": FIREBASE_DB_URL})

sales_ref = db.reference("sales")
inventory_ref = db.reference("inventory")
activity_ref = db.reference("customer_activity")

last_sale_key = None
last_activity_key = None

print(" Unified Power BI pusher started... Press CTRL + C to stop.\n")

def post_rows(rows):
    if not rows:
        return
    r = requests.post(POWERBI_PUSH_URL, json=rows)
    if r.status_code != 200:
        print(" Power BI push failed:", r.status_code, r.text)

try:
    while True:
        # -----------------------------------------
        # 1) Push NEW SALES rows
        # -----------------------------------------
        sales = sales_ref.get() or {}
        sale_keys = sorted(sales.keys())

        start_index = 0
        if last_sale_key in sale_keys:
            start_index = sale_keys.index(last_sale_key) + 1

        new_sale_keys = sale_keys[start_index:]

        sale_rows = []
        inventory_rows = []

        for k in new_sale_keys:
            s = sales[k]

            # Push sale row
            sale_rows.append({
                "record_type": "sale",
                "time": s.get("time_of_sale", ""),
                "sku": s.get("sku", ""),
                "product_name": s.get("product_name", ""),
                "category": s.get("category", ""),
                "quantity": s.get("quantity", 0),
                "unit_price": s.get("unit_price", 0),
                "currency": s.get("currency", ""),
                "stock_level": None,
                "activity_type": None,
                "user_hash": None,
                "order_hash": s.get("order_hash", "")
            })

            # Push only the inventory row for the sold SKU
            sold_sku = s.get("sku", "")
            if sold_sku:
                item = inventory_ref.child(sold_sku).get()
                if item:
                    stock = item.get("stock_level", 0)

                    inventory_rows.append({
                        "record_type": "inventory",
                        "time": item.get("last_updated", ""),
                        "sku": sold_sku,
                        "product_name": item.get("product_name", ""),
                        "category": None,
                        "quantity": None,
                        "unit_price": None,
                        "currency": None,
                        "stock_level": stock,
                        "activity_type": "low_stock" if stock <= LOW_STOCK_THRESHOLD else "stock_update",
                        "user_hash": None,
                        "order_hash": None
                    })

            last_sale_key = k

        post_rows(sale_rows)
        if sale_rows:
            print(f" Sent {len(sale_rows)} new sales rows")

        post_rows(inventory_rows)
        if inventory_rows:
            print(f" Sent {len(inventory_rows)} changed inventory rows")

        # -----------------------------------------
        # 2) Push NEW ACTIVITY rows
        # -----------------------------------------
        activity = activity_ref.get() or {}
        act_keys = sorted(activity.keys())

        start_index = 0
        if last_activity_key in act_keys:
            start_index = act_keys.index(last_activity_key) + 1

        new_act_keys = act_keys[start_index:]

        act_rows = []
        for k in new_act_keys:
            a = activity[k]
            act_rows.append({
                "record_type": "activity",
                "time": a.get("time", ""),
                "sku": a.get("sku", ""),
                "product_name": a.get("product_name", ""),
                "category": None,
                "quantity": None,
                "unit_price": None,
                "currency": None,
                "stock_level": None,
                "activity_type": a.get("activity_type", ""),
                "user_hash": a.get("user_hash", ""),
                "order_hash": None
            })
            last_activity_key = k

        post_rows(act_rows)
        if act_rows:
            print(f" Sent {len(act_rows)} new activity rows")

        time.sleep(1)

except KeyboardInterrupt:
    print("\n Stopped by user (CTRL + C).")