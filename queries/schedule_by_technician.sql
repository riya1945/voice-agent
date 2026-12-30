-- Tomorrow's schedule by technician
SELECT t.name AS technician, s.label AS slot, c.name AS customer, v.appliance,
       v.status, v.source, v.reason
FROM schedule sc
JOIN technicians t ON t.id = sc.technician_id
JOIN slots s       ON s.id = sc.slot_id
JOIN visits v      ON v.id = sc.visit_id
JOIN customers c   ON c.id = v.customer_id
WHERE sc.visit_date = (now() AT TIME ZONE 'Asia/Kolkata')::date + 1
ORDER BY t.name, sc.slot_id;
