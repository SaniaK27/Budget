import os
import re
import sqlite3
from flask import Flask, jsonify, request

app = Flask(__name__)
DB_NAME = "secure_budget.db"  # Standard path for persistent storage on Render


# Securely fetching the token from the cloud environment
SECRET_TOKEN = os.getenv("SMS_SECRET_TOKEN")


def init_db():
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS budget (
                id INTEGER PRIMARY KEY,
                total_budget REAL
            )
        """
        )
        cursor.execute("SELECT COUNT(*) FROM budget")
        if cursor.fetchone()[0] == 0:
            cursor.execute(
                "INSERT INTO budget (id, total_budget) VALUES (1, 20000.00)"
            )
            conn.commit()


def parse_upi_sms(sms_body):
    if not isinstance(sms_body, str):
        return None
    clean_text = sms_body.lower()
    if "debited" not in clean_text and "spent" not in clean_text:
        return None
    pattern = r"(?:rs\.?|inr)\s*([\d,]+\.\d{2})"
    match = re.search(pattern, clean_text)
    if match:
        try:
            return float(match.group(1).replace(",", ""))
        except ValueError:
            return None
    return None


@app.route("/sms-webhook", methods=["POST"])
def sms_webhook():
    client_token = request.headers.get("X-Secret-Token")
    if not client_token or client_token != SECRET_TOKEN:
        return jsonify({"status": "error", "message": "Unauthorized"}), 401

    data = request.get_json(silent=True)
    if not data or "message" not in data:
        return (
            jsonify({"status": "error", "message": "Invalid payload"}),
            400,
        )

    sms_text = data["message"]
    amount_spent = parse_upi_sms(sms_text)

    if amount_spent is not None:
        with sqlite3.connect(DB_NAME) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT total_budget FROM budget WHERE id = 1")
            current_budget = cursor.fetchone()[0]
            new_budget = current_budget - amount_spent
            cursor.execute(
                "UPDATE budget SET total_budget = ? WHERE id = 1",
                (new_budget,),
            )
            conn.commit()
        return (
            jsonify(
                {
                    "status": "success",
                    "deducted": amount_spent,
                    "remaining": new_budget,
                }
            ),
            200,
        )

    return jsonify({"status": "ignored"}), 200


# 💻 NEW: This endpoint lets you view your budget easily on your mobile browser!
@app.route("/", methods=["GET"])
def view_budget():
    with sqlite3.connect(DB_NAME) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT total_budget FROM budget WHERE id = 1")
        current_budget = cursor.fetchone()[0]
    return f"""
    <html>
        <head>
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <style>
                body {{ font-family: Arial, sans-serif; text-align: center; background-color: #f4f4f9; padding-top: 50px; }}
                .card {{ background: white; padding: 30px; border-radius: 15px; display: inline-block; box-shadow: 0 4px 8px rgba(0,0,0,0.1); }}
                h1 {{ color: #2c3e50; }}
                .balance {{ font-size: 2.5em; color: #27ae60; font-weight: bold; margin: 20px 0; }}
            </style>
        </head>
        <body>
            <div class="card">
                <h1>My Remaining Budget</h1>
                <div class="balance">₹{current_budget:,.2f}</div>
                <p>Tracking automatically via UPI SMS</p>
            </div>
        </body>
    </html>
    """


if __name__ == "__main__":
    init_db()
    # Cloud providers assign a dynamic port, so we read it from the environment
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)