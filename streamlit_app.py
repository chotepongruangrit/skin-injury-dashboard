import streamlit as st
import pandas as pd
import altair as alt

st.set_page_config(page_title="Skin Injury Dashboard", layout="wide")

USE_SHEETS_API = True  # ใช้ Google Sheets API ผ่าน service account

@st.cache_data(ttl=300)
def load_gsheet_tab(spreadsheet_id, worksheet_name):
    import gspread
    from google.oauth2.service_account import Credentials
    creds_info = st.secrets["gcp_service_account"]
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets.readonly",
        "https://www.googleapis.com/auth/drive.readonly",
    ]
    creds = Credentials.from_service_account_info(creds_info, scopes=scopes)
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(spreadsheet_id)
    ws = sh.worksheet(worksheet_name)
    data = ws.get_all_records()
    return pd.DataFrame(data)

@st.cache_data(ttl=300)
def load_data():
    sheet_id = st.secrets["sheets"]["spreadsheet_id"]
    tab_sum   = st.secrets["sheets"]["summary_tab"]
    tab_phase = st.secrets["sheets"]["phase_tab"]
    tab_top10 = st.secrets["sheets"]["top10_tab"]
    tab_item  = st.secrets["sheets"]["item_tab"]

    df_kpi   = load_gsheet_tab(sheet_id, tab_sum)
    df_phase = load_gsheet_tab(sheet_id, tab_phase)
    df_top10 = load_gsheet_tab(sheet_id, tab_top10)
    df_item  = load_gsheet_tab(sheet_id, tab_item)

    # แปลงชนิด/วันที่ (ปรับชื่อตามชีตของคุณ)
    if "InspectDate" in df_item.columns:
        df_item["InspectDate"] = pd.to_datetime(df_item["InspectDate"], errors="coerce")

    for df in [df_kpi, df_phase, df_top10, df_item]:
        for c in ["Value","Compliance","NonCompliance","Count"]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce")
    return df_kpi, df_phase, df_top10, df_item

st.title("💠 Skin Injury Checklist — Executive Dashboard")

df_kpi, df_phase, df_top10, df_item = load_data()

# Sidebar Filters
with st.sidebar:
    st.header("🔎 Filters")
    if "InspectDate" in df_item.columns and df_item["InspectDate"].notna().any():
        min_d = pd.to_datetime(df_item["InspectDate"].min()).date()
        max_d = pd.to_datetime(df_item["InspectDate"].max()).date()
        start, end = st.date_input("ช่วงวันที่", (min_d, max_d))
        start = pd.to_datetime(start); end = pd.to_datetime(end)
    else:
        start = end = None

    phases = ["ทั้งหมด"] + sorted(df_item["Phase"].dropna().unique()) if "Phase" in df_item.columns else ["ทั้งหมด"]
    phase_pick = st.selectbox("ช่วงงาน (Phase)", phases)

    auditors = ["ทั้งหมด"] + sorted(df_item["ชื่อผู้ตรวจ"].dropna().unique()) if "ชื่อผู้ตรวจ" in df_item.columns else ["ทั้งหมด"]
    auditor_pick = st.selectbox("ผู้ตรวจ", auditors)

mask = pd.Series([True]*len(df_item))
if start is not None and end is not None and "InspectDate" in df_item.columns:
    mask &= df_item["InspectDate"].between(start, end)
if phase_pick != "ทั้งหมด" and "Phase" in df_item.columns:
    mask &= df_item["Phase"].eq(phase_pick)
if auditor_pick != "ทั้งหมด" and "ชื่อผู้ตรวจ" in df_item.columns:
    mask &= df_item["ชื่อผู้ตรวจ"].eq(auditor_pick)
df_item_f = df_item[mask].copy()

# KPI Row
st.subheader("📊 KPI")
cols = st.columns(5)
if {"MetricName","Value"}.issubset(df_kpi.columns):
    for i, r in df_kpi.iterrows():
        with cols[i % 5]:
            if str(r["MetricName"]).lower().startswith("compliance"):
                st.metric(r["MetricName"], f'{(r["Value"] or 0):.2%}')
            else:
                v = r["Value"]
                s = f"{v:,.0f}" if pd.notna(v) and abs(v-round(v))<1e-9 else f"{v:,.2f}"
                st.metric(r["MetricName"], s)
else:
    st.info("SUMMARY_KPI ควรมี: MetricName, Value")

st.markdown("---")

# Phase Overview
st.subheader("🧭 Phase Overview")
def phase_chart(df, phase_name):
    d = df[df["Phase"]==phase_name].copy()
    if d.empty:
        st.info(f"ไม่มีข้อมูล: {phase_name}"); return
    if "ChecklistOrder" in d.columns:
        d = d.sort_values("ChecklistOrder")
    chart = alt.Chart(d).mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3).encode(
        x=alt.X("ChecklistItem:N", sort=None, title="Checklist"),
        y=alt.Y("Compliance:Q", title="Compliance"),
        tooltip=["ChecklistItem","Compliance"]
    ).properties(height=300)
    st.altair_chart(chart, use_container_width=True)

c1,c2,c3 = st.columns(3)
with c1: st.caption("ก่อนผ่าตัด");     phase_chart(df_phase, "ก่อนผ่าตัด")
with c2: st.caption("ระหว่างผ่าตัด");  phase_chart(df_phase, "ระหว่างผ่าตัด")
with c3: st.caption("หลังผ่าตัด");     phase_chart(df_phase, "หลังผ่าตัด")

st.markdown("---")

# Top 10 Issues
st.subheader("🚩 Top 10 Issues")
def top10_chart(df, phase_name):
    if "NonCompliance" not in df.columns:
        st.info("ตาราง TOP10 ต้องมีคอลัมน์ NonCompliance"); return
    d = df[df["Phase"]==phase_name].copy()
    if d.empty:
        st.info(f"ไม่มีข้อมูล: {phase_name}"); return
    d = d.nlargest(10, "NonCompliance")
    chart = alt.Chart(d).mark_bar().encode(
        x=alt.X("NonCompliance:Q", title="Non-Compliance"),
        y=alt.Y("ChecklistItem:N", sort="-x", title="Checklist"),
        tooltip=["ChecklistItem","NonCompliance","Count"]
    ).properties(height=300)
    st.altair_chart(chart, use_container_width=True)

t1,t2,t3 = st.columns(3)
with t1: st.caption("ก่อนผ่าตัด");     top10_chart(df_top10, "ก่อนผ่าตัด")
with t2: st.caption("ระหว่างผ่าตัด");  top10_chart(df_top10, "ระหว่างผ่าตัด")
with t3: st.caption("หลังผ่าตัด");     top10_chart(df_top10, "หลังผ่าตัด")

st.markdown("---")

# Data Table
st.subheader("🗂️ รายการตรวจ (Checklist Items)")
want = ["InspectDate","ชื่อผู้ตรวจ","Phase","ChecklistItem","Answer","PassFlag","NonCompliance"]
show = [c for c in want if c in df_item_f.columns]
if show:
    st.dataframe(df_item_f[show].sort_values(show[0], ascending=False), use_container_width=True)
    csv = df_item_f.to_csv(index=False).encode("utf-8-sig")
    st.download_button("⬇️ ดาวน์โหลดข้อมูลกรองแล้ว (CSV)", data=csv, file_name="checklist_filtered.csv", mime="text/csv")
else:
    st.info("คอลัมน์ใน ITEM_COMPLIANCE ไม่ครบสำหรับแสดงตาราง")
