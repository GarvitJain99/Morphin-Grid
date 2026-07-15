import sys
import os
import csv
import random
from datetime import datetime, timedelta, timezone

# Append current directory to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.utils.corruption import inject_corruption

def generate_base_readings(ranger_id: str, zord_id: str, num_readings: int, activity_type: str, start_time: datetime) -> list[dict]:
    """
    Generates clean telemetry readings matching the characteristics of a specific activity.
    """
    readings = []
    
    # Map friendly names to UCI HAR style behaviors
    # 1: Patrol (Walking)
    # 4: Resting / recovering (Sitting)
    # 5: Idle / guard stance (Standing)
    # 6: Down (Laying)
    
    for i in range(num_readings):
        ts = start_time + timedelta(milliseconds=i * 20)  # 50 Hz = 20ms steps
        
        # Base values
        acc_x, acc_y, acc_z = 0.0, 0.0, 9.8
        gyro_x, gyro_y, gyro_z = 0.0, 0.0, 0.0
        
        noise_acc = 0.05
        noise_gyro = 0.02
        
        if activity_type == "Patrol":  # Walking
            t = i * 0.02
            acc_x = 1.0 * random.choice([1, -1]) * abs(random.uniform(0.5, 1.5))
            acc_y = 0.5 * random.choice([1, -1]) * abs(random.uniform(0.3, 0.8))
            acc_z = 9.8 + 1.2 * (random.uniform(-0.5, 0.5))
            gyro_x = random.uniform(-0.8, 0.8)
            gyro_y = random.uniform(-0.8, 0.8)
            gyro_z = random.uniform(-0.8, 0.8)
        elif activity_type == "Terrain traversal":  # Climbing stairs
            acc_x = random.uniform(-2.5, 2.5)
            acc_y = random.uniform(-2.0, 2.0)
            acc_z = 9.8 + random.uniform(-3.5, 3.5)
            gyro_x = random.uniform(-1.5, 1.5)
            gyro_y = random.uniform(-1.5, 1.5)
            gyro_z = random.uniform(-1.5, 1.5)
        elif activity_type == "Resting / recovering":  # Sitting
            acc_x = random.normalvariate(0.2, noise_acc)
            acc_y = random.normalvariate(-0.1, noise_acc)
            acc_z = random.normalvariate(9.6, noise_acc)
            gyro_x = random.normalvariate(0.0, noise_gyro)
            gyro_y = random.normalvariate(0.0, noise_gyro)
            gyro_z = random.normalvariate(0.0, noise_gyro)
        elif activity_type == "Idle / guard stance":  # Standing
            acc_x = random.normalvariate(-0.1, noise_acc)
            acc_y = random.normalvariate(0.1, noise_acc)
            acc_z = random.normalvariate(9.8, noise_acc)
            gyro_x = random.normalvariate(0.0, noise_gyro)
            gyro_y = random.normalvariate(0.0, noise_gyro)
            gyro_z = random.normalvariate(0.0, noise_gyro)
        elif activity_type == "Down":  # Laying
            # Gravity shifts to the Y-axis when horizontal
            acc_x = random.normalvariate(0.1, noise_acc)
            acc_y = random.normalvariate(9.8, noise_acc)  # Gravity is on Y
            acc_z = random.normalvariate(0.2, noise_acc)  # Z is close to 0
            gyro_x = random.normalvariate(0.0, noise_gyro)
            gyro_y = random.normalvariate(0.0, noise_gyro)
            gyro_z = random.normalvariate(0.0, noise_gyro)
            
        readings.append({
            "ranger_id": ranger_id,
            "zord_id": zord_id,
            "timestamp": ts.isoformat() + "Z",
            "accel_x": round(acc_x, 5),
            "accel_y": round(acc_y, 5),
            "accel_z": round(acc_z, 5),
            "gyro_x": round(gyro_x, 5),
            "gyro_y": round(gyro_y, 5),
            "gyro_z": round(gyro_z, 5),
            "sensor_type": "suit_telemetry"
        })
        
    return readings

def save_csv(filename: str, readings: list[dict]):
    # Create directory if needed
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    
    keys = ["ranger_id", "zord_id", "timestamp", "accel_x", "accel_y", "accel_z", "gyro_x", "gyro_y", "gyro_z", "sensor_type"]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=keys)
        writer.writeheader()
        writer.writerows(readings)
    print(f"Saved {len(readings)} records to {filename}")

def main():
    print("Generating simulated telemetry files...")
    
    # We will generate datasets under a local 'data' folder
    data_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
    
    start_time = datetime.now(timezone.utc) - timedelta(minutes=10)
    
    # 1. Clean dataset (Red Ranger patrolling, resting, and resuming patrol)
    print("\n1. Generating clean telemetry...")
    clean_readings = []
    
    # Red Ranger Patrol (200 readings = 4 seconds)
    clean_readings.extend(generate_base_readings("red_ranger", "tyrannosaurus", 150, "Patrol", start_time))
    
    # Red Ranger Sitting (150 readings)
    ts_sitting = start_time + timedelta(milliseconds=150 * 20)
    clean_readings.extend(generate_base_readings("red_ranger", "tyrannosaurus", 150, "Resting / recovering", ts_sitting))
    
    # Blue Ranger Patrol (200 readings)
    clean_readings.extend(generate_base_readings("blue_ranger", "triceratops", 200, "Patrol", start_time))
    
    save_csv(os.path.join(data_dir, "clean_telemetry.csv"), clean_readings)
    
    # 2. Corrupted dataset (Injected with virus)
    print("\n2. Generating corrupted telemetry (virus simulation)...")
    corrupted_readings = []
    
    # Let's generate base readings for yellow and black rangers
    base_yellow = generate_base_readings("yellow_ranger", "sabertooth_tiger", 200, "Patrol", start_time)
    base_black = generate_base_readings("black_ranger", "mastodon", 200, "Resting / recovering", start_time)
    
    # Inject corruptions selectively
    for r in base_yellow + base_black:
        # 40% chance of injecting some corruption or duplication
        if random.random() < 0.40:
            corrupted_list = inject_corruption(r)
            corrupted_readings.extend(corrupted_list)
        else:
            corrupted_readings.append(r)
            
    # Also inject some completely malformed rows (truncated / wrong formats)
    save_csv(os.path.join(data_dir, "corrupted_telemetry.csv"), corrupted_readings)

    # 3. Emergency "Ranger Down" dataset (Green Ranger sustained LAYING)
    print("\n3. Generating emergency 'Ranger Down' telemetry...")
    down_readings = []
    
    # Green Ranger Down for a long period (600 readings = 12 seconds = ~4-5 windows)
    down_readings.extend(generate_base_readings("green_ranger", "dragonzord", 700, "Down", start_time))
    save_csv(os.path.join(data_dir, "ranger_down_telemetry.csv"), down_readings)

    print("\nAll datasets generated successfully in the 'data' directory!")

if __name__ == "__main__":
    main()
