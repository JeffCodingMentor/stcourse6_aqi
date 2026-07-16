import os
import glob
import warnings
from datetime import datetime, timezone, timedelta

import pandas as pd
import streamlit as st
import requests
from requests.packages.urllib3.exceptions import InsecureRequestWarning

import pydeck as pdk

st.set_page_config(page_title="台灣即時 AQI 地圖", layout="wide")


API_URL = "https://data.moenv.gov.tw/api/v2/aqx_p_432"
API_KEY = "af57253c-e838-46da-a1f5-12b43afd75f3"

COUNTY_ORDER = [
    "基隆市", "臺北市", "新北市", "桃園市", "新竹縣", "新竹市", "苗栗縣",
    "臺中市", "彰化縣", "南投縣", "雲林縣",
    "嘉義市", "嘉義縣", "臺南市", "高雄市", "屏東縣",
    "宜蘭縣", "花蓮縣", "臺東縣",
    "澎湖縣", "金門縣", "連江縣",
]

REGION_LABELS = {
    "北部": COUNTY_ORDER[:7],
    "中部": COUNTY_ORDER[7:11],
    "南部": COUNTY_ORDER[11:16],
    "東部": COUNTY_ORDER[16:19],
    "離島": COUNTY_ORDER[19:],
}

AQI_COLORS = {
    (0, 50): "#00E400",
    (51, 100): "#FFFF00",
    (101, 150): "#FF7E00",
    (151, 200): "#FF0000",
    (201, 300): "#8F3F97",
    (301, 500): "#7E0023",
}


def aqi_color(v):
    for (lo, hi), c in AQI_COLORS.items():
        if lo <= v <= hi:
            return c
    return "#7E0023"


def fetch_aqi():
    warnings.filterwarnings("ignore", category=InsecureRequestWarning)
    params = {
        "api_key": API_KEY,
        "limit": 1000,
        "sort": "ImportDate desc",
        "format": "json",
    }
    resp = requests.get(API_URL, params=params, timeout=30, verify=False)
    
    if resp.status_code != 200:
        err_msg = ""
        try:
            content_decoded = resp.content.decode("utf-8", errors="ignore")
            if "每日呼叫" in content_decoded and "5000" in content_decoded:
                err_msg = "環境部 API 每日呼叫次數已達上限 (5000次)。請稍後再試，或使用本機快取資料。"
            elif "API KEY 不存在" in content_decoded:
                err_msg = "API KEY 無效或已過期。"
            else:
                err_msg = f"API 伺服器錯誤 (HTTP {resp.status_code}): {content_decoded[:100]}"
        except Exception:
            err_msg = f"HTTP 錯誤碼: {resp.status_code}"
        raise RuntimeError(err_msg)
        
    records = resp.json()

    tz_utc_8 = timezone(timedelta(hours=8))
    timestamp = datetime.now(tz_utc_8).strftime("%Y%m%d_%H%M%S")
    path = os.path.join(os.path.dirname(__file__) or ".", f"aqi_{timestamp}.csv")

    if records and isinstance(records, list):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            import csv
            w = csv.DictWriter(f, fieldnames=records[0].keys())
            w.writeheader()
            w.writerows(records)
    return path


def latest_csv():
    files = sorted(glob.glob(os.path.join(os.path.dirname(__file__) or ".", "aqi_*.csv")))
    return files[-1] if files else None


