import streamlit as st
import pandas as pd
import folium
import datetime
import os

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

    # Show Farmer's Exact Plot on Satellite Map
    c_lat = (farm["c1_lat"] + farm["c3_lat"]) / 2
    c_lon = (farm["c1_lon"] + farm["c3_lon"]) / 2

    m = folium.Map(
        location=[c_lat, c_lon],
        zoom_start=16,
        tiles="https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr="Esri Satellite"
    )
    coords = [
        [farm["c1_lat"], farm["c1_lon"]],
        [farm["c2_lat"], farm["c2_lon"]],
        [farm["c3_lat"], farm["c3_lon"]],
        [farm["c4_lat"], farm["c4_lon"]]
    ]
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

    # One-Tap Intrusion Report & In-App Camera Evidence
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

# --- TAB 2: REGISTER NEW OPEN-LAND FARM ---
with tab2:
    st.subheader("Register Open-Land Farm (No Fences Needed)")
    with st.form("register_farm"):
        new_id = st.text_input("Farm ID (e.g., BOK-004)", value=f"BOK-00{len(df)+1}")
        owner = st.text_input("Farmer Full Name")
        village = st.text_input("Village / Ward (e.g., Daffo, Sha, Mushere)")
        crop = st.selectbox("Primary Crop", ["Irish Potatoes", "Maize", "Millet", "Vegetables", "Other"])
        col1, col2 = st.columns(2)
        c1_lat = col1.number_input("Corner 1 Lat", value=9.3040, format="%.6f")
        c1_lon = col2.number_input("Corner 1 Lon", value=8.9850, format="%.6f")
        c3_lat = col1.number_input("Opposite Corner 3 Lat", value=9.3050, format="%.6f")
        c3_lon = col2.number_input("Opposite Corner 3 Lon", value=8.9862, format="%.6f")

        if st.form_submit_button("✅ Save Farm to Satellite Registry"):
            new_row = pd.DataFrame([{
                "farm_id": new_id, "owner": owner, "village": village, "crop": crop,
                "status": "green", "incident_info": "Newly Registered — Awaiting Next Satellite Pass",
                "c1_lat": c1_lat, "c1_lon": c1_lon,
                "c2_lat": c1_lat, "c2_lon": c3_lon,
                "c3_lat": c3_lat, "c3_lon": c3_lon,
                "c4_lat": c3_lat, "c4_lon": c1_lon
            }])
            df = pd.concat([df, new_row], ignore_index=True)
            df.to_csv("farms.csv", index=False)
            st.success(f"Registered {owner}'s farm ({new_id})! Refresh app to view on map.")

# --- TAB 3: FULL CONTROL ROOM OVERVIEW ---
with tab3:
    st.subheader("Bokkos LGA Control Room Overview")
    st.dataframe(df[["farm_id", "owner", "village", "crop", "status", "incident_info"]])
    if os.path.exists("camps.csv"):
        st.write("**Traced Night-Camp Corridors:**")
        st.dataframe(pd.read_csv("camps.csv"))

