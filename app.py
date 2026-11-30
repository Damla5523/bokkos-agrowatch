import streamlit as st
import pandas as pd
import folium
import datetime
import os
import json
import hashlib
import hmac
import re
from streamlit_js_eval import get_geolocation

st.set_page_config(page_title="Bokkos Agro-Watch", page_icon="🌾", layout="centered")

ADMIN_PASSCODE = str(st.secrets.get("ADMIN_PASSCODE", "")).strip()

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.strip().encode("utf-8")).hexdigest()

def is_strong_password(pw: str):
    if len(pw) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", pw):
        return False, "Password must include at least 1 uppercase letter (A-Z)."
    if not re.search(r"[a-z]", pw):
        return False, "Password must include at least 1 lowercase letter (a-z)."
    if not re.search(r"[0-9]", pw):
        return False, "Password must include at least 1 number (0-9)."
    return True, ""

# Initialize session navigation state
if "auth_role" not in st.session_state:
    st.session_state.auth_role = None  # None, "farmer", or "admin"
if "farmer_login_id" not in st.session_state:
    st.session_state.farmer_login_id = ""

# Load database
df = pd.read_csv("farms.csv", dtype={"username": str, "phone": str, "password_hash": str})
df.columns = df.columns.str.strip().str.lower()
for col, default in [("username", ""), ("phone", ""), ("password_hash", "Bokkos@2026")]:
    if col not in df.columns:
        df[col] = default
df["username"] = df["username"].fillna("").astype(str).str.strip().str.lower()
df["phone"] = df["phone"].fillna("").astype(str).str.strip()
df["password_hash"] = df["password_hash"].fillna("").astype(str).str.strip().apply(
    lambda x: x if len(x) == 64 else hash_password(x)
)

st.title("🌾 Bokkos Agro-Watch")
st.caption("Overhead Satellite & GIS Farm Protection System")

# =========================================================
# VIEW 1: DEDICATED FARMER DASHBOARD (ONLY AFTER SIGN-IN)
# =========================================================
if st.session_state.auth_role == "farmer":
    user_match = df[(df["username"] == st.session_state.farmer_login_id) | (df["phone"] == st.session_state.farmer_login_id)]
    if user_match.empty:
        st.session_state.auth_role = None
        st.rerun()

    top_l, top_r = st.columns([3, 1])
    top_l.subheader(f"🏡 Welcome, {user_match.iloc[0]['owner']}")
    if top_r.button("🚪 Sign Out"):
        st.session_state.auth_role = None
        st.session_state.farmer_login_id = ""
        st.rerun()

    if len(user_match) > 1:
        chosen_farm_id = st.selectbox("Select Your Farm Plot:", user_match["farm_id"].tolist())
        farm = user_match[user_match["farm_id"] == chosen_farm_id].iloc
    else:
        farm = user_match.iloc[0]

    selected_id = farm["farm_id"]
    st.write(f"**Farm ID:** {selected_id} | **Village:** {farm['village']} | **Crop:** {farm['crop']} | **Phone:** {farm['phone']}")

    if str(farm["status"]).lower() == "green":
        st.success(f"✅ ALL CLEAR — Crops Healthy\n\n{farm['incident_info']}")
    else:
        st.error(f"🚨 SATELLITE ALERT — Crop Health Drop Detected\n\n{farm['incident_info']}")

    if "polygon_json" in df.columns and pd.notna(farm.get("polygon_json")) and str(farm["polygon_json"]).strip() != "":
        coords = json.loads(farm["polygon_json"])
        c_lat = sum(p[0] for p in coords) / len(coords)
        c_lon = sum(p[1] for p in coords) / len(coords)
    else:
        coords = [
            [float(farm["c1_lat"]), float(farm["c1_lon"])],
            [float(farm["c2_lat"]), float(farm["c2_lon"])],
            [float(farm["c3_lat"]), float(farm["c3_lon"])],
            [float(farm["c4_lat"]), float(farm["c4_lon"])]
        ]
        c_lat = (float(farm["c1_lat"]) + float(farm["c3_lat"])) / 2
        c_lon = (float(farm["c1_lon"]) + float(farm["c3_lon"])) / 2

    m = folium.Map(
        location=[c_lat, c_lon],
        zoom_start=16,
        tiles="https://arcgisonline.com{z}/{y}/{x}",
        attr="Esri Satellite"
    )
    folium.Polygon(locations=coords, color=farm["status"], fill=True, fill_opacity=0.45).add_to(m)
    st.components.v1.html(m._repr_html_(), height=360)

    if st.button("🚨 Report Intrusion & Request Control Room Dispatch"):
        st.warning(f"Priority alert sent to Bokkos Control Room for {selected_id} ({farm['owner']} - {farm['phone']}) at {datetime.datetime.now().strftime('%H:%M:%S')}!")

    with st.expander("📸 Attach Field / Livestock Photo Evidence"):
        photo = st.camera_input("Snap geo-tagged evidence photo")
        if photo:
            os.makedirs("evidence", exist_ok=True)
            img_path = f"evidence/{selected_id}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
            with open(img_path, "wb") as f:
                f.write(photo.getbuffer())
            st.success(f"Evidence saved & linked to {selected_id}!")

