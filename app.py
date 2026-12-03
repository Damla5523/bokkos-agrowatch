import streamlit as st
import gspread

def get_gsheet_ws():
    creds = dict(st.secrets["connections"]["gsheets"])
    sheet_url = creds.pop("spreadsheet")
    gc = gspread.service_account_from_dict(creds)
    return gc.open_by_url(sheet_url).worksheet("farms")

def load_farms():
    try:
        ws = get_gsheet_ws()
        rows = ws.get_all_records()
        if rows:
            return pd.DataFrame(rows).astype(str)
    except Exception:
        pass
    return pd.read_csv("farms.csv", dtype={"username": str, "phone": str, "password_hash": str})

def save_farms(data):
    data.to_csv("farms.csv", index=False)
    try:
        ws = get_gsheet_ws()
        ws.clear()
        clean_df = data.fillna("").astype(str)
        ws.update([clean_df.columns.tolist()] + clean_df.values.tolist())
    except Exception:
        pass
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

from PIL import Image
import numpy as np

def analyze_cow_coat(pil_img):
    img = pil_img.convert("RGB").resize((120, 120))
    arr = np.array(img, dtype=float)
    # Focus on center crop where the animal body sits
    crop = arr[25:95, 20:100].reshape(-1, 3)
    r, g, b = crop[:, 0], crop[:, 1], crop[:, 2]
    brightness = (r + g + b) / 3.0
    white_pct = int(np.mean(brightness > 175) * 100)
    black_pct = int(np.mean(brightness < 70) * 100)
    red_brown_pct = int(np.mean((brightness >= 70) & (brightness <= 175) & (r > b + 18)) * 100)
    other_pct = max(0, 100 - white_pct - black_pct - red_brown_pct)
    dominant = max(
        [("White Fulani Coat", white_pct), ("Red/Brown Bororo Coat", red_brown_pct), ("Black/Dark Coat", black_pct), ("Grey/Mixed Coat", other_pct)],
        key=lambda x: x[1]
    )[0]
    sig = f"{dominant} | White:{white_pct}% Red/Brown:{red_brown_pct}% Dark:{black_pct}%"
    return sig

