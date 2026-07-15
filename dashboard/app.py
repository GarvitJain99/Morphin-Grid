import os
import time
import requests
import pandas as pd
import streamlit as st
from datetime import datetime, timedelta, timezone

st.set_page_config(
    page_title="Morphin Grid Telemetry Control Center",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded"
)

# API URL Configuration
API_URL = os.getenv("API_URL", "http://localhost:8000")

def get_api_status() -> bool:
    try:
        res = requests.get(f"{API_URL}/readings?limit=1", timeout=2)
        return res.status_code == 200
    except Exception:
        return False

# --- Page styling ---
st.markdown("""
<style>
    .reportview-container {
        background: #0d0e15;
    }
    .status-card {
        padding: 20px;
        border-radius: 10px;
        margin-bottom: 15px;
        border-left: 5px solid;
    }
    .status-active { background-color: #1a2f20; border-left-color: #2ecc71; }
    .status-warning { background-color: #2d2a15; border-left-color: #f1c40f; }
    .status-danger { background-color: #3a1515; border-left-color: #e74c3c; animation: blinker 1.5s linear infinite; }
    
    @keyframes blinker {
        50% { opacity: 0.7; }
    }
</style>
""", unsafe_allow_html=True)

st.title("⚡ Morphin Grid Telemetry Control Center")

# Sidebar
st.sidebar.image("https://upload.wikimedia.org/wikipedia/commons/e/e0/Placeholder_no_image.svg", width=80) # Placeholder / decorative
st.sidebar.title("Grid Operations")
api_online = get_api_status()
if api_online:
    st.sidebar.success("● Pipeline API Online")
else:
    st.sidebar.error("○ Pipeline API Offline (Retry or run API)")

# Menu options
menu = st.sidebar.radio(
    "Navigation",
    ["Grid Status & Alerts", "Telemetry Ingestion & Replay", "Pipeline Analytics"]
)

# -----------------
# 1. Grid Status & Alerts Page
# -----------------
if menu == "Grid Status & Alerts":
    st.subheader("Ranger Suit Health & Real-time Activity")
    
    if not api_online:
        st.warning("Please boot up the FastAPI server to fetch suit statuses.")
    else:
        # Fetch wellness alerts
        try:
            alerts_res = requests.get(f"{API_URL}/analytics/wellness-alerts", timeout=3).json()
            if alerts_res:
                st.error("🚨 EMERGENCY WELLNESS ALERTS DETECTED!")
                for alert in alerts_res:
                    level = alert["alert_level"]
                    ranger_name = alert["ranger_name"]
                    color = alert["color"]
                    duration = round(alert["duration_seconds"], 1)
                    
                    if level == "RED":
                        st.markdown(f"""
                        <div class="status-card status-danger">
                            <h4>⚠️ RANGER DOWN: {ranger_name} ({color} Ranger)</h4>
                            <p>Status has been <b>Down (Laying)</b> for {duration} seconds. Dispatch emergency Zord backup immediately!</p>
                        </div>
                        """, unsafe_allow_html=True)
                    else:
                        st.markdown(f"""
                        <div class="status-card status-warning">
                            <h4>⚠️ WARNING: {ranger_name} ({color} Ranger)</h4>
                            <p>Latest status indicates <b>Down</b> state. Monitoring bio-signs...</p>
                        </div>
                        """, unsafe_allow_html=True)
            else:
                st.success("✅ All Ranger bio-signatures stable. No wellness alerts active.")
        except Exception as e:
            st.error(f"Failed to fetch wellness alerts: {e}")

        st.write("---")
        st.subheader("Ranger Status Grid")
        
        # Grid of all rangers
        ranger_ids = ["red_ranger", "blue_ranger", "black_ranger", "yellow_ranger", "pink_ranger", "green_ranger"]
        
        cols = st.columns(3)
        for i, r_id in enumerate(ranger_ids):
            col = cols[i % 3]
            try:
                status_res = requests.get(f"{API_URL}/rangers/{r_id}/status", timeout=3)
                if status_res.status_code == 200:
                    r_status = status_res.json()
                    
                    # Determine display color
                    color_hex = "#FFFFFF"
                    if r_status["color"].lower() == "red": color_hex = "#e74c3c"
                    elif r_status["color"].lower() == "blue": color_hex = "#3498db"
                    elif r_status["color"].lower() == "black": color_hex = "#34495e"
                    elif r_status["color"].lower() == "yellow": color_hex = "#f1c40f"
                    elif r_status["color"].lower() == "pink": color_hex = "#e84393"
                    elif r_status["color"].lower() == "green": color_hex = "#2ecc71"
                    
                    # Card styling
                    card_class = "status-active"
                    if r_status["wellness_flag"] == "RED":
                        card_class = "status-danger"
                    elif r_status["wellness_flag"] == "YELLOW":
                        card_class = "status-warning"
                        
                    with col:
                        st.markdown(f"""
                        <div class="status-card {card_class}">
                            <h3 style="color: {color_hex}; margin-bottom: 5px;">{r_status['name']}</h3>
                            <p style="margin: 2px 0;"><b>Suit Code:</b> {r_status['ranger_id']}</p>
                            <p style="margin: 2px 0;"><b>Activity Label:</b> {r_status['latest_activity']}</p>
                            <p style="margin: 2px 0;"><b>Inference Confidence:</b> {round(r_status['confidence'] * 100, 1)}%</p>
                            <p style="margin: 2px 0;"><b>Wellness Signal:</b> {r_status['wellness_flag']}</p>
                        </div>
                        """, unsafe_allow_html=True)
                else:
                    col.info(f"Ranger {r_id} metadata exists but no telemetry received yet.")
            except Exception:
                col.error(f"Cannot fetch status for {r_id}.")

