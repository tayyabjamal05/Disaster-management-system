import uuid

import server
import json

client = server.app.test_client()

# All application APIs are session-protected now, so authenticate first.
_email = f"integration_{uuid.uuid4().hex[:8]}@disaster.ai"
_res = client.post(
    "/api/auth/signup",
    json={"email": _email, "password": "Str0ngPassw0rd!", "full_name": "Integration Tester"},
)
assert _res.status_code == 201, f"Signup failed: {_res.status_code}"
print(f"Authenticated as {_email}")


print("--- 1. Testing GET / ---")
res = client.get("/")
assert res.status_code == 200, f"Status: {res.status_code}"
assert b"DISASTER" in res.data
print(f"Index HTML served successfully (Length: {len(res.data)} bytes)")

print("\n--- 2. Testing GET /api/health ---")
res = client.get("/api/health")
assert res.status_code == 200
data = res.get_json()
assert data["status"] == "healthy"
assert len(data["loaded_models"]) == 5
print(f"Health OK: loaded models = {data['loaded_models']}")

print("\n--- 3. Testing GET /api/dashboard ---")
res = client.get("/api/dashboard")
assert res.status_code == 200
data = res.get_json()
print(f"Dashboard: total records = {data['stats']['total_dataset_records']}, disaster count = {len(data['disasters'])}")

print("\n--- 4. Testing GET /api/results ---")
res = client.get("/api/results")
assert res.status_code == 200
data = res.get_json()
print(f"Results: {len(data['classification'])} classification rows, {len(data['regression'])} regression rows, {len(data['confusion_matrices'])} CM entries, {len(data['plots'])} plots")

print("\n--- 5. Testing GET /api/datasets ---")
res = client.get("/api/datasets")
assert res.status_code == 200
data = res.get_json()
print(f"Datasets: {len(data['datasets'])} total datasets found")

print("\n--- 6. Testing GET /api/datasets/preview ---")
res = client.get("/api/datasets/preview?name=earthquakes_clean.csv")
assert res.status_code == 200
data = res.get_json()
print(f"Preview: columns = {len(data['columns'])}, rows = {len(data['rows'])}")

print("\n--- 7. Testing Predictions Across All 5 Disaster Categories ---")
for disaster in ["flood", "earthquake", "landslide", "drought", "heatwave"]:
    res = client.post(f"/api/predict/{disaster}", json={"features": {}})
    assert res.status_code == 200, f"Prediction failed for {disaster}: {res.status_code}"
    pred = res.get_json()
    lbl = pred["classification"]["label"]
    risk = pred["classification"]["risk_level"]
    reg_val = pred["regression"]["details"].get("formatted", str(pred["regression"]["raw_value"]))
    lat = pred["inference_time_ms"]
    print(f"[{disaster.upper()}] Class: {lbl} ({risk}) | Reg: {reg_val} | Latency: {lat} ms")

print("\n--- 8. Testing Feature Importance ---")
res = client.get("/api/feature-importance/drought")
assert res.status_code == 200
data = res.get_json()
top_feats = list(data["classifier_importance"].get("Random Forest", {}).items())[:3]
print(f"Drought top features (RF): {top_feats}")

print("\n--- 9. Testing Evaluation Plot Image Serving ---")
res = client.get("/api/results/plots/drought_clf_f1.png")
assert res.status_code == 200
assert res.content_type == "image/png"
print(f"Plot image served successfully (Length: {len(res.data)} bytes)")

print("\n=== ALL 9 TEST SUITES COMPLETED WITH 100% SUCCESS! ===")
