import json
import database_manger as dm

INCIDENT = {"id": None, "type": "accident", "location": "Road A",
            "timestamp": "2026-12-03 17:30:00", "duration": 30,
            "severity": "high", "status": "pending"}
TRAFFIC = {"vehicle_count": 25, "traffic_level": "heavy",
           "blockage_detected": True, "blockage_duration": 120}

dm.initialize_database(":memory:")
iid = dm.save_incident(dict(INCIDENT), source="cam_01")
tid = dm.save_traffic_status(dict(TRAFFIC), source="cam_01")

row = dm.get_all_incidents()[0]
sent = json.loads(row["payload_json"])
assert sent == INCIDENT and row["source"] == "cam_01" and row["created_at"]
assert (row["type"], row["location"], row["duration"], row["severity"]) == ("accident", "Road A", 30, "high")
t = dm.get_all_traffic()[0]
assert json.loads(t["payload_json"]) == TRAFFIC and t["blockage_detected"] == 1

dm.update_incident_status(iid, "acknowledged", changed_by="operator_ali")
dm.update_incident_status(iid, "closed", changed_by="operator_ali")
try:
    dm.update_incident_status(iid, "open"); raise SystemExit("should fail")
except ValueError:
    pass
for h in dm.get_incident_history(iid):
    print(h["from_status"], "->", h["to_status"], "by", h["changed_by"], "at", h["changed_at"])
print("OK")