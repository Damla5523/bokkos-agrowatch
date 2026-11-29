import requests
import pandas as pd
import rasterio
from pyproj import Transformer
import datetime

# 1. Load your registered Bokkos farms
df = pd.read_csv("farms.csv")
df.columns = df.columns.str.strip().str.lower()

# 2. Find the latest low-cloud Sentinel-2 satellite pass over Bokkos
stac_url = "https://earth-search.aws.element84.com/v1/search"
end_date = datetime.date.today()
start_date = end_date - datetime.timedelta(days=60)

payload = {
    "collections": ["sentinel-2-l2a"],
    "bbox": [8.97, 9.28, 9.01, 9.32],
    "datetime": f"{start_date}T00:00:00Z/{end_date}T23:59:59Z",
    "query": {"eo:cloud_cover": {"lt": 20}},
    "limit": 1
}

print("Fetching latest clear Sentinel-2 satellite imagery over Bokkos...")
res = requests.post(stac_url, json=payload, timeout=20).json()
item = res["features"][0]
pass_date = item["properties"]["datetime"][:10]
red_url = item["assets"]["red"]["href"]
nir_url = item["assets"]["nir"]["href"]
print(f"Using Satellite Pass: {pass_date}\n")

# 3. Read Red & Near-Infrared pixels at the center of each farmer's plot
with rasterio.open(red_url) as red_src, rasterio.open(nir_url) as nir_src:
    transformer = Transformer.from_crs("EPSG:4326", red_src.crs, always_xy=True)

    for idx, row in df.iterrows():
        center_lat = (row["c1_lat"] + row["c3_lat"]) / 2
        center_lon = (row["c1_lon"] + row["c3_lon"]) / 2
        x, y = transformer.transform(center_lon, center_lat)

        red_val = list(red_src.sample([(x, y)]))[0][0]
        nir_val = list(nir_src.sample([(x, y)]))[0][0]

        # Calculate NDVI = (NIR - Red) / (NIR + Red)
        ndvi = (float(nir_val) - float(red_val)) / (float(nir_val) + float(red_val) + 1e-6)

        if ndvi < 0.35:
            df.at[idx, "status"] = "red"
            df.at[idx, "incident_info"] = f"ALERT: Low Crop Health (NDVI: {ndvi:.2f}) on {pass_date}"
        else:
            df.at[idx, "status"] = "green"
            df.at[idx, "incident_info"] = f"Healthy Crops (NDVI: {ndvi:.2f}) on {pass_date}"

        print(f"{row['farm_id']} ({row['owner']}): NDVI = {ndvi:.2f} -> Status set to {df.at[idx, 'status'].upper()}")

# 4. Save updated scores back to farms.csv
df.to_csv("farms.csv", index=False)
print("\nfarms.csv updated with real satellite NDVI scores!")

