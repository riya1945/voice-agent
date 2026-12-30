// Cases sent to a human, most urgent first
printjson(
  db.decision_logs.find(
    { "handoff.needed": true, "handoff.status": "open" },
    { _id: 0, visit_id: 1, customer: 1, status: 1, reason: 1, "handoff.priority": 1, "handoff.reasons": 1 }
  ).sort({ "handoff.priority": 1 }).toArray()
);
