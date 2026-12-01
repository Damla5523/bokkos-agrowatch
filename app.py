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

st.set_page_config(
    page_title="Bokkos Agro-Watch",
    page_icon="🌾",
    layout="centered"
)

ADMIN_PASSCODE = str(st.secrets.get("ADMIN_PASSCODE", "")).strip()
ESRI_TILES = (
    "https://arcgisonline.com"
    "World_Imagery/MapServer/tile/{z}/{y}/{x}"
)

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.strip().encode("utf-8")).hexdigest()

def is_strong_password(pw: str):
    if len(pw) < 8:
        return False, "Minimum 8 characters required."
    if not re.search(r"[A-Z]", pw):
        return False, "Include at least 1 uppercase letter (A-Z)."
    if not re.search(r"[a-z]", pw):
        return False, "Include at least 1 lowercase letter (a-z)."
    if not re.search(r"[0-9]", pw):
        return False, "Include at least 1 number (0-9)."
    return True, ""

def get_poly_coords(row):
    raw_poly = str(row.get("polygon_json", "")).strip()
    if raw_poly and raw_poly.lower() != "nan":
        return json.loads(raw_poly)
    return [
        [float(row["c1_lat"]), float(row["c1_lon"])],
        [float(row["c2_lat"]), float(row["c2_lon"])],
        [float(row["c3_lat"]), float(row["c3_lon"])],
        [float(row["c4_lat"]), float(row["c4_lon"])]
    ]

if "auth_role" not in st.session_state:
    st.session_state.auth_role = None
if "farmer_login_id" not in st.session_state:
    st.session_state.farmer_login_id = ""
if "walked_points" not in st.session_state:
    st.session_state.walked_points = []

df = pd.read_csv(
    "farms.csv",
    dtype={"username": str, "phone": str, "password_hash": str}
)
df.columns = df.columns.str.strip().str.lower()
for col, default in [
    ("username", ""),
    ("phone", ""),
    ("password_hash", "Bokkos@2026")
]:
    if col not in df.columns:
        df[col] = default

df["username"] = df["username"].fillna("").str.strip().str.lower()
df["phone"] = df["phone"].fillna("").str.strip()
df["password_hash"] = df["password_hash"].fillna("").str.strip().apply(
    lambda x: x if len(x) == 64 else hash_password(x)
)

st.title("🌾 Bokkos Agro-Watch")
st.caption("Overhead Satellite & GIS Farm Protection System")

# =========================================================
# SCREEN 1: DEDICATED FARMER DASHBOARD
# =========================================================
if st.session_state.auth_role == "farmer":
    lid = st.session_state.farmer_login_id
    user_match = df[(df["username"] == lid) | (df["phone"] == lid)]
    if user_match.empty:
        st.session_state.auth_role = None
        st.rerun()

    first_row = user_match.iloc[0]
    col1, col2 = st.columns([3, 1])
    col1.subheader(f"🏡 Welcome, {first_row['owner']}")
    if col2.button("🚪 Sign Out"):
        st.session_state.auth_role = None
        st.session_state.farmer_login_id = ""
        st.rerun()

    if len(user_match) > 1:
        fid_list = user_match["farm_id"].tolist()
        chosen = st.selectbox("Select Farm Plot:", fid_list)
        farm = user_match[user_match["farm_id"] == chosen].iloc[0]
    else:
        farm = first_row

    fid = farm["farm_id"]
    st.write(
        f"**Farm ID:** {fid} | **Village:** {farm['village']} | "
        f"**Crop:** {farm['crop']} | **Phone:** {farm['phone']}"
    )

    if str(farm["status"]).lower() == "green":
        st.success(f"✅ ALL CLEAR — Crops Healthy\n\n{farm['incident_info']}")
    else:
        st.error(f"🚨 SATELLITE ALERT — Crop Drop\n\n{farm['incident_info']}")

    coords = get_poly_coords(farm)
    c_lat = sum(pt[0] for pt in coords) / len(coords)
    c_lon = sum(pt[1] for pt in coords) / len(coords)

    m = folium.Map(
        location=[c_lat, c_lon],
        zoom_start=16,
        tiles=ESRI_TILES,
        attr="Esri Satellite"
    )
    folium.Polygon(
        locations=coords,
        color=farm["status"],
        fill=True,
        fill_opacity=0.45
    ).add_to(m)
    st.components.v1.html(m._repr_html_(), height=350)

    if st.button("🚨 Report Intrusion & Request Control Room Dispatch"):
        now_t = datetime.datetime.now().strftime("%H:%M:%S")
        st.warning(
            f"Priority dispatch alert sent for {fid} "
            f"({farm['owner']} - {farm['phone']}) at {now_t}!"
        )

    with st.expander("📸 Attach Field / Livestock Photo Evidence"):
        photo = st.camera_input("Snap geo-tagged evidence photo")
        if photo:
            os.makedirs("evidence", exist_ok=True)
            ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
            img_path = f"evidence/{fid}_{ts}.jpg"
            with open(img_path, "wb") as f:
                f.write(photo.getbuffer())
            st.success(f"Evidence saved & linked to {fid}!")

