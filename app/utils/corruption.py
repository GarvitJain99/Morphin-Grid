import random
from datetime import datetime, timedelta

def inject_corruption(reading: dict, corruption_types: list = None) -> list[dict]:
    """
    Ingests a clean reading dictionary and returns a list of dictionaries 
    (one or more, to support duplicate packets) with injected corruptions.
    """
    if corruption_types is None:
        # Standard list of available corruptions to pick from randomly
        corruption_types = ["missing_field", "out_of_range", "garbled_string", "timestamp_corruption", "duplicate_packet"]
        
    corrupted_readings = [reading.copy()]
    
    # 1. Duplicate packet: returns the packet multiple times
    if "duplicate_packet" in corruption_types and random.random() < 0.15:
        # Duplicate this reading 1 or 2 times
        for _ in range(random.randint(1, 2)):
            corrupted_readings.append(reading.copy())

    for r in corrupted_readings:
        # 2. Missing/null fields (sensor or timestamp missing)
        if "missing_field" in corruption_types and random.random() < 0.1:
            field_to_drop = random.choice(["accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z", "timestamp"])
            r[field_to_drop] = None

        # 3. Out-of-range values (impossible acceleration or gyroscope readings)
        if "out_of_range" in corruption_types and random.random() < 0.1:
            field_to_spike = random.choice(["accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z"])
            if r[field_to_spike] is not None:
                # Normal values are -15 to +15. Spikes will be -500 to +500.
                r[field_to_spike] = r[field_to_spike] * random.choice([50.0, -50.0]) + random.choice([250.0, -250.0])

        # 4. Garbled strings in text fields (e.g. ranger_id contains non-alphanumeric/control chars)
        if "garbled_string" in corruption_types and random.random() < 0.05:
            curr_id = str(r.get("ranger_id") or "red_ranger")
            split_idx = max(1, len(curr_id) // 2)
            r["ranger_id"] = curr_id[:split_idx] + "\x00\x01" + curr_id[split_idx:] + "_infected_virus_☠️"
            if "zord_id" in r and r["zord_id"]:
                r["zord_id"] = r["zord_id"] + "_⚠️"

        # 5. Timestamp corruption (out of order, duplicated, or invalid string format)
        if "timestamp_corruption" in corruption_types and random.random() < 0.1:
            ts_type = random.choice(["out_of_order", "malformed", "future"])
            if ts_type == "out_of_order":
                # Shift timestamp back in time by 1-5 hours
                try:
                    dt = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
                    r["timestamp"] = (dt - timedelta(hours=random.randint(1, 5))).isoformat()
                except Exception:
                    pass
            elif ts_type == "future":
                # Shift timestamp way into the future
                try:
                    dt = datetime.fromisoformat(r["timestamp"].replace("Z", "+00:00"))
                    r["timestamp"] = (dt + timedelta(days=365)).isoformat()
                except Exception:
                    pass
            elif ts_type == "malformed":
                r["timestamp"] = "INVALID_TIMESTAMP_STAMP_2026-99-99_XX:YY:ZZ"

    return corrupted_readings