# -----------------
# 2. Telemetry Ingestion & Replay Page
# -----------------
elif menu == "Telemetry Ingestion & Replay":
    st.subheader("Data Ingestion Control Panel")
    
    if not api_online:
        st.warning("Please check API connection.")
    else:
        # File upload
        st.write("### 📤 Bulk Telemetry Ingestion")
        uploaded_file = st.file_uploader("Upload telemetry CSV or JSON file", type=["csv", "json"])
        
        if uploaded_file is not None:
            if st.button("Ingest Uploaded File"):
                with st.spinner("Uploading and enqueuing batch..."):
                    try:
                        files = {"file": (uploaded_file.name, uploaded_file.getvalue(), uploaded_file.type)}
                        res = requests.post(f"{API_URL}/ingest/file", files=files, timeout=10)
                        if res.status_code == 202:
                            st.success(f"File uploaded successfully! Batch ID: {res.json()['batch_id']}")
                        else:
                            st.error(f"Upload failed: {res.text}")
                    except Exception as e:
                        st.error(f"API post failure: {e}")

        st.write("---")
        
        # Test Data Generator triggers
        st.write("### 🧪 Seed Demo Telemetry Batches")
        st.write("Trigger ingestion from pre-generated CSV test files:")
        
        c1, c2, c3 = st.columns(3)
        
        # Paths to generated data files
        workspace_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        clean_csv_path = os.path.join(workspace_dir, "data", "clean_telemetry.csv")
        corrupted_csv_path = os.path.join(workspace_dir, "data", "corrupted_telemetry.csv")
        down_csv_path = os.path.join(workspace_dir, "data", "ranger_down_telemetry.csv")
        
        def ingest_local_file(filepath, label):
            if not os.path.exists(filepath):
                st.error(f"{label} file not found. Please run the data generator script first.")
                return
            with st.spinner(f"Ingesting {label}..."):
                try:
                    with open(filepath, "rb") as f:
                        files = {"file": (os.path.basename(filepath), f.read(), "text/csv")}
                        res = requests.post(f"{API_URL}/ingest/file", files=files, timeout=10)
                        if res.status_code == 202:
                            st.success(f"Batch Ingested! ID: {res.json()['batch_id']}")
                        else:
                            st.error(f"Ingestion failed: {res.text}")
                except Exception as e:
                    st.error(f"Error: {e}")

        with c1:
            if st.button("Ingest Clean Telemetry (Normal Activity)"):
                ingest_local_file(clean_csv_path, "Clean Telemetry")
        with c2:
            if st.button("Ingest Corrupted Telemetry (Virus Attack)"):
                ingest_local_file(corrupted_csv_path, "Corrupted Telemetry")
        with c3:
            if st.button("Ingest Emergency Telemetry (Ranger Down)"):
                ingest_local_file(down_csv_path, "Ranger Down Telemetry")

        st.write("---")
        
        # Replay mode
        st.write("### 🔄 Replay Mode Control Room")
        st.write("Select a past ingestion batch and re-stream it through the pipeline at accelerated speeds.")
        
        # Query list of batches from the new GET /batches endpoint
        batch_id_input = None
        try:
            batches_res = requests.get(f"{API_URL}/batches?limit=20", timeout=3)
            if batches_res.status_code == 200:
                batches = batches_res.json()
                if batches:
                    options = []
                    batch_map = {}
                    for b in batches:
                        label = f"Batch {b['id'][:8]}... | Source: {b['source']} | Status: {b['status']}"
                        if b['status'] == "failed" and b.get("error_message"):
                            label += f" (Err: {b['error_message'][:25]}...)"
                        options.append(label)
                        batch_map[label] = b['id']
                    
                    selected_label = st.selectbox("Select Ingestion Batch to Replay:", options)
                    batch_id_input = batch_map[selected_label]
                else:
                    st.info("No batches found in the pipeline. Please ingest some telemetry first.")
            else:
                st.error("Failed to fetch recent batches from the API.")
                batch_id_input = st.text_input("Enter Batch UUID to Replay:")
        except Exception as e:
            st.warning(f"Could not load recent batches: {e}")
            batch_id_input = st.text_input("Enter Batch UUID to Replay:")
            
        speed_factor = st.select_slider(
            "Replay Speed Factor",
            options=["1x", "2x", "5x", "10x", "20x"],
            value="10x"
        )
        
        if st.button("Trigger Replay"):
            if not batch_id_input:
                st.error("Please select or enter a valid batch ID.")
            else:
                with st.spinner("Dispatching replay task..."):
                    try:
                        res = requests.post(f"{API_URL}/replay/{batch_id_input}?speed={speed_factor}", timeout=5)
                        if res.status_code == 202:
                            st.success(f"Replay task dispatched successfully: {res.json()['message']}")
                        else:
                            st.error(f"Failed to trigger replay: {res.text}")
                    except Exception as e:
                        st.error(f"API call failed: {e}")