@st.cache_data
def load_data(path):
    df = pd.read_csv(path)
    for c in ["aqi", "pm2.5", "pm10", "latitude", "longitude"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    cat = pd.CategoricalDtype(categories=COUNTY_ORDER, ordered=True)
    df["county"] = df["county"].astype(cat)
    return df
def show_chat_page():
    st.title("AQI 開發對話記錄")

    txt_path = os.path.join(os.path.dirname(__file__) or ".", "conversation.txt")
    with open(txt_path, "r", encoding="utf-8") as f:
        lines = f.readlines()

    messages = []
    for line in lines:
        line = line.rstrip("\n")
        if line.startswith("H: "):
            messages.append(("human", line[3:].strip()))
        elif line.startswith("M: "):
            messages.append(("ai", line[3:].strip()))
        elif messages:
            prev_role, prev_text = messages.pop()
            messages.append((prev_role, prev_text + "\n" + line.strip()))

    for role, text in messages:
        avatar = "🧑" if role == "human" else "🤖"
        with st.chat_message(role, avatar=avatar):
            st.markdown(text)

    st.info("📎 參考網站\n\nhttps://airtw.moenv.gov.tw/CHT/EnvMonitoring/Central/CentralMonitoring.aspx")
    st.error(
        "使用示範API_KEY有可能會出現「更新失敗: 環境部 API 每日呼叫次數已達上限 (5000次)。請稍後再試，或使用本機快取資料。」錯誤。若要正式使用，需自行申請API_KEY。"
    )


if "csv_path" not in st.session_state:
    # 預設先嘗試抓取最新即時資料
    with st.spinner("正在下載即時 AQI 資料..."):
        try:
            st.session_state.csv_path = fetch_aqi()
        except Exception as e:
            # 抓取失敗時，尋找本機可用的備份 CSV
            fallback = latest_csv()
            if fallback:
                st.session_state.csv_path = fallback
                st.session_state.fallback_warning = f"無法取得即時 API 資料 ({e})，已啟用本機備份資料。"
            else:
                st.error(f"下載初始資料失敗且無本機備份：{e}")


# 1. 頂部導覽列
active_tab = st.radio(
    "導覽",
    ["🗺️ 台灣即時 AQI 地圖", "💬 開發紀錄"],
    horizontal=True,
    label_visibility="collapsed"
)

st.divider()

# 2. 根據選中頁籤渲染不同畫面
if active_tab == "🗺️ 台灣即時 AQI 地圖":
    st.title("台灣空氣品質指標 (AQI) 即時地圖")

    if "fallback_warning" in st.session_state:
        st.warning(st.session_state.fallback_warning)

    with st.sidebar:
        st.markdown("### 資料更新")
        if st.button("重新擷取最新 AQI 資料", use_container_width=True):
            with st.spinner("正在下載最新資料..."):
                try:
                    path = fetch_aqi()
                    st.session_state.csv_path = path
                    if "fallback_warning" in st.session_state:
                        del st.session_state.fallback_warning
                    st.cache_data.clear()
                    st.rerun()
                except Exception as e:
                    st.error(f"更新失敗: {e}")

        if st.session_state.csv_path:
            st.caption(f"最後更新: {os.path.basename(st.session_state.csv_path)}")
        st.divider()

        selected_counties = []
        for region, counties in REGION_LABELS.items():
            sel = st.multiselect(region, counties, default=counties, key=region)
            selected_counties.extend(sel)

    if not st.session_state.csv_path or not os.path.exists(st.session_state.csv_path):
        st.warning("尚無 AQI 資料，請點擊側邊欄「重新擷取最新 AQI 資料」按鈕下載。")
        st.stop()

    df = load_data(st.session_state.csv_path)
    filtered = df[df["county"].isin(selected_counties)].copy()
    filtered["color"] = filtered["aqi"].apply(aqi_color)

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("測站總數", len(filtered))
    col2.metric("平均 AQI", f"{filtered['aqi'].mean():.0f}")
    col3.metric("PM2.5 平均", f"{filtered['pm2.5'].mean():.1f} µg/m³")
    col4.metric("良好比例", f"{(filtered['aqi'] <= 50).mean() * 100:.0f}%")

    view_state = pdk.ViewState(latitude=23.8, longitude=121.0, zoom=7, pitch=0)

    filtered["r"] = filtered["color"].apply(lambda x: int(x[1:3], 16))
    filtered["g"] = filtered["color"].apply(lambda x: int(x[3:5], 16))
    filtered["b"] = filtered["color"].apply(lambda x: int(x[5:7], 16))

    layer = pdk.Layer(
        "ScatterplotLayer",
        data=filtered,
        get_position="[longitude, latitude]",
        get_radius=2000,
        get_fill_color="[r, g, b, 255]",
        pickable=True,
        auto_highlight=True,
    )

    tooltip = {
        "html": "<b>{sitename}</b><br/>縣市: {county}<br/>AQI: {aqi}<br/>狀態: {status}<br/>PM2.5: {pm2.5} µg/m³",
        "style": {"background": "#1a1a2e", "color": "white", "font-family": "sans-serif"},
    }

    st.pydeck_chart(
        pdk.Deck(layers=[layer], initial_view_state=view_state, tooltip=tooltip, map_style="light"),
        use_container_width=True,
    )

    st.subheader("各測站資料")
    cols = ["sitename", "county", "aqi", "status", "pm2.5", "pm10", "o3", "no2", "so2", "co", "publishtime"]
    st.dataframe(
        filtered[cols].sort_values("aqi", ascending=False),
        use_container_width=True,
        hide_index=True,
    )
else:
    with st.sidebar:
        st.markdown("### 系統說明")
        st.caption("此頁面呈現本專案的歷史開發紀錄，包含需求討論與實作過程。")
    show_chat_page()

