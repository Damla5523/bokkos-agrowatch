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

# Strictly read your private Admin Passcode from Streamlit encrypted Secrets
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

st.title("🌾 Bokkos Agro-Watch")
st.caption("Overhead Satellite & GIS Farm Protection System — Role-Secured Portal")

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

tab1, tab2, tab3 = st.tabs(["🏡 Farmer Login & Status", "➕ Farmer Sign-Up & Map Farm", "🛰️ Control Room Map"])

# --- TAB 1: FARMER PORTAL (LOGIN + FORGOT PASSWORD RESET) ---
with tab1:
    st.subheader("Farmer Portal — Sign In")
    st.caption("Log in with your Username OR Phone Number and your Password.")

    login_id = st.text_input("Username or Phone Number:", placeholder="e.g., markus or 08031111111").strip().lower()
    login_pw = st.text_input("Password:", type="password")

    if not login_id or not login_pw:
        st.info("🔒 Enter your Username or Phone Number and Password to view your farm status. New farmer? Open the '➕ Farmer Sign-Up & Map Farm' tab.")
    else:
        user_match = df[(df["username"] == login_id) | (df["phone"] == login_id)]
        if user_match.empty:
            st.error("❌ No farm account found with that Username or Phone Number.")
        elif hash_password(login_pw) != str(user_match.iloc[0]["password_hash"]).strip():
            st.error("❌ Incorrect password. Use '🔑 Forgot Password?' below if you need to reset it.")
        else:
            st.success(f"🔓 Welcome back, **{user_match.iloc[0]['owner']}**!")
            if len(user_match) > 1:
                chosen_farm_id = st.selectbox("Select Your Farm Plot:", user_match["farm_id"].tolist())
                farm = user_match[user_match["farm_id"] == chosen_farm_id].iloc[0]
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
            st.components.v1.html(m._repr_html_(), height=340)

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

    with st.expander("🔑 Forgot Password? Reset Here"):
        st.caption("Verify your registered Username, Phone Number, and Village/Ward to set a new strong password.")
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
                    st.error("❌ Verification failed: Username, Phone Number, and Village do not match any registered farm.")
                elif not valid_npw:
                    st.error(f"Weak Password: {npw_msg}")
                elif new_pw1 != new_pw2:
                    st.error("❌ Your two new passwords do not match.")
                else:
                    df.loc[match_idx, "password_hash"] = hash_password(new_pw1)
                    df.to_csv("farms.csv", index=False)
                    st.success("✅ Password reset successfully! You can now sign in above with your new password.")

# --- TAB 2: FARMER SIGN-UP (USERNAME, PHONE, STRONG PASSWORD & WALK-AROUND GPS) ---
with tab2:
    st.subheader("New Farmer Account Sign-Up & Farm Mapping")
    st.caption("Step 1: Walk around your farm tapping 'Capture GPS Point' at each turn. Step 2: Create your account with Username, Phone Number & Strong Password.")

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
        st.warning("Allow Location Access in your phone browser to capture GPS points while walking.")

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
            tiles="https://arcgisonline.com{z}/{y}/{x}",
            attr="Esri Satellite"
        )
        folium.Polygon(locations=pts, color="lime", fill=True, fill_opacity=0.4).add_to(preview_map)
        st.components.v1.html(preview_map._repr_html_(), height=260)

    auto_id = f"BOK-{len(df)+1:03d}"
    with st.form("farmer_signup_form"):
        st.info(f"🆔 Assigned Farm ID: **{auto_id}**")
        owner = st.text_input("Full Name *", placeholder="e.g., Maju Damla")
        username_in = st.text_input("Choose a Username *", placeholder="e.g., majudamla (no spaces)").strip().lower()
        phone_in = st.text_input("Phone Number *", placeholder="e.g., 08031234567").strip()
        village = st.text_input("Village / Ward *", placeholder="e.g., Daffo Ward")
        crop = st.selectbox("Primary Crop", ["Irish Potatoes", "Maize", "Millet", "Vegetables", "Other"])
        pw_1 = st.text_input("Create Strong Password (min 8 chars, Uppercase, Lowercase & Number) *", type="password")
        pw_2 = st.text_input("Confirm Password *", type="password")