# =========================================================
# SCREEN 2: DEDICATED OWNER CONTROL ROOM DASHBOARD
# =========================================================

    with st.expander("➕ Register Another Farm Plot Under My Account"):
        st.caption("Walk around your additional farm plot and capture at least 3 GPS boundary points.")
        gps_add = st.toggle("📡 Turn On Live GPS for New Plot", value=False, key="gps_add_plot")
        if gps_add:
            loc2 = get_geolocation()
            if loc2 and "coords" in loc2:
                clat2 = loc2["coords"]["latitude"]
                clon2 = loc2["coords"]["longitude"]
                acc2 = loc2["coords"].get("accuracy", 0)
                st.info(f"Live GPS: **{clat2:.6f}, {clon2:.6f}** (±{acc2:.0f}m)")
                if st.button("📍 Capture Point for New Plot", key="cap_add_pt"):
                    st.session_state.walked_points.append([clat2, clon2])
                    st.success(f"Point #{len(st.session_state.walked_points)} saved!")
            else:
                st.warning("Allow Location Access in your phone browser.")

        b1, b2 = st.columns(2)
        if b1.button("↩️ Undo Point", key="undo_add_pt") and st.session_state.walked_points:
            st.session_state.walked_points.pop()
        if b2.button("🗑️ Clear Points", key="clr_add_pt"):
            st.session_state.walked_points = []

        new_pts = st.session_state.walked_points
        st.write(f"**New Plot Points ({len(new_pts)}):** {new_pts}")

        next_id = f"BOK-{len(df)+1:03d}"
        with st.form("add_extra_farm_form"):
            st.info(f"🆔 New Farm ID: **{next_id}** (Linked to {first_row['owner']})")
            new_vil = st.text_input("Village / Ward for This Plot *", value=str(first_row["village"]))
            new_crop = st.selectbox("Primary Crop for This Plot", ["Irish Potatoes", "Maize", "Millet", "Vegetables", "Other"], key="crop_add_plot")
            if st.form_submit_button("✅ Save Additional Farm Plot"):
                if len(new_pts) < 3:
                    st.error("Capture at least 3 GPS points around this farm plot first.")
                elif not new_vil.strip():
                    st.error("Enter the Village / Ward for this plot.")
                else:
                    p0, p1, p2, plast = new_pts[0], new_pts[1], new_pts[2], new_pts[-1]
                    extra_row = pd.DataFrame([{
                        "farm_id": next_id,
                        "owner": first_row["owner"],
                        "village": new_vil.strip(),
                        "crop": new_crop,
                        "status": "green",
                        "incident_info": f"Additional Plot ({len(new_pts)} pts)",
                        "c1_lat": p0[0], "c1_lon": p0[1],
                        "c2_lat": p1[0], "c2_lon": p1[1],
                        "c3_lat": p2[0], "c3_lon": p2[1],
                        "c4_lat": plast[0], "c4_lon": plast[1],
                        "username": first_row["username"],
                        "phone": first_row["phone"],
                        "password_hash": first_row["password_hash"],
                        "polygon_json": json.dumps(new_pts)
                    }])
                    df = pd.concat([df, extra_row], ignore_index=True)
                    df.to_csv("farms.csv", index=False)
                    st.session_state.walked_points = []
                    st.success(f"🎉 Farm {next_id} added to your account!")
                    st.rerun()

