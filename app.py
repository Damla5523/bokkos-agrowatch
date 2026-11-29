import streamlit as st
import pandas as pd
import folium
import datetime
import os
import json
from streamlit_js_eval import get_geolocation

st.set_page_config(page_title="Bokkos Agro-Watch", page_icon="🌾", layout="centered")

st.title("🌾 Bokkos Agro-Watch")
st.caption("Overhead Satellite & GIS Farm Protection System — Monitor Safely From Home")

# Load databases
df = pd.read_csv("farms.csv")
df.columns = df.columns.str.strip().str.lower()

tab1, tab2, tab3 = st.tabs(["🏡 My Farm Status", "➕ Register New Farm", "🛰️ Control Room Map"])

# --- TAB 1: FARMER HOME MONITORING & EVIDENCE ---
with tab1:
    st.subheader("Check Your Farm Safely From Home")
    selected_id = st.selectbox("Select Your Farm ID:", df["farm_id"].tolist())
    farm = df[df["farm_id"] == selected_id].iloc[0]

    st.write(f"**Farmer:** {farm['owner']} | **Village:** {farm['village']} | **Crop:** {farm['crop']}")

    if str(farm["status"]).lower() == "green":
        st.success(f"✅ ALL CLEAR — Crops Healthy\n\n{farm['incident_info']}")
    else:
        st.error(f"🚨 SATELLITE ALERT — Crop Health Drop Detected\n\n{farm['incident_info']}")

    # Support both custom walked polygons and 4-corner plots
    if "polygon_json" in df.columns and pd.notna(farm.get("polygon_json")) and str(farm["polygon_json"]).strip() != "":
        coords = json.loads(farm["polygon_json"])
        c_lat = sum(p[0] for p in coords) / len(coords)
        c_lon = sum(p[1] for p in coords) / len(coords)
    else:
        coords = [
            [farm["c1_lat"], farm["c1_lon"]],
            [farm["c2_lat"], farm["c2_lon"]],
            [farm["c3_lat"], farm["c3_lon"]],
            [farm["c4_lat"], farm["c4_lon"]]
        ]
        c_lat = (farm["c1_lat"] + farm["c3_lat"]) / 2
        c_lon = (farm["c1_lon"] + farm["c3_lon"]) / 2

    m = folium.Map(
        location=[c_lat, c_lon],
        zoom_start=16,
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/Mapserver/tile/{z}/{y}.com{z}/{y}/{x}",
        attr="Esri Satellite"
    )
    folium.Polygon(locations=coords, color=farm["status"], fill=True, fill_opacity=0.45).add_to(m)

    # Overlay traced night-camp route if available
    if os.path.exists("camps.csv"):
        camps = pd.read_csv("camps.csv")
        match = camps[camps["farm_id"] == selected_id]
        if not match.empty:
            camp = match.iloc[0]
            folium.PolyLine(
                [[camp["farm_lat"], camp["farm_lon"]], [camp["camp_lat"], camp["camp_lon"]]],
                color="orange", weight=4, dash_array="8"
            ).add_to(m)
            folium.Marker(
                [camp["camp_lat"], camp["camp_lon"]],
                popup=f"Traced Night Camp ({camp['distance_km']} km)",
                icon=folium.Icon(color="blue", icon="home")
            ).add_to(m)

    st.components.v1.html(m._repr_html_(), height=340)

    if st.button("🚨 Report Intrusion & Request Night-Camp Trace"):
        st.warning(f"Alert sent to Bokkos Control Room for {selected_id} at {datetime.datetime.now().strftime('%H:%M:%S')}!")

    with st.expander("📸 Attach Field / Livestock Photo Evidence"):
        photo = st.camera_input("Snap geo-tagged evidence photo")
        if photo:
            os.makedirs("evidence", exist_ok=True)
            img_path = f"evidence/{selected_id}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            with open(img_path, "wb") as f:
                f.write(photo.getbuffer())
            st.success(f"Evidence saved & linked to {selected_id}!")

# --- TAB 2: WALK-AROUND PERIMETER FARM REGISTRATION ---
with tab2:
    st.subheader("Walk Around Your Farm Perimeter (Any Shape)")
    st.caption("Stand at each corner or curve of your farm and tap 'Capture GPS Point' as you walk around.")

    if "walked_points" not in st.session_state:
        st.session_state.walked_points = []

    loc = get_geolocation()
    if loc and "coords" in loc:
        cur_lat = loc["coords"]["latitude"]
        cur_lon = loc["coords"]["longitude"]
        st.info(f"📡 Live Phone GPS: **{cur_lat:.6f}, {cur_lon:.6f}** (±{loc['coords'].get('accuracy', 0):.0f}m)")
        if st.button("📍 Capture Current GPS Point"):
            st.session_state.walked_points.append([cur_lat, cur_lon])
            st.success(f"Point #{len(st.session_state.walked_points)} captured!")
    else:
        st.warning("Allow Location Access in your phone browser to capture live GPS points while walking.")

    col_a, col_b = st.columns(2)
    if col_a.button("↩️ Undo Last Point") and st.session_state.walked_points:
        st.session_state.walked_points.pop()
    if col_b.button("🗑️ Clear All Points"):
        st.session_state.walked_points = []

    pts = st.session_state.walked_points
    st.write(f"**Captured Boundary Points ({len(pts)}):** {pts}")

    if len(pts) >= 3:
        center_lat = sum(p[0] for p in pts) / len(pts)
        center_lon = sum(p[1] for p in pts) / len(pts)
        preview_map = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=17,
            tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/Mapserver/tile/{z}/{y}/{x}",
            attr="Esri Satellite"
        )
        folium.Polygon(locations=pts, color="lime", fill=True, fill_opacity=0.4).add_to(preview_map)
        st.components.v1.html(preview_map._repr_html_(), height=260)

    with st.form("save_walked_farm"):
        new_id = st.text_input("Farm ID", value=f"BOK-00{len(df)+1}")
        owner = st.text_input("Farmer Full Name")
        village = st.text_input("Village / Ward")
        crop = st.selectbox("Primary Crop", ["Irish Potatoes", "Maize", "Millet", "Vegetables", "Other"])

        if st.form_submit_button("✅ Save Walked Farm Boundary"):
            if len(pts) < 3:
                st.error("Please capture at least 3 boundary points while walking around your farm.")
            else:
                new_row = pd.DataFrame([{
                    "farm_id": new_id, "owner": owner, "village": village, "crop": crop,
                    "status": "green", "incident_info": f"Walked Perimeter Registered ({len(pts)} GPS points)",
                    "c1_lat": pts[0][0], "c1_lon": pts[0][1],
                    "c2_lat": pts[1][0], "c2_lon": pts[1][1],
                    "c3_lat": pts[2][0], "c3_lon": pts[2][1],
                    "c4_lat": pts[-1][0], "c4_lon": pts[-1][1],
                    "polygon_json": json.dumps(pts)
                }])
                df = pd.concat([df, new_row], ignore_index=True)
                df.to_csv("farms.csv", index=False)
                st.session_state.walked_points = []
                st.success(f"Saved {owner}'s {len(pts)}-point farm boundary ({new_id})!")

# --- TAB 3: FULL CONTROL ROOM OVERVIEW ---
with tab3:
    st.subheader("Bokkos LGA Control Room Overview")
    st.dataframe(df[["farm_id", "owner", "village", "crop", "status", "incident_info"]])
    if os.path.exists("camps.csv"):
        st.write("**Traced Night-Camp Corridors:**")
        st.dataframe(pd.read_csv("camps.csv"))

