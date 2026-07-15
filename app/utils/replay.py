import time
import requests
import logging
from datetime import datetime
from typing import List, Dict, Any

logger = logging.getLogger(__name__)

def parse_speed_factor(speed_str: str) -> float:
    """
    Parses speed string like '10x', '1x', '0.5x' into a float factor.
    Defaults to 1.0.
    """
    if not speed_str:
        return 1.0
    try:
        clean_str = speed_str.lower().replace("x", "")
        return float(clean_str)
    except ValueError:
        return 1.0

def run_replay(readings: List[Dict[str, Any]], speed: float, api_url: str):
    """
    Replays a list of raw readings back to the API.
    Sends POST requests to the API's ingest stream endpoint, spacing them out
    based on the time differences in the original timestamps divided by the speed factor.
    """
    if not readings:
        logger.warning("No readings to replay.")
        return

    # Parse timestamps to sort properly
    parsed_readings = []
    for r in readings:
        payload = r.get("payload_raw", {})
        ts_str = payload.get("timestamp")
        parsed_ts = None
        if ts_str:
            try:
                ts_str_clean = str(ts_str).strip()
                if ts_str_clean.endswith("+00:00Z") or ts_str_clean.endswith("+0000Z"):
                    ts_str_clean = ts_str_clean[:-1]
                elif ts_str_clean.endswith("Z"):
                    ts_str_clean = ts_str_clean.replace("Z", "+00:00")
                parsed_ts = datetime.fromisoformat(ts_str_clean).replace(tzinfo=None)
            except Exception:
                pass
        
        # Fallback to received_at of raw reading if timestamp is corrupt
        if not parsed_ts:
            parsed_ts = r.get("received_at")
            if parsed_ts and parsed_ts.tzinfo is not None:
                parsed_ts = parsed_ts.replace(tzinfo=None)
            
        parsed_readings.append({
            "timestamp": parsed_ts,
            "payload": payload
        })
        
    # Sort readings by time
    parsed_readings.sort(key=lambda x: x["timestamp"])
    
    logger.info(f"Starting replay of {len(parsed_readings)} readings at {speed}x speed to {api_url}")
    
    # Send first reading immediately
    first_reading = parsed_readings[0]
    try:
        requests.post(f"{api_url}/ingest/stream", json={"readings": [first_reading["payload"]]}, timeout=5)
    except Exception as e:
        logger.error(f"Replay stream failure: {e}")

    prev_time = first_reading["timestamp"]

    for i in range(1, len(parsed_readings)):
        curr_reading = parsed_readings[i]
        curr_time = curr_reading["timestamp"]
        
        # Calculate time delta in seconds
        delta = (curr_time - prev_time).total_seconds()
        
        # Clamp negative delta (if timestamps are corrupted out of order)
        if delta < 0:
            delta = 0
            
        # Adjust sleep time based on speed factor
        sleep_time = delta / speed
        
        # Cap sleep time to prevent huge delays in demo (e.g. max 2 seconds)
        sleep_time = min(sleep_time, 2.0)
        
        if sleep_time > 0:
            time.sleep(sleep_time)
            
        # Post reading
        try:
            requests.post(
                f"{api_url}/ingest/stream", 
                json={"readings": [curr_reading["payload"]]},
                timeout=5
            )
        except Exception as e:
            logger.error(f"Replay stream failure at reading {i}: {e}")
            
        prev_time = curr_time

    logger.info("Replay completed successfully.")