elif st.session_state.auth_role == "admin":
    col1, col2 = st.columns([3, 1])
    col1.subheader("🛡️ Master Control Room Dashboard")
    if col2.button("🚪 Sign Out"):
        st.session_state.auth_role = None
        st.rerun()

    st.success("All Registered Farms & Confidential Night-Camp Corridors")
    cols_show = [
        "farm_id", "owner", "username", "phone",
        "village", "crop", "status", "incident_info"
    ]
    st.dataframe(df[cols_show])

    ctrl_map = folium.Map(
        location=[9.302, 8.983],
        zoom_start=14,
        tiles=ESRI_TILES,
        attr="Esri Satellite"
    )
    for _, r in df.iterrows():
        poly_coords = get_poly_coords(r)
        p_color = "red" if str(r["status"]).lower() == "red" else "lime"
        popup_txt = (
            f"{r['farm_id']} | {r['owner']} ({r['phone']}) - "
            f"{r['crop']} [{str(r['status']).upper()}]"
        )
        folium.Polygon(
            locations=poly_coords,
            color=p_color,
            fill=True,
            fill_opacity=0.45,
            popup=popup_txt
        ).add_to(ctrl_map)

    if os.path.exists("camps.csv"):
        camps = pd.read_csv("camps.csv")
        st.write("**Traced Night-Camp Corridors (Confidential):**")
        st.dataframe(camps)
        for _, camp in camps.iterrows():
            line_pts = [
                [camp["farm_lat"], camp["farm_lon"]],
                [camp["camp_lat"], camp["camp_lon"]]
            ]
            folium.PolyLine(
                line_pts,
                color="orange",
                weight=4,
                dash_array="8"
            ).add_to(ctrl_map)
            folium.Marker(
                [camp["camp_lat"], camp["camp_lon"]],
                popup=f"Traced Night Camp ({camp['distance_km']} km)",
                icon=folium.Icon(color="blue", icon="home")
            ).add_to(ctrl_map)

    st.components.v1.html(ctrl_map._repr_html_(), height=400)