def point_in_polygon(lat, lon, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        yi, xi = float(poly[i][0]), float(poly[i][1])
        yj, xj = float(poly[j][0]), float(poly[j][1])
        if ((xi > lon) != (xj > lon)) and (lat < (yj - yi) * (lon - xi) / (xj - xi + 1e-12) + yi):
            inside = not inside
        j = i
    return inside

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
                    save_farms(df)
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


    st.divider()
    st.subheader("🐄 Mixed-Herd Forensics & Color-Coded Geofence Tracker")
    st.caption("Permanent color IDs, GPS polygon breach matching, exit-trail split tracking, and biometric muzzle/dung evidence so offending herds remain unmistakable even after mixing.")

    HERD_PALETTE = ["#FF00FF", "#00FFFF", "#FF8800", "#FFFF00", "#9D00FF", "#FF1493", "#00FF7F", "#1E90FF"]

    if os.path.exists("herds.csv"):
        herds_df = pd.read_csv("herds.csv", dtype=str).fillna("")
    else:
        herds_df = pd.DataFrame([{
            "herd_id": "HERD-01",
            "herder_name": "Musa Abdullahi",
            "phone": "08051112233",
            "collar_id": "COL-101",
            "color_hex": "#FF00FF",
            "camp_lat": "9.3150",
            "camp_lon": "8.9950",
            "coat_brand_id": "70% White Fulani / Red Bororo mix; double left ear notch; hip brand M-7",
            "forensic_notes": "Baseline registered herd in Bokkos Ward"
        }])
        herds_df.to_csv("herds.csv", index=False)

    if os.path.exists("herd_pings.csv"):
        pings_df = pd.read_csv("herd_pings.csv", dtype=str).fillna("")
    else:
        pings_df = pd.DataFrame(columns=[
            "ping_id", "timestamp", "herd_id", "herder_name", "color_hex",
            "lat", "lon", "breached_farm_id", "breached_owner", "forensic_evidence"
        ])
        pings_df.to_csv("herd_pings.csv", index=False)

    if os.path.exists("trails.csv"):
        trails_df = pd.read_csv("trails.csv", dtype=str).fillna("")
    else:
        trails_df = pd.DataFrame(columns=[
            "trail_id", "timestamp", "herd_id", "color_hex", "farm_id",
            "farm_lat", "farm_lon", "split_lat", "split_lon", "camp_lat", "camp_lon", "notes"
        ])
        trails_df.to_csv("trails.csv", index=False)

    h_tab1, h_tab2, h_tab3, h_tab4 = st.tabs([
        "🎨 1. Herd Color & Biometric IDs",
        "📍 2. Geofence Breach & Forensics",
        "🛰️ 3. Exit-Trail Split Tracker",
        "🚨 4. Master Breach Audit Log"
    ])

    with h_tab1:
        st.write("**Color-Coded Herd Registry (Permanent Visual & Biometric Fingerprints):**")
        st.dataframe(herds_df)

        with st.expander("➕ Register New Herd & Assign Permanent Color ID"):
            next_hid = f"HERD-{len(herds_df)+1:02d}"
            default_col = HERD_PALETTE[len(herds_df) % len(HERD_PALETTE)]
            with st.form("register_herd_form"):
                st.info(f"🆔 Assigned Herd ID: **{next_hid}**")
                h_owner = st.text_input("Herder / Ardo Full Name *")
                h_phone = st.text_input("Herder Phone Number *")
                h_collar = st.text_input("GPS Collar / Tag ID (or 'Uncollared')", value=f"COL-{100+len(herds_df)+1}")
                h_color = st.color_picker("Assign Permanent Tracking Color *", value=default_col)
                h_clat = st.text_input("Night Camp Latitude *", value="9.3150")
                h_clon = st.text_input("Night Camp Longitude *", value="8.9950")
                h_marks = st.text_input("Coat Ratio, Horn Shape, Ear Notch & Brand Mark *", placeholder="e.g., White Fulani, lyre horns, left ear V-cut, hip brand K2")
                h_notes = st.text_input("Muzzle Nose-Print / Baseline Notes", value="Verified herd profile")

                if st.form_submit_button("✅ Save Herd & Lock Color ID"):
                    if not h_owner.strip() or not h_marks.strip():
                        st.error("Enter Herder Name and Physical/Brand Identifiers.")
                    else:
                        new_h = pd.DataFrame([{
                            "herd_id": next_hid,
                            "herder_name": h_owner.strip(),
                            "phone": h_phone.strip(),
                            "collar_id": h_collar.strip(),
                            "color_hex": h_color,
                            "camp_lat": h_clat.strip(),
                            "camp_lon": h_clon.strip(),
                            "coat_brand_id": h_marks.strip(),
                            "forensic_notes": h_notes.strip()
                        }])
                        herds_df = pd.concat([herds_df, new_h], ignore_index=True)
                        herds_df.to_csv("herds.csv", index=False)
                        st.success(f"🎉 {next_hid} ({h_owner}) registered with permanent color {h_color}!")
                        st.rerun()

    with h_tab2:
        st.write("**Automatic Point-in-Polygon Geofence Check & Physical Forensics:**")
        herd_choices = {f"{r['herd_id']} — {r['herder_name']} ({r['collar_id']})": r for _, r in herds_df.iterrows()}
        with st.form("log_ping_form"):
            sel_label = st.selectbox("Select Herd / Collar:", list(herd_choices.keys()))
            p_lat = st.number_input("Observed / Collar Latitude", value=9.302500, format="%.6f")
            p_lon = st.number_input("Observed / Collar Longitude", value=8.983500, format="%.6f")
            p_time = st.text_input("Timestamp of Intrusion / Ping", value=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            p_evidence = st.multiselect(
                "Forensic & Biometric Evidence Collected:",
                [
                    "GPS Collar Inside Farm Polygon",
                    "Fresh Potato/Maize Crop Residue in Dung",
                    "Hoof Soil/Mud Transfer Match",
                    "Exit Trail Split-Point Traced",
                    "Cattle Muzzle Nose-Print Photo Matched",
                    "Brand / Ear-Notch Sighted at Camp"
                ],
                default=["GPS Collar Inside Farm Polygon"]
            )
            if st.form_submit_button("🔍 Run Geofence Check & Record"):
                h_row = herd_choices[sel_label]
                breached_id = "NONE"
                breached_owner = "Outside Registered Farms"
                for _, f_row in df.iterrows():
                    f_poly = get_poly_coords(f_row)
                    if point_in_polygon(p_lat, p_lon, f_poly):
                        breached_id = str(f_row["farm_id"])
                        breached_owner = str(f_row["owner"])
                        break

                new_ping = pd.DataFrame([{
                    "ping_id": f"PING-{len(pings_df)+1:03d}",
                    "timestamp": p_time.strip(),
                    "herd_id": h_row["herd_id"],
                    "herder_name": h_row["herder_name"],
                    "color_hex": h_row["color_hex"],
                    "lat": f"{p_lat:.6f}",
                    "lon": f"{p_lon:.6f}",
                    "breached_farm_id": breached_id,
                    "breached_owner": breached_owner,
                    "forensic_evidence": "; ".join(p_evidence)
                }])
                pings_df = pd.concat([pings_df, new_ping], ignore_index=True)
                pings_df.to_csv("herd_pings.csv", index=False)

                if breached_id != "NONE":
                    st.error(f"🚨 GEOFENCE BREACH CONFIRMED! {h_row['herd_id']} ({h_row['herder_name']}) entered Farm **{breached_id}** ({breached_owner}) at {p_time} — permanently color-tagged {h_row['color_hex']} even after mixing with other herds!")
                else:
                    st.info(f"✅ Coordinate logged for {h_row['herd_id']} (outside farm polygons).")

        with st.expander("📸 Upload Muzzle Nose-Print / Dung Crop-Residue / Hoof Evidence Photo"):
            ev_herd = st.selectbox("Link Photo to Herd:", list(herd_choices.keys()), key="ev_herd_sel")
            ev_photo = st.file_uploader("Upload or Capture Forensic Photo", type=["jpg", "jpeg", "png"])
            if ev_photo and st.button("💾 Save Forensic Photo"):
                os.makedirs("forensics", exist_ok=True)
                hid_clean = herd_choices[ev_herd]["herd_id"]
                fpath = f"forensics/{hid_clean}_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg"
                with open(fpath, "wb") as out_f:
                    out_f.write(ev_photo.getbuffer())
                st.success(f"Forensic photo saved & permanently indexed under {hid_clean}!")

    with h_tab3:
        st.write("**Satellite NDVI / Hoof Exit-Trail & Split-Point Tracker (Isolates Offending Herd Before Merge):**")
        st.dataframe(trails_df)
        with st.expander("➕ Log Exit Trail & Split Junction"):
            with st.form("log_trail_form"):
                t_herd_lbl = st.selectbox("Offending Herd:", list(herd_choices.keys()), key="t_herd_sel")
                t_farm_id = st.selectbox("Damaged Farm ID:", df["farm_id"].tolist())
                t_flat = st.number_input("Farm Exit Latitude", value=9.302500, format="%.6f")
                t_flon = st.number_input("Farm Exit Longitude", value=8.983500, format="%.6f")
                t_slat = st.number_input("Split-Point Junction Latitude (Where Herd Joined Main Track)", value=9.308000, format="%.6f")

    for _, pg in pings_df.iterrows():
        try:
            b_tag = f"🚨 BREACH: {pg['breached_farm_id']} ({pg['breached_owner']})" if pg["breached_farm_id"] != "NONE" else "Transit Ping"
            folium.CircleMarker(
                location=[float(pg["lat"]), float(pg["lon"])],
                radius=11 if pg["breached_farm_id"] != "NONE" else 6,
                color="#FFFFFF",
                weight=2,
                fill=True,
                fill_color=pg["color_hex"],
                fill_opacity=1.0,
                popup=f"{b_tag} | {pg['herd_id']} ({pg['herder_name']}) @ {pg['timestamp']}"
            ).add_to(ctrl_map)
        except Exception:
            pass


    st.divider()
    st.subheader("🎯 Active Cow-Pursuit & Coat-Color Auto-Marking System")
    st.caption("Automatically extracts intruding cow coat color from farm camera/drone photos, assigns a persistent Digital Pursuit Mark, and tracks every movement until security intercepts the animal.")

    if os.path.exists("pursuits.csv"):
        pursuits_df = pd.read_csv("pursuits.csv", dtype=str).fillna("")
    else:
        pursuits_df = pd.DataFrame(columns=[
            "mark_id", "status", "color_hex", "farm_id", "coat_signature",
            "entry_time", "entry_lat", "entry_lon", "last_seen_time",
            "last_lat", "last_lon", "trail_json", "security_notes"
        ])
        pursuits_df.to_csv("pursuits.csv", index=False)

    p_tab1, p_tab2 = st.tabs(["📸 1. Auto-Mark Intruding Cow (Coat Color AI)", "🚓 2. Live Pursuit & Security Interception"])

    with p_tab1:
        st.write("**Detect & Assign Persistent Tracking Mark When Cow Enters Farm:**")
        cow_img_file = st.file_uploader("Upload Farm Camera / Drone Intrusion Photo *", type=["jpg", "jpeg", "png"], key="pursuit_img")
        detected_coat = "Red/Brown Bororo Coat | White:18% Red/Brown:64% Dark:18%"
        if cow_img_file:
            pil_c = Image.open(cow_img_file)
            st.image(pil_c, caption="Intruding Animal Frame", width=260)
            detected_coat = analyze_cow_coat(pil_c)
            st.success(f"🧬 Auto-Detected Coat Color Profile: **{detected_coat}**")

        with st.form("create_pursuit_mark_form"):
            m_farm = st.selectbox("Breached Farm ID:", df["farm_id"].tolist(), key="m_farm_sel")
            m_coat = st.text_input("Extracted Coat Color & Body Mark Signature:", value=detected_coat)
            m_color = st.color_picker("Assign Pursuit Tracking Beacon Color:", value="#FF0055")
            m_lat = st.number_input("Farm Entry Latitude:", value=9.302500, format="%.6f", key="m_lat_in")
            m_lon = st.number_input("Farm Entry Longitude:", value=8.983500, format="%.6f", key="m_lon_in")
            if st.form_submit_button("🎯 Lock Digital Mark & Start Security Pursuit"):
                mark_id = f"MARK-{len(pursuits_df)+1:03d}"
                now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                init_trail = json.dumps([[round(m_lat, 6), round(m_lon, 6)]])
                new_p = pd.DataFrame([{
                    "mark_id": mark_id,
                    "status": "ACTIVE PURSUIT",
                    "color_hex": m_color,
                    "farm_id": m_farm,
                    "coat_signature": m_coat.strip(),
                    "entry_time": now_str,
                    "entry_lat": f"{m_lat:.6f}",
                    "entry_lon": f"{m_lon:.6f}",
                    "last_seen_time": now_str,
                    "last_lat": f"{m_lat:.6f}",
                    "last_lon": f"{m_lon:.6f}",
                    "trail_json": init_trail,
                    "security_notes": "Intrusion detected; pursuit beacon active"
                }])
                pursuits_df = pd.concat([pursuits_df, new_p], ignore_index=True)
                pursuits_df.to_csv("pursuits.csv", index=False)
                st.error(f"🚨 **{mark_id}** LOCKED ON ANIMAL ({m_coat}) — Tracking active until security reaches the cow!")
                st.rerun()

    with p_tab2:
        active_p = pursuits_df[pursuits_df["status"] == "ACTIVE PURSUIT"]
        if active_p.empty:
            st.success("✅ No active cow pursuits right now. All marked intruders have been intercepted.")
        else:
            st.error(f"🚨 {len(active_p)} Active Marked Cow(s) Being Tracked:")
            st.dataframe(active_p[["mark_id", "farm_id", "color_hex", "coat_signature", "last_seen_time", "last_lat", "last_lon", "security_notes"]])

            with st.form("update_pursuit_form"):
                sel_mark = st.selectbox("Select Marked Cow to Update / Intercept:", active_p["mark_id"].tolist())
                upd_lat = st.number_input("New Sighting / Drone / Camera Latitude:", value=9.307500, format="%.6f", key="upd_lat")
                upd_lon = st.number_input("New Sighting / Drone / Camera Longitude:", value=8.988500, format="%.6f", key="upd_lon")
                upd_action = st.radio("Pursuit Status:", ["📡 Update Live Location (Still Moving)", "✅ Intercepted & Recovered by Security"], horizontal=True)
                upd_note = st.text_input("Ranger / Security Team Update:", value="Spotted moving along stream corridor; patrol closing in")

                if st.form_submit_button("🚓 Update Pursuit Track"):
                    idx_p = pursuits_df[pursuits_df["mark_id"] == sel_mark].index[0]
                    old_trail = json.loads(pursuits_df.at[idx_p, "trail_json"])
                    old_trail.append([round(upd_lat, 6), round(upd_lon, 6)])
                    pursuits_df.at[idx_p, "trail_json"] = json.dumps(old_trail)
                    pursuits_df.at[idx_p, "last_lat"] = f"{upd_lat:.6f}"
                    pursuits_df.at[idx_p, "last_lon"] = f"{upd_lon:.6f}"
                    pursuits_df.at[idx_p, "last_seen_time"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    pursuits_df.at[idx_p, "security_notes"] = upd_note.strip()
                    if "Intercepted" in upd_action:
                        pursuits_df.at[idx_p, "status"] = "INTERCEPTED"
                    pursuits_df.to_csv("pursuits.csv", index=False)
                    st.success(f"Updated **{sel_mark}**!")
                    st.rerun()

    # Plot active & intercepted pursuit tracks on Control Room satellite map
    for _, pr in pursuits_df.iterrows():
        try:
            t_pts = json.loads(pr["trail_json"])
            p_col = pr["color_hex"]
            if len(t_pts) >= 2:
                folium.PolyLine(
                    t_pts,
                    color=p_col,
                    weight=6,
                    popup=f"🎯 {pr['mark_id']} ({pr['status']}) — {pr['coat_signature']}"
                ).add_to(ctrl_map)
            folium.CircleMarker(
                location=[float(pr["last_lat"]), float(pr["last_lon"])],
                radius=12,
                color="#000000",
                weight=3,
                fill=True,
                fill_color=p_col,
                fill_opacity=1.0,
                popup=f"🎯 {pr['mark_id']} [{pr['status']}] | {pr['coat_signature']} | {pr['security_notes']}"
            ).add_to(ctrl_map)
        except Exception:
            pass
    st.divider()
    st.subheader("📸 Field & Livestock Photo Evidence Gallery")
    st.caption("All geo-tagged intrusion photos submitted by farmers and forensic photos saved by rangers.")

    import glob
    ev_files = sorted(glob.glob("evidence/*.jpg") + glob.glob("forensics/*.jpg"), reverse=True)
    if not ev_files:
        st.info("No photos submitted yet. When a farmer snaps an evidence photo from their dashboard, it appears right here.")
    else:
        cols = st.columns(2)
        for idx_img, img_path in enumerate(ev_files):
            fname = os.path.basename(img_path)
            farm_tag = fname.split("_")[0]
            with cols[idx_img % 2]:
                st.image(img_path, caption=f"Farm/Herd: {farm_tag} | File: {fname}", use_container_width=True)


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
                        save_farms(df)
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
                    save_farms(df)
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