# =========================================================
# VIEW 2: DEDICATED OWNER CONTROL ROOM (ONLY AFTER ADMIN LOGIN)
# =========================================================
elif st.session_state.auth_role == "admin":
    top_l, top_r = st.columns([3, 1])
    top_l.subheader("🛡️ Master Control Room Dashboard")
    if top_r.button("🚪 Sign Out"):
        st.session_state.auth_role = None
        st.rerun()

    st.success("All Registered Farms & Confidential Night-Camp Corridors")
    st.dataframe(df[["farm_id", "owner", "username", "phone", "village", "crop", "status", "incident_info"]])

    ctrl_map = folium.Map(
        location=[9.302, 8.983],
        zoom_start=14,
        tiles="https://arcgisonline.com{z}/{y}/{x}",
        attr="Esri Satellite"
    )
    for _, r in df.iterrows():
        if "polygon_json" in df.columns and pd.notna(r.get("polygon_json")) and str(r["polygon_json"]).strip() != "":
            poly_coords = json.loads(r["polygon_json"])
        else:
            poly_coords = [
                [float(r["c1_lat"]), float(r["c1_lon"])],
                [float(r["c2_lat"]), float(r["c2_lon"])],
                [float(r["c3_lat"]), float(r["c3_lon"])],
                [float(r["c4_lat"]), float(r["c4_lon"])]
            ]
        plot_color = "red" if str(r["status"]).lower() == "red" else "lime"
        folium.Polygon(
            locations=poly_coords,
            color=plot_color,
            fill=True,
            fill_opacity=0.45,
            popup=f"{r['farm_id']} | {r['owner']} ({r['phone']}) - {r['crop']} [{r['status'].upper()}]"
        ).add_to(ctrl_map)

    if os.path.exists("camps.csv"):
        camps = pd.read_csv("camps.csv")
        st.write("**Traced Night-Camp Corridors (Confidential):**")
        st.dataframe(camps)
        for _, camp in camps.iterrows():
            folium.PolyLine(
                [[camp["farm_lat"], camp["farm_lon"]], [camp["camp_lat"], camp["camp_lon"]]],
                color="orange", weight=4, dash_array="8"
            ).add_to(ctrl_map)
            folium.Marker(
                [camp["camp_lat"], camp["camp_lon"]],
                popup=f"Traced Night Camp ({camp['distance_km']} km)",
                icon=folium.Icon(color="blue", icon="home")
            ).add_to(ctrl_map)

    st.components.v1.html(ctrl_map._repr_html_(), height=400)

# =========================================================
# VIEW 3: PUBLIC LANDING PAGE (LOGIN / SIGN-UP / ADMIN ACCESS)
# =========================================================
else:
    tab1, tab2, tab3 = st.tabs(["🏡 Farmer Sign In", "➕ New Farmer Sign-Up", "🛡️ Control Room"])

    with tab1:
        st.subheader("Farmer Portal — Sign In")
        with st.form("farmer_login_form"):
            login_id = st.text_input("Username or Phone Number", placeholder="e.g., markus or 08031111111").strip().lower()
            login_pw = st.text_input("Password", type="password")
            if st.form_submit_button("🔓 Sign In to My Farm"):
                user_match = df[(df["username"] == login_id) | (df["phone"] == login_id)]
                if user_match.empty:
                    st.error("❌ No farm account found with that Username or Phone Number.")
                elif hash_password(login_pw) != str(user_match.iloc[0]["password_hash"]).strip():
                    st.error("❌ Incorrect password.")
                else:
                    st.session_state.auth_role = "farmer"
                    st.session_state.farmer_login_id = login_id
                    st.rerun()

        with st.expander("🔑 Forgot Password? Reset Here"):
            with st.form("reset_pw_form"):
                rst_user = st.text_input("Registered Username").strip().lower()
                rst_phone = st.text_input("Registered Phone Number").strip()
                rst_village = st.text_input("Registered Village / Ward").strip().lower()
                new_pw1 = st.text_input("New Strong Password (min 8 chars, Uppercase, Lowercase & Number)", type="password")
                new_pw2 = st.text_input("Confirm New Password", type="password")

                if st.form_submit_button("🔄 Reset My Password"):
                    valid_npw, npw_msg = is_strong_password(new_pw1)
                    match_idx = df[
                        (df["username"] == rst_user) &
                        (df["phone"] == rst_phone) &
                        (df["village"].astype(str).str.strip().str.lower() == rst_village)
                    ].index
                    if match_idx.empty:
                        st.error("❌ Verification failed: Username, Phone Number, and Village do not match.")
                    elif not valid_npw:
                        st.error(f"Weak Password: {npw_msg}")
                    elif new_pw1 != new_pw2:
                        st.error("❌ Your two new passwords do not match.")
                    else:
                        df.loc[match_idx, "password_hash"] = hash_password(new_pw1)

