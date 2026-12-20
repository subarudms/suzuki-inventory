import streamlit as st
import pandas as pd
import base64
import requests
import datetime
import json
import re
from google import genai
from google.genai import types

# 1. 專業介面配置
st.set_page_config(
    page_title="SUZUKI 雲端庫存系統",
    page_icon="🚗",
    layout="wide",
    initial_sidebar_state="expanded"
)

# 2. 讀取 Secrets
try:
    TOKEN = st.secrets["GITHUB_TOKEN"]
    REPO = st.secrets["REPO_NAME"]
except:
    TOKEN, REPO = "", ""
    st.warning("⚠️ GitHub Secrets 未設定")

GEMINI_KEY = st.secrets.get("GEMINI_API_KEY", "")

# 3. CSS 樣式
st.markdown("""
    <style>
    .main { background-color: #f4f7f9; }
    [data-testid="stSidebar"] { min-width: 280px !important; background-color: #003366; }
    .stRadio [data-testid="stWidgetLabel"] { font-size: 1.2rem !important; color: white !important; font-weight: bold !important; }
    .stRadio div[role="radiogroup"] { background-color: rgba(255,255,255,0.1); padding: 15px; border-radius: 12px; }
    
    .inventory-card {
        background-color: white; padding: 18px; margin-bottom: 15px;
        border-radius: 15px; border: 1px solid #eef2f6;
        box-shadow: 0 2px 8px rgba(0,0,0,0.04);
    }
    .card-header { display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 5px; }
    .card-title { font-size: 1.15rem; font-weight: 800; color: #003366; flex: 1; padding-right: 10px; }
    
    .tag-container { display: flex; gap: 4px; flex-wrap: wrap; justify-content: flex-end; }
    .tag { padding: 3px 8px; border-radius: 15px; font-size: 0.7rem; font-weight: bold; white-space: nowrap; border: 1px solid transparent; }
    .tag-available { background-color: #e8f5e9; color: #2e7d32; border-color: #2e7d32; }
    .tag-special { background-color: #e3f2fd; color: #1565c0; border-color: #1565c0; }
    .tag-none { background-color: #f5f5f5; color: #9e9e9e; }
    
    .data-grid { display: flex; gap: 8px; border-top: 1px solid #f0f0f0; padding-top: 10px; margin-top: 10px; flex-wrap: wrap; }
    .data-item { flex: 1; min-width: 60px; text-align: center; }
    .label { color: #6c757d; font-size: 0.65rem; display: block; margin-bottom: 2px; }
    .val { font-size: 0.95rem; font-weight: bold; color: #003366; }
    </style>
    """, unsafe_allow_html=True)

# 4. GitHub 自動更新函數
def update_github(data_frame):
    url = f"https://api.github.com/repos/{REPO}/contents/inventory.csv"
    headers = {"Authorization": f"token {TOKEN}", "Accept": "application/vnd.github.v3+json"}
    res = requests.get(url, headers=headers)
    if res.status_code == 200:
        sha = res.json()['sha']
        
        save_df = data_frame.copy()
        save_df = save_df.drop(columns=['可用'], errors='ignore')
        
        csv_content = save_df.to_csv(index=False).encode('utf-8-sig')
        encoded = base64.b64encode(csv_content).decode('utf-8')
        payload = {"message": f"Update: {datetime.datetime.now()}", "content": encoded, "sha": sha}
        return requests.put(url, json=payload, headers=headers).status_code == 200
    return False