# -----------------
# 3. Pipeline Analytics Page
# -----------------
elif menu == "Pipeline Analytics":
    st.subheader("Data Cleaning & Model Analytics")
    
    if not api_online:
        st.warning("Please check API connection.")
    else:
        # Load Analytics Summary
        try:
            summary = requests.get(f"{API_URL}/analytics/summary", timeout=3).json()
            
            # Metrics Row
            m1, m2, m3, m4, m5 = st.columns(5)
            m1.metric("Total Records Ingested", f"{summary['total_records']:,}")
            m2.metric("Corrupted Packets", f"{summary['corrupted_count']:,}")
            m3.metric("Duplicate Packets", f"{summary['duplicate_count']:,}")
            m4.metric("Corruption Rate", f"{summary['corruption_rate']}%")
            m5.metric("Duplicate Rate", f"{summary['duplicate_rate']}%")
            
            # Activity label breakdown
            st.write("### Classified Activity Breakdown")
            breakdown = summary["activity_breakdown"]
            if breakdown:
                df_breakdown = pd.DataFrame(list(breakdown.items()), columns=["Activity", "Count"])
                st.bar_chart(df_breakdown.set_index("Activity"))
            else:
                st.info("No activities classified yet. Run telemetry ingestion.")
                
            st.write("---")
            
            # Time-range activity distribution
            st.write("### Activity Time-Series Bucket Distribution")
            
            col_t1, col_t2, col_res = st.columns(3)
            with col_t1:
                from_date = st.date_input("From Date", value=datetime.now() - timedelta(days=1))
            with col_t2:
                to_date = st.date_input("To Date", value=datetime.now() + timedelta(days=1))
            with col_res:
                bucket_res = st.selectbox("Time Bucket Size", options=["5m", "1h", "1d"], index=1)
                
            if st.button("Query Time Series"):
                # Convert dates to ISO timestamps
                from_iso = datetime.combine(from_date, datetime.min.time()).isoformat() + "Z"
                to_iso = datetime.combine(to_date, datetime.max.time()).isoformat() + "Z"
                
                try:
                    ts_res = requests.get(
                        f"{API_URL}/analytics/timerange?from={from_iso}&to={to_iso}&bucket={bucket_res}", 
                        timeout=5
                    ).json()
                    
                    if ts_res:
                        # Parse results into a dataframe
                        records = []
                        for bucket_data in ts_res:
                            b_start = bucket_data["bucket_start"]
                            dist = bucket_data["activity_distribution"]
                            row = {"Time": b_start}
                            row.update(dist)
                            records.append(row)
                            
                        df_ts = pd.DataFrame(records).fillna(0)
                        df_ts = df_ts.set_index("Time")
                        st.bar_chart(df_ts)
                    else:
                        st.info("No data returned for the selected time range.")
                except Exception as e:
                    st.error(f"Failed to fetch time series: {e}")
                    
        except Exception as e:
            st.error(f"Error loading analytics summary: {e}")