# =========================================================
# SCREEN 3: PUBLIC LANDING PAGE
# =========================================================
else:
    mode = st.radio(
        "Select Portal:",
        ["🏡 Farmer Sign In", "➕ New Farmer Sign-Up", "🛡️ Control Room"],
        horizontal=True
    )

    if "Sign In" in mode:
        st.subheader("Farmer Portal — Sign In")
        with st.form("farmer_login_form"):
            login_id = st.text_input(
                "Username or Phone Number",
                placeholder="e.g., markus or 08031111111"
            ).strip().lower()
            login_pw = st.text_input("Password", type="password")
            if st.form_submit_button("🔓 Sign In to My Farm"):
                match = df[
                    (df["username"] == login_id) | (df["phone"] == login_id)
                ]
                if match.empty:
                    st.error("❌ Account not found.")
                elif hash_password(login_pw) != match.iloc[0]["password_hash"]:
                    st.error("❌ Incorrect password.")
                else:
                    st.session_state.auth_role = "farmer"
                    st.session_state.farmer_login_id = login_id
                    st.rerun()


        with st.expander("🔑 Forgot Password? Reset Here"):
            with st.form("reset_pw_form"):
                r_user = st.text_input("Registered Username").strip().lower()
                r_phone = st.text_input("Registered Phone Number").strip()
                r_vil = st.text_input("Registered Village / Ward").strip().lower()
                npw1 = st.text_input("New Strong Password (8+ chars, A-Z, a-z, 0-9)", type="password")
                npw2 = st.text_input("Confirm New Password", type="password")

                if st.form_submit_button("🔄 Reset My Password"):
                    ok_pw, msg_pw = is_strong_password(npw1)
                    vil_col = df["village"].astype(str).str.strip().str.lower()
                    idx = df[(df["username"] == r_user) & (df["phone"] == r_phone) & (vil_col == r_vil)].index
                    if idx.empty:
                        st.error("❌ Details do not match any registered farm.")
                    elif not ok_pw:
                        st.error(f"Weak Password: {msg_pw}")
                    elif npw1 != npw2:
                        st.error("❌ Passwords do not match.")
                    else:
                        df.loc[idx, "password_hash"] = hash_password(npw1)
                        df.to_csv("farms.csv", index=False)
                        st.success("✅ Password reset! Sign in above.")

    elif "Sign-Up" in mode:
        st.subheader("New Farmer Sign-Up & Walk-Around Mapping")
        gps_on = st.toggle("📡 Turn On Live Phone GPS", value=False)
        if gps_on:
            loc = get_geolocation()
            if loc and "coords" in loc:
                clat = loc["coords"]["latitude"]
                clon = loc["coords"]["longitude"]
                acc = loc["coords"].get("accuracy", 0)
                st.info(f"Live GPS: **{clat:.6f}, {clon:.6f}** (±{acc:.0f}m)")
                if st.button("📍 Capture Current GPS Point"):
                    st.session_state.walked_points.append([clat, clon])
                    st.success(f"Point #{len(st.session_state.walked_points)} saved!")
            else:
                st.warning("Allow Location Access in your phone browser.")

        c1, c2 = st.columns(2)
        if c1.button("↩️ Undo Last Point") and st.session_state.walked_points:
            st.session_state.walked_points.pop()
        if c2.button("🗑️ Clear All Points"):
            st.session_state.walked_points = []

        pts = st.session_state.walked_points
        st.write(f"**Captured Boundary Points ({len(pts)}):** {pts}")

        if len(pts) >= 3:
            mid_lat = sum(p[0] for p in pts) / len(pts)
            mid_lon = sum(p[1] for p in pts) / len(pts)
            pmap = folium.Map(location=[mid_lat, mid_lon], zoom_start=17, tiles=ESRI_TILES, attr="Esri Satellite")
            folium.Polygon(locations=pts, color="lime", fill=True, fill_opacity=0.4).add_to(pmap)
            st.components.v1.html(pmap._repr_html_(), height=250)

        auto_id = f"BOK-{len(df)+1:03d}"
        with st.form("farmer_signup_form"):
            st.info(f"🆔 Assigned Farm ID: **{auto_id}**")
            owner = st.text_input("Full Name *")
            uname = st.text_input("Choose Username *").strip().lower()
            phone = st.text_input("Phone Number *").strip()
            village = st.text_input("Village / Ward *")
            crop = st.selectbox("Primary Crop", ["Irish Potatoes", "Maize", "Millet", "Vegetables", "Other"])
            pw1 = st.text_input("Create Strong Password (8+ chars, A-Z, a-z, 0-9) *", type="password")
            pw2 = st.text_input("Confirm Password *", type="password")

            if st.form_submit_button("✅ Create Account & Open My Farm"):
                ok_pw, msg_pw = is_strong_password(pw1)
                if len(pts) < 3:
                    st.error("Capture at least 3 GPS points around your farm.")
                elif not owner.strip() or not uname or not phone or not village.strip():
                    st.error("Fill in all required fields.")
                elif " " in uname:
                    st.error("Username cannot contain spaces.")
                elif uname in df["username"].values:
                    st.error("Username already taken.")
                elif phone in df["phone"].values:
                    st.error("Phone number already registered.")
                elif not ok_pw:
                    st.error(f"Weak Password: {msg_pw}")
                elif pw1 != pw2:
                    st.error("Passwords do not match.")
                else:
                    p0, p1, p2, plast = pts[0], pts[1], pts[2], pts[-1]
                    new_row = pd.DataFrame([{
                        "farm_id": auto_id, "owner": owner.strip(), "village": village.strip(), "crop": crop,
                        "status": "green", "incident_info": f"Walked Perimeter ({len(pts)} pts)",
                        "c1_lat": p0[0], "c1_lon": p0[1],
                        "c2_lat": p1[0], "c2_lon": p1[1],
                        "c3_lat": p2[0], "c3_lon": p2[1],
                        "c4_lat": plast[0], "c4_lon": plast[1],
                        "username": uname, "phone": phone,
                        "password_hash": hash_password(pw1),
                        "polygon_json": json.dumps(pts)
                    }])
                    df = pd.concat([df, new_row], ignore_index=True)
                    df.to_csv("farms.csv", index=False)
                    st.session_state.walked_points = []
                    st.session_state.auth_role = "farmer"
                    st.session_state.farmer_login_id = uname
                    st.rerun()

    else:
        st.subheader("🛡️ System Owner Control Room")
        with st.form("admin_login_form"):
            admin_in = st.text_input("Private Control Room Password", type="password")
            if st.form_submit_button("🔐 Unlock Control Room"):
                if not ADMIN_PASSCODE:
                    st.error("⚠️ ADMIN_PASSCODE not set in Streamlit Secrets.")
                elif hmac.compare_digest(admin_in, ADMIN_PASSCODE):
                    st.session_state.auth_role = "admin"
                    st.rerun()
                else:
                    st.error("❌ Unauthorized Password.")