# 5. Gemini PDF 自動辨識函數
def parse_inventory_pdf(pdf_bytes):
    client = genai.Client(api_key=GEMINI_KEY)
    prompt = """
    你是一個汽車庫存報表資料整理助手。請讀取這份 SUZUKI 勁順汽車庫存表 PDF，
    忽略第 1 頁的銷售日報表，只擷取包含「勁順汽車庫存表」的頁面（車型、車色、配車、庫存、向金鈴提車、領牌車、排序）。
    請將每個「車型 + 顏色」整理成一筆 JSON 物件，欄位名稱必須完全符合以下格式：
    - "車型": 字串（例如 "SWIFT GLX", "SWIFT GLX 2T", "JIMNY", "JIMNY 2T", "SX4 GLX 2WD-CROSS", "VITARA S ALLGRIP", "VITARA S ALLGRIP 2T", "EVITARA S", "eVITARA S ALLGRIP", "CARRY GLX"）
    - "顏色": 字串（中文車色，如 "白", "銀", "紅黑", "黃灰"）
    - "年份": 字串（如 "正26", "正25"）
    - "排序": 字串（該列「排序」欄位內的文字，沒有則填 "預留" 或 ""）
    - "在庫數": 整數（庫存欄位加總，沒有則填 0）
    - "已配數量": 整數（內部實際配車量或配車未領牌數量，沒有則填 0）
    - "向金鈴提車": 整數（向金鈴提車/尚未提車數量，沒有則填 0）
    - "領牌車": 整數（領牌車數量，沒有則填 0）

    請只輸出純 JSON 陣列（不要加上任何解釋文字）。
    """
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=[
            types.Part.from_bytes(data=pdf_bytes, mime_type="application/pdf"),
            prompt
        ],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.1
        )
    )
    raw_text = response.text.strip()
    raw_text = re.sub(r"^```json\s*|\s*```$", "", raw_text)
    items = json.loads(raw_text)
    parsed_df = pd.DataFrame(items)
    for col in ["在庫數", "已配數量", "向金鈴提車", "領牌車"]:
        if col not in parsed_df.columns:
            parsed_df[col] = 0
        parsed_df[col] = pd.to_numeric(parsed_df[col], errors="coerce").fillna(0).astype(int)
    for col in ["車型", "顏色", "年份", "排序"]:
        if col not in parsed_df.columns:
            parsed_df[col] = ""
        parsed_df[col] = parsed_df[col].fillna("").astype(str)
    parsed_df["可用"] = parsed_df["在庫數"] - parsed_df["已配數量"]
    return parsed_df[["車型", "顏色", "年份", "排序", "在庫數", "已配數量", "向金鈴提車", "領牌車", "可用"]]

# 6. 資料讀取 (自動過濾空白無效列)
@st.cache_data(ttl=1)
def load_data():
    try:
        data = pd.read_csv("inventory.csv")
        if "車型" in data.columns:
            data = data[data["車型"].notna()]
            data = data[data["車型"].astype(str).str.strip() != "0"]
            data = data[data["車型"].astype(str).str.strip() != ""]
        data = data.fillna(0)
        if "年份" in data.columns:
            data["年份"] = data["年份"].astype(str).str.replace(".0", "", regex=False)
        num_cols = ["在庫數", "已配數量", "向金鈴提車", "領牌車"]
        for col in num_cols:
            if col in data.columns:
                data[col] = pd.to_numeric(data[col], errors='coerce').fillna(0).astype(int)
        data["可用"] = data["在庫數"] - data["已配數量"]
        return data.reset_index(drop=True)
    except:
        return pd.DataFrame()

df = load_data()

if 'admin_df' not in st.session_state or st.session_state.admin_df.empty:
    st.session_state.admin_df = df.copy()

# --- 側邊欄 ---
with st.sidebar:
    st.markdown("## 🚗 選單控制")
    mode = st.radio("功能切換", ["🔍 業務查詢模式", "⚙️ 直覺式管理後台"])
    st.markdown("---")

# --- 主畫面 1：業務查詢模式 ---
if mode == "🔍 業務查詢模式":
    st.markdown("<h2 style='text-align:center; color:#003366;'>SUZUKI 庫存查詢</h2>", unsafe_allow_html=True)
    
    if not df.empty:
        try:
            url_params = st.query_params.to_dict()
            url_model = url_params.get("model") or url_params.get("q")
        except:
            url_model = None
        
        models = sorted(df["車型"].unique())
        matched_models = []
        if url_model:
            search_key = str(url_model).upper().strip()
            matched_models = [m for m in models if search_key in str(m).upper()]

        with st.expander("🔍 搜尋篩選", expanded=(not url_model)):
            default_sel = matched_models if url_model and matched_models else models
            sel_m = st.multiselect("車型篩選", models, default=default_sel)
            key = st.text_input("搜尋關鍵字 (顏色/排序碼/年式)")
        
        f_df = df[df["車型"].isin(sel_m)]
        if key:
            f_df = f_df[f_df.astype(str).apply(lambda x: x.str.contains(key, case=False)).any(axis=1)]

        for _, row in f_df.sort_values(by=["車型", "年份"], ascending=[True, False]).iterrows():
            tags = '<div class="tag-container">'
            if row['可用'] > 0: tags += '<span class="tag tag-available">✅ 在庫現車</span>'
            if row['領牌車'] > 0: tags += '<span class="tag tag-special">🔵 領牌專案</span>'
            if row['可用'] <= 0 and row['領牌車'] <= 0: tags += '<span class="tag tag-none">❌ 需預訂</span>'
            tags += '</div>'
            
            st.markdown(f"""
                <div class="inventory-card">
                    <div class="card-header">
                        <div class="card-title">{row['年份']} {row['車型']}</div>
                        {tags}
                    </div>
                    <div style="color:#6c757d; font-size:0.85rem;">顏色：{row['顏色']} | 排序：{row['排序']}</div>
                    <div class="data-grid">
                        <div class="data-item"><span class="label">在庫</span><span class="val">{row['在庫數']}</span></div>
                        <div class="data-item"><span class="label">已配</span><span class="val">{row['已配數量']}</span></div>
                        <div class="data-item"><span class="label" style="color:#e11b22;">可用</span><span class="val" style="color:#e11b22;">{row['可用']}</span></div>
                        <div class="data-item"><span class="label">領牌</span><span class="val">{row['領牌車']}</span></div>
                        <div class="data-item"><span class="label" style="color:#ffa500;">提車中</span><span class="val" style="color:#ffa500;">{row['向金鈴提車']}</span></div>
                    </div>
                </div>
            """, unsafe_allow_html=True)

