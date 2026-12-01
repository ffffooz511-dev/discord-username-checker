import os
import re
import requests
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)

APIFY_TOKEN = os.environ.get("APIFY_TOKEN", "").strip()
APIFY_URL = os.environ.get(
    "APIFY_URL",
    "https://api.apify.com/v2/acts/neverempty~discord-username-checker/run-sync-get-dataset-items?format=json"
)

VALID_RE = re.compile(r"^[a-z0-9_.]{2,4}$")

def normalize_result(item):
    if isinstance(item, str):
        return {"username": item, "status": "unknown", "available": None, "details": ""}
    if not isinstance(item, dict):
        return {"username": str(item), "status": "unknown", "available": None, "details": ""}

    username = item.get("username") or item.get("user") or item.get("name") or ""
    available = item.get("available")
    status = str(item.get("status") or "").lower()

    if available is True or status in ("available", "free", "taken_false"):
        status = "available"
        available = True
    elif available is False or status in ("taken", "unavailable", "occupied"):
        status = "taken"
        available = False
    else:
        status = status or "unknown"

    return {
        "username": str(username),
        "status": status,
        "available": available,
        "details": str(item.get("reason") or item.get("message") or "")
    }

@app.get("/")
def index():
    return render_template("index.html")

@app.post("/api/check")
def check_usernames():
    if not APIFY_TOKEN:
        return jsonify(error="لم يتم إعداد APIFY_TOKEN على الخادم."), 500

    data = request.get_json(silent=True) or {}
    names = data.get("usernames", [])
    if not isinstance(names, list):
        return jsonify(error="أرسل قائمة أسماء صحيحة."), 400

    clean = []
    invalid = []
    for raw in names[:1000]:
        name = str(raw).strip().lower()
        if not name:
            continue
        if not VALID_RE.fullmatch(name) or name.startswith(".") or name.endswith(".") or ".." in name:
            invalid.append(name)
        elif name not in clean:
            clean.append(name)

    if not clean:
        return jsonify(error="لا توجد أسماء صالحة للفحص.", invalid=invalid), 400

    try:
        response = requests.post(
            APIFY_URL,
            headers={"Authorization": f"Bearer {APIFY_TOKEN}", "Content-Type": "application/json"},
            json={"usernames": clean},
            timeout=180
        )
        response.raise_for_status()
        payload = response.json()
        if isinstance(payload, dict):
            payload = payload.get("items") or payload.get("data") or payload.get("results") or [payload]
        if not isinstance(payload, list):
            payload = [payload]

        results = [normalize_result(x) for x in payload]
        return jsonify(results=results, invalid=invalid)
    except requests.RequestException as exc:
        detail = ""
        if getattr(exc, "response", None) is not None:
            detail = exc.response.text[:700]
        return jsonify(error="تعذر الاتصال بخدمة Apify. تحقق من إعدادات الـ Actor والـ API Token.", details=detail), 502
    except ValueError:
        return jsonify(error="ردّ الـ API ليس بصيغة JSON مفهومة."), 502

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")))
