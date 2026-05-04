import time
import random
import uuid
from datetime import datetime, timezone

import pandas as pd
import firebase_admin
from firebase_admin import credentials, db
from dotenv import load_dotenv
import os

load_dotenv()

FIREBASE_DB_URL = os.getenv("FIREBASE_DB_URL")

# --- Connect to Firebase ---
cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred, {"databaseURL": FIREBASE_DB_URL})

sales_ref = db.reference("sales")
inventory_ref = db.reference("inventory")
activity_ref = db.reference("customer_activity")

# --- Load inventory file ---
inventory_df = pd.read_csv("data/inventory_data.csv")

inventory = {}
product_weights = {}
product_prices = {}

for _, row in inventory_df.iterrows():
    sku = str(row["SKU"])
    product_name = str(row["Product Name"])
    stock_level = int(row["Stock Level"])

    inventory[sku] = {
        "product_name": product_name,
        "size": str(row["Size"]),
        "color": "" if pd.isna(row["Color"]) else str(row["Color"]),
        "stock_level": stock_level,
        "last_updated": datetime.now(timezone.utc).isoformat()
    }

    # Give each product a stable price
    product_prices[sku] = round(random.uniform(50, 350), 2)

    # Make some products more likely to be chosen than others
    # Higher stock products get slightly higher visibility
    product_weights[sku] = max(1, min(stock_level, 20))

# Upload starting inventory
inventory_ref.set(inventory)
print(" Starting inventory uploaded to Firebase.")

# -----------------------------
# Simulation settings
# -----------------------------
MAX_EVENTS = 300
CURRENCY = "GHS"

# More realistic customer behavior
BASE_EVENT_WEIGHTS = {
    "view": 70,
    "add_to_cart": 20,
    "purchase": 10
}

# Recently carted items become more likely to be purchased
recent_cart_skus = []

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def make_order_hash():
    return uuid.uuid4().hex[:12]

def make_user_hash():
    return uuid.uuid4().hex[:10]

def category_for_product(product_name: str):
    name = product_name.lower()
    if "bag" in name:
        return "Bags"
    if "shoe" in name or "heel" in name:
        return "Footwear"
    if "glass" in name or "sunglass" in name:
        return "Accessories"
    return "Clothing"

def get_current_phase(event_count):
    """
    Create quiet and peak periods.
    This repeats every 60 events.
    """
    phase = event_count % 60

    if 1 <= phase <= 15:
        return "quiet"
    elif 16 <= phase <= 40:
        return "normal"
    else:
        return "peak"

def get_phase_weights(phase):
    if phase == "quiet":
        return {"view": 75, "add_to_cart": 18, "purchase": 7}
    elif phase == "peak":
        return {"view": 55, "add_to_cart": 25, "purchase": 20}
    return BASE_EVENT_WEIGHTS

def get_phase_sleep(phase):
    if phase == "quiet":
        return random.uniform(4, 6)
    elif phase == "peak":
        return random.uniform(0.8, 2)
    return random.uniform(2, 4)

def pick_event_type(weights):
    return random.choices(
        population=list(weights.keys()),
        weights=list(weights.values()),
        k=1
    )[0]

def pick_in_stock_sku():
    in_stock = [sku for sku, p in inventory.items() if p["stock_level"] > 0]
    if not in_stock:
        return None

    in_stock_weights = [product_weights[sku] for sku in in_stock]
    return random.choices(in_stock, weights=in_stock_weights, k=1)[0]

def pick_purchase_sku():
    """
    Purchases are more likely to come from recently added-to-cart items.
    """
    valid_cart_skus = [sku for sku in recent_cart_skus if inventory.get(sku, {}).get("stock_level", 0) > 0]
    if valid_cart_skus and random.random() < 0.7:
        return random.choice(valid_cart_skus)
    return pick_in_stock_sku()

def generate_quantity(phase):
    """
    Most purchases are 1 item.
    Sometimes 2.
    Rarely 3 or 4.
    Peak periods allow slightly more multi-item orders.
    """
    if phase == "peak":
        return random.choices([1, 2, 3, 4], weights=[55, 25, 15, 5], k=1)[0]
    return random.choices([1, 2, 3], weights=[75, 20, 5], k=1)[0]

event_count = 1
sale_count = 1

print(" Simulation started. Press CTRL + C to stop anytime.\n")

try:
    while event_count <= MAX_EVENTS:
        phase = get_current_phase(event_count)
        weights = get_phase_weights(phase)
        event_type = pick_event_type(weights)

        # Pick product
        if event_type == "purchase":
            sku = pick_purchase_sku()
        else:
            sku = pick_in_stock_sku()

        if sku is None:
            print(" No stock left. Stopping simulation.")
            break

        product = inventory[sku]
        product_name = product["product_name"]

        # Write customer activity
        user_event = {
            "user_hash": make_user_hash(),
            "activity_type": event_type,
            "time": now_iso(),
            "product_name": product_name,
            "sku": sku
        }
        activity_ref.child(f"event_{event_count:06d}").set(user_event)

        # Track add-to-cart behavior
        if event_type == "add_to_cart":
            recent_cart_skus.append(sku)
            # Keep the list short
            if len(recent_cart_skus) > 50:
                recent_cart_skus.pop(0)

        # If purchase: write sale + reduce stock
        if event_type == "purchase":
            qty = generate_quantity(phase)
            available_stock = int(product["stock_level"])
            qty = min(qty, available_stock)  # cannot sell more than available

            price = product_prices[sku]

            sale = {
                "order_hash": make_order_hash(),
                "sku": sku,
                "product_name": product_name,
                "category": category_for_product(product_name),
                "quantity": qty,
                "time_of_sale": now_iso(),
                "unit_price": price,
                "currency": CURRENCY
            }

            sales_ref.child(f"sale_{sale_count:06d}").set(sale)

            new_stock = max(0, available_stock - qty)
            inventory[sku]["stock_level"] = new_stock
            inventory[sku]["last_updated"] = now_iso()

            inventory_ref.child(sku).update({
                "stock_level": new_stock,
                "last_updated": inventory[sku]["last_updated"]
            })

            print(f" Sale: {product_name} | qty {qty} | phase {phase} | stock now {new_stock}")
            sale_count += 1
        else:
            print(f" Activity: {event_type} on {product_name} | phase {phase}")

        event_count += 1
        time.sleep(get_phase_sleep(phase))

    print("\n Simulation complete.")

except KeyboardInterrupt:
    print("\n Stopped by user (CTRL + C).")