# --- 主畫面 2：直覺式管理後台 ---
else:
    st.markdown("<h2 style='text-align:center; color:#e11b22;'>⚙️ 直覺式庫存管理後台</h2>", unsafe_allow_html=True)
    
    if st.text_input("驗證管理密碼", type="password") == "1234":
        
        # 置頂同步按鈕
        col_btn1, col_btn2 = st.columns([2, 1])
        with col_btn1:
            st.info("💡 提示：可直接上傳每日 PDF 自動辨識，或在下方微調卡片後點擊右側「一鍵同步」。")
        with col_btn2:
            if st.button("🚀 一鍵同步更新至雲端", type="primary", use_container_width=True):
                with st.spinner("同步中..."):
                    if update_github(st.session_state.admin_df):
                        st.success("✅ 更新成功！")
                        st.cache_data.clear()
                        st.rerun()
                    else:
                        st.error("❌ 更新失敗，請檢查金鑰或網路。")

        st.markdown("---")

        # 【新增：上傳每日庫存 PDF 自動辨識】
        with st.expander("📄 上傳每日庫存 PDF（AI 自動辨識更新）", expanded=True):
            if not GEMINI_KEY:
                st.warning("⚠️ 尚未在 Streamlit Secrets 設定 `GEMINI_API_KEY`，請先設定後再使用自動辨識功能。")
            uploaded_pdf = st.file_uploader("選擇今日的勁順汽車庫存表 PDF", type=["pdf"])
            if uploaded_pdf and GEMINI_KEY:
                if st.button("🤖 開始 AI 辨識 PDF", use_container_width=True):
                    with st.spinner("正在讀取 PDF 並整理車型庫存，大約需要 10～20 秒..."):
                        try:
                            pdf_bytes = uploaded_pdf.getvalue()
                            parsed_df = parse_inventory_pdf(pdf_bytes)
                            st.session_state.pdf_preview_df = parsed_df
                            st.success(f"辨識完成！共抓取 {len(parsed_df)} 筆車型資料，請在下方確認數字後套用。")
                        except Exception as e:
                            st.error(f"辨識失敗：{e}")

            if "pdf_preview_df" in st.session_state and not st.session_state.pdf_preview_df.empty:
                st.markdown("##### 預覽與微調辨識結果（確認無誤後按下方按鈕套用）")
                edited_preview = st.data_editor(
                    st.session_state.pdf_preview_df,
                    num_rows="dynamic",
                    use_container_width=True,
                    hide_index=True
                )
                c_apply, c_clear = st.columns(2)
                with c_apply:
                    if st.button("🔄 套用此結果並直接同步至 GitHub", type="primary", use_container_width=True):
                        with st.spinner("同步覆蓋雲端庫存中..."):
                            if update_github(edited_preview):
                                st.session_state.admin_df = edited_preview.copy()
                                del st.session_state.pdf_preview_df
                                st.success("✅ 已成功更新今日庫存並同步至 GitHub！")
                                st.cache_data.clear()
                                st.rerun()
                            else:
                                st.error("❌ 同步失敗，請檢查 GITHUB_TOKEN 權限。")
                with c_clear:
                    if st.button("✖️ 取消預覽", use_container_width=True):
                        del st.session_state.pdf_preview_df
                        st.rerun()

        st.markdown("---")
        
        # 【新增車型專區】
        with st.expander("➕ 手動新增全新車型/顏色", expanded=False):
            col_a, col_b, col_c = st.columns(3)
            add_model = col_a.text_input("車型名稱 (例如 VITARA S ALLGRIP)", "", key="add_m")
            add_color = col_b.text_input("顏色 (例如 白)", "", key="add_c")
            add_year = col_c.text_input("年份 (例如 正26)", "正26", key="add_y")
            
            col_d, col_e, col_f, col_g, col_h = st.columns(5)
            add_sort = col_d.text_input("排序碼 / 狀態", "預留", key="add_s")
            add_stock = col_e.number_input("在庫數", min_value=0, value=0, key="add_st")
            add_assigned = col_f.number_input("已配數量", min_value=0, value=0, key="add_as")
            add_special = col_g.number_input("領牌車", min_value=0, value=0, key="add_sp")
            add_pull = col_h.number_input("提車中", min_value=0, value=0, key="add_p")
            
            if st.button("➕ 確認新增此筆車型資料", use_container_width=True):
                if add_model and add_color:
                    new_row = {
                        "車型": add_model.strip(),
                        "顏色": add_color.strip(),
                        "年份": add_year.strip(),
                        "排序": add_sort.strip(),
                        "在庫數": int(add_stock),
                        "已配數量": int(add_assigned),
                        "領牌車": int(add_special),
                        "向金鈴提車": int(add_pull),
                        "可用": int(add_stock) - int(add_assigned)
                    }
                    new_df = pd.DataFrame([new_row])
                    st.session_state.admin_df = pd.concat([new_df, st.session_state.admin_df], ignore_index=True)
                    st.success(f"已新增【{add_year} {add_model} ({add_color})】，請點擊頂部「一鍵同步更新至雲端」！")
                    st.rerun()
                else:
                    st.warning("⚠️ 請至少填寫「車型名稱」與「顏色」。")

        st.markdown("---")
        
        # 後台搜尋過濾
        search_admin = st.text_input("🔍 快速尋找欲修改的車型/顏色/排序碼", "")
        
        edit_df = st.session_state.admin_df.copy()
        if search_admin:
            filtered_indices = edit_df[edit_df.astype(str).apply(lambda x: x.str.contains(search_admin, case=False)).any(axis=1)].index
        else:
            filtered_indices = edit_df.index

        for idx in filtered_indices:
            row = edit_df.loc[idx]
            with st.container():
                col_title, col_del = st.columns([3, 1])
                with col_title:
                    st.markdown(f"#### 🚗 車型項目卡片")
                with col_del:
                    if st.button("🗑️ 刪除這台車", key=f"del_{idx}"):
                        st.session_state.admin_df = st.session_state.admin_df.drop(index=idx).reset_index(drop=True)
                        st.warning("已移除該筆條目，請務必點擊頂部「一鍵同步更新至雲端」生效！")
                        st.rerun()
                
                ca, cb, cc, cd = st.columns([2, 1, 1, 2])
                new_model = ca.text_input("車型名稱 (可改名)", value=str(row["車型"]), key=f"model_{idx}")
                new_color = cb.text_input("顏色", value=str(row["顏色"]), key=f"color_{idx}")
                new_year = cc.text_input("年份", value=str(row["年份"]), key=f"year_{idx}")
                new_sort = cd.text_input("排序 / 狀態備註", value=str(row["排序"]), key=f"sort_{idx}")
                
                c1, c2, c3, c4 = st.columns(4)
                new_stock = c1.number_input("在庫數", min_value=0, value=int(row["在庫數"]), key=f"stock_{idx}")
                new_assigned = c2.number_input("已配數量", min_value=0, value=int(row["已配數量"]), key=f"assign_{idx}")
                new_special = c3.number_input("領牌車", min_value=0, value=int(row["領牌車"]), key=f"special_{idx}")
                new_pull = c4.number_input("提車中", min_value=0, value=int(row["向金鈴提車"]), key=f"pull_{idx}")
                
                st.session_state.admin_df.loc[idx, "車型"] = new_model.strip()
                st.session_state.admin_df.loc[idx, "顏色"] = new_color.strip()
                st.session_state.admin_df.loc[idx, "年份"] = new_year.strip()
                st.session_state.admin_df.loc[idx, "排序"] = new_sort.strip()
                st.session_state.admin_df.loc[idx, "在庫數"] = new_stock
                st.session_state.admin_df.loc[idx, "已配數量"] = new_assigned
                st.session_state.admin_df.loc[idx, "領牌車"] = new_special
                st.session_state.admin_df.loc[idx, "向金鈴提車"] = new_pull
                
                st.markdown("---")
