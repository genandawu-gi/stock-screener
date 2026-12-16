import datetime
import glob
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup

st.set_page_config(page_title="東証リアルタイムスクリーナー", layout="wide")
st.title("⚡ 東証リアルタイム・スクリーナー")
st.markdown(
    """
    <style>
    div[data-testid='stNumberInput']{max-width:92px;}
    div[data-testid='stNumberInput'] button{display:none;}
    .st-key-grp_a{background:rgba(59,130,246,0.08);border:1.5px solid #3b82f6 !important;border-radius:10px;}
    .st-key-grp_b{background:rgba(16,185,129,0.08);border:1.5px solid #10b981 !important;border-radius:10px;}
    .st-key-grp_c{background:rgba(245,158,11,0.08);border:1.5px solid #f59e0b !important;border-radius:10px;}
    </style>
    """,
    unsafe_allow_html=True,
)

@st.cache_data
def get_jpx_tickers():
    files = sorted(glob.glob("*.xls*") + glob.glob("*.csv"))
    if not files:
        st.warning("Excel/CSVがありません。")
        return pd.DataFrame()
    cols = ["コード", "銘柄名", "市場・商品区分"]
    for f in files:
        try:
            df = pd.read_csv(f) if f.endswith(".csv") else pd.read_excel(f, engine="openpyxl" if f.endswith(".xlsx") else "xlrd")
            df.columns = df.columns.astype(str).str.strip()
            if all(c in df.columns for c in cols):
                df["コード"] = df["コード"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
                m = "市場・商品区分"
                df = df[df[m].str.contains("プライム|スタンダード|グロース", na=False)]
                df = df[~df[m].str.contains("ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO", na=False)]
                return df[cols].dropna(subset=["コード"]).drop_duplicates(subset=["コード"])
        except Exception:
            continue
    st.error("有効なJPX一覧がありません。")
    return pd.DataFrame()

def get_price_limit(p):
    table = [
        (100, 30), (200, 50), (500, 80), (700, 100), (1000, 150),
        (1500, 300), (2000, 400), (3000, 500), (5000, 700), (7000, 1000),
        (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000),
        (50000, 7000), (70000, 10000), (100000, 15000), (150000, 30000),
        (200000, 40000), (300000, 50000), (500000, 70000), (700000, 100000),
        (1000000, 150000), (1500000, 300000), (2000000, 400000),
        (3000000, 500000), (5000000, 700000), (7000000, 1000000),
        (10000000, 1500000), (15000000, 3000000), (20000000, 4000000),
        (30000000, 5000000), (50000000, 7000000),
    ]
    return next((lim for price, lim in table if p < price), 10000000)

def _num(text):
    m = re.search(r"[\d,]+(?:\.\d+)?", text or "")
    return float(m.group(0).replace(",", "")) if m else None

def fetch_jp_realtime(code):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "ja,en-US;q=0.9",
    }
    try:
        time.sleep(0.3)
        res = requests.get(f"https://kabutan.jp{code}", headers=headers, timeout=5)
        if res.status_code != 200:
            return None
        soup = BeautifulSoup(res.text, "html.parser")
        c_el = soup.select_one("span.kabuka")
        c_val = _num(c_el.get_text()) if c_el else None
        o_val = h_val = l_val = v_val = t_val = None
        for th in soup.find_all("th"):
            lbl, td = th.get_text(strip=True), th.find_next_sibling("td")
            raw = td.get_text(" ", strip=True) if td else ""
            val = _num(raw)
            if val is None:
                continue
            if lbl == "始値":
                o_val = val
            elif lbl == "高値":
                h_val = val
            elif lbl == "安値":
                l_val = val
            elif lbl == "出来高":
                v_val = val
            elif lbl == "売買代金":
                t_val = val * (100_000_000 if "億" in raw else (1_000 if "千" in raw else 1_000_000))
        if c_val and o_val and v_val and v_val > 0:
            t_val = t_val or ((o_val + (h_val or o_val) + (l_val or o_val) + c_val) / 4.0) * v_val
            return {"open": o_val, "close": c_val, "vol": v_val, "turn": t_val, "src": "株探即時"}
    except Exception:
        pass
    return None
import datetime
import glob
import re
import time
from concurrent.futures import ThreadPoolExecutor

import pandas as pd
import requests
import streamlit as st
import yfinance as yf
from bs4 import BeautifulSoup

st.set_page_config(page_title="東証リアルタイムスクリーナー", layout="wide")
st.title("⚡ 東証リアルタイム・スクリーナー")
st.markdown(
    """
    <style>
    div[data-testid='stNumberInput']{max-width:92px;}
    div[data-testid='stNumberInput'] button{display:none;}
    .st-key-grp_a{background:rgba(59,130,246,0.08);border:1.5px solid #3b82f6 !important;border-radius:10px;}
    .st-key-grp_b{background:rgba(16,185,129,0.08);border:1.5px solid #10b981 !important;border-radius:10px;}
    .st-key-grp_c{background:rgba(245,158,11,0.08);border:1.5px solid #f59e0b !important;border-radius:10px;}
    </style>
    """,
    unsafe_allow_html=True,
)

@st.cache_data
def get_jpx_tickers():
    files = sorted(glob.glob("*.xls*") + glob.glob("*.csv"))
    if not files:
        st.warning("Excel/CSVがありません。")
        return pd.DataFrame()
    cols = ["コード", "銘柄名", "市場・商品区分"]
    for f in files:
        try:
            df = pd.read_csv(f) if f.endswith(".csv") else pd.read_excel(f, engine="openpyxl" if f.endswith(".xlsx") else "xlrd")
            df.columns = df.columns.astype(str).str.strip()
            if all(c in df.columns for c in cols):
                df["コード"] = df["コード"].astype(str).str.strip().str.replace(r"\.0$", "", regex=True)
                m = "市場・商品区分"
                df = df[df[m].str.contains("プライム|スタンダード|グロース", na=False)]
                df = df[~df[m].str.contains("ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO", na=False)]
                return df[cols].dropna(subset=["コード"]).drop_duplicates(subset=["コード"])
        except Exception:
            continue
    st.error("有効なJPX一覧がありません。")
    return pd.DataFrame()

def get_price_limit(p):
    table = [
        (100, 30), (200, 50), (500, 80), (700, 100), (1000, 150),
        (1500, 300), (2000, 400), (3000, 500), (5000, 700), (7000, 1000),
        (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000),
        (50000, 7000), (70000, 10000), (100000, 15000), (150000, 30000),
        (200000, 40000), (300000, 50000), (500000, 70000), (700000, 100000),
        (1000000, 150000), (1500000, 300000), (2000000, 400000),
        (3000000, 500000), (5000000, 700000), (7000000, 1000000),
        (10000000, 1500000), (15000000, 3000000), (20000000, 4000000),
        (30000000, 5000000), (50000000, 7000000),
    ]
    return next((lim for price, lim in table if p < price), 10000000)

def _num(text):
    m = re.search(r"[\d,]+(?:\.\d+)?", text or "")
    return float(m.group(0).replace(",", "")) if m else None

def fetch_jp_realtime(code):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0 Safari/537.36",
        "Accept-Language": "ja,en-US;q=0.9",
    }
    try:
        time.sleep(0.3)
        res = requests.get(f"https://kabutan.jp{code}", headers=headers, timeout=5)
        if res.status_code != 200:
            return None
        soup = BeautifulSoup(res.text, "html.parser")
        c_el = soup.select_one("span.kabuka")
        c_val = _num(c_el.get_text()) if c_el else None
        o_val = h_val = l_val = v_val = t_val = None
        for th in soup.find_all("th"):
            lbl, td = th.get_text(strip=True), th.find_next_sibling("td")
            raw = td.get_text(" ", strip=True) if td else ""
            val = _num(raw)
            if val is None:
                continue
            if lbl == "始値":
                o_val = val
            elif lbl == "高値":
                h_val = val
            elif lbl == "安値":
                l_val = val
            elif lbl == "出来高":
                v_val = val
            elif lbl == "売買代金":
                t_val = val * (100_000_000 if "億" in raw else (1_000 if "千" in raw else 1_000_000))
        if c_val and o_val and v_val and v_val > 0:
            t_val = t_val or ((o_val + (h_val or o_val) + (l_val or o_val) + c_val) / 4.0) * v_val
            return {"open": o_val, "close": c_val, "vol": v_val, "turn": t_val, "src": "株探即時"}
    except Exception:
        pass
    return None
jpx_df = get_jpx_tickers()

with st.expander("⚙️ スクリーニング条件・設定", expanded=True):
    c1_ui, c2_ui, c3_ui = st.columns([1.4, 1.0, 1.2])
    market_opt = c1_ui.selectbox(
        "対象市場",
        [
            "東証全株式（プライム・スタンダード・グロース）",
            "プライム（内国株式）のみ",
            "スタンダード（内国株式）のみ",
            "グロース（内国株式）のみ",
        ],
    )
    direction = c2_ui.selectbox("モード切替", ["上昇パターン (+)", "下落パターン (-)"])
    rt_mode = c3_ui.selectbox(
        "リアルタイム取得設定",
        ["🔴 2段階リアルタイム（株探即時）", "⚡ 従来一括（yfinance1分足）"],
    )
    min_price = st.number_input("最低株価フィルタ (円超)", min_value=0, value=100, step=10)
    is_up = "上昇" in direction
    use_jp_rt = "2段階リアルタイム" in rt_mode
    st.caption("判定：有効なグループすべてのAND（各グループ内：①必須AND かつ ②〜⑥OR）")
    ga, gb, gc = st.columns(3)
    off6 = [False] * 6
    on5 = [False, False, False, False, True, False]
    cfg_a = render_group(ga, "a", "🅰️ グループA（2日前）を有効にする", "3日前", is_up, False, off6)
    cfg_b = render_group(gb, "b", "🅱️ グループB（1日前）を有効にする", "2日前", is_up, True, on5)
    cfg_c = render_group(gc, "c", "🇨 グループC（当日）を有効にする", "前日", is_up, True, on5)

target_df = pd.DataFrame()
if not jpx_df.empty:
    kw = next((k for k in ["プライム", "スタンダード", "グロース"] if f"{k}（" in market_opt), "プライム|スタンダード|グロース")
    target_df = jpx_df[jpx_df["市場・商品区分"].str.contains(kw, na=False)]
st.caption(f"スキャン対象：{len(target_df):,} 銘柄（株価 {min_price}円超）")

if st.button("🚀 リアルタイムスクリーニング開始", type="primary", use_container_width=True):
    if target_df.empty:
        st.warning("対象銘柄が0件です。")
        st.stop()
    ua = cfg_a["use"] and any(cfg_a["chk"])
    ub = cfg_b["use"] and any(cfg_b["chk"])
    uc = cfg_c["use"] and any(cfg_c["chk"])
    if not (ua or ub or uc):
        st.warning("A・B・Cいずれかの条件を1つ以上チェックしてください。")
        st.stop()
    t0_sec = time.time()
    now_jst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    today_jst = now_jst.date()
    if (now_jst.weekday() >= 5 or now_jst.hour < 9) and uc:
        st.info("ℹ️ 市場開場前または休場日のため、当日（グループC）のデータが未確定の場合があります。")
    name_map = dict(zip(target_df["コード"], target_df["銘柄名"]))
    codes = target_df["コード"].tolist()
    bsz = 250
    tot_b = (len(codes) + bsz - 1) // bsz
    pbar, stxt = st.progress(0), st.empty()
    need_1m = (not use_jp_rt) or (not ua and not ub and uc)
    candidates = []
    for bi in range(tot_b):
        bcodes = codes[bi * bsz : (bi + 1) * bsz]
        tks = [f"{c}.T" for c in bcodes]
        stxt.text(f"① データ一括スキャン中... ({min((bi + 1) * bsz, len(codes)):,}/{len(codes):,})")
        try:
            d_day = yf.download(tks, period="10d", interval="1d", group_by="ticker", progress=False, threads=True)
            d_1m = yf.download(tks, period="1d", interval="1m", group_by="ticker", progress=False, threads=True) if need_1m else None
        except Exception:
            pbar.progress((bi + 1) / tot_b)
            continue
        multi_day = isinstance(d_day.columns, pd.MultiIndex)
        multi_1m = isinstance(d_1m.columns, pd.MultiIndex) if d_1m is not None else False
        for code in bcodes:
            ts = f"{code}.T"
            try:
                if multi_day and ts not in d_day.columns.get_level_values(0):
                    continue
                df = (d_day[ts] if multi_day else d_day).dropna(subset=["Close"])
                if len(df) < 4:
                    continue
                op_l, hi_l, lo_l, cl_l, vo_l = (
                    df["Open"].tolist(), df["High"].tolist(), df["Low"].tolist(),
                    df["Close"].tolist(), df["Volume"].tolist(),
                )
                has_today = df.index[-1].date() >= today_jst
                i0, i1, i2, i3 = (-1, -2, -3, -4) if has_today else (None, -1, -2, -3)
                if len(df) < abs(i3):
                    continue
                c3 = float(cl_l[i3])
                o2, h2, l2, c2, v2 = map(float, (op_l[i2], hi_l[i2], lo_l[i2], cl_l[i2], vo_l[i2]))
                o1, h1, l1, c1, v1 = map(float, (op_l[i1], hi_l[i1], lo_l[i1], cl_l[i1], vo_l[i1]))
                o0, h0, l0, c0, v0 = map(float, (op_l[i0], hi_l[i0], lo_l[i0], cl_l[i0], vo_l[i0])) if i0 is not None else (None,) * 5
                turn0 = None
                if need_1m and d_1m is not None:
                    try:
                        df1 = (d_1m[ts] if (multi_1m and ts in d_1m.columns.get_level_values(0)) else (pd.DataFrame() if multi_1m else d_1m)).dropna(subset=["Close"])
                        if not df1.empty and df1.index[-1].date() >= today_jst:
                            o0, c0 = float(df1["Open"].iloc[0]), float(df1["Close"].iloc[-1])
                            v0, turn0, has_today = float(df1["Volume"].sum()), float((df1["Close"] * df1["Volume"]).sum()), True
                    except Exception:
                        pass
                if min(c3, o2, c2, o1, c1) <= 0 or c1 <= min_price:
                    continue
                turn2 = ((o2 + h2 + l2 + c2) / 4.0) * v2
                turn1 = ((o1 + h1 + l1 + c1) / 4.0) * v1
                if turn0 is None and o0 is not None and v0 is not None:
                    turn0 = ((o0 + (h0 or o0) + (l0 or o0) + (c0 or o0)) / 4.0) * v0
                ok_a, ma = eval_group(cfg_a, c3, o2, c2, turn2, is_up, "2日前", "3日前") if ua else (True, [])
                ok_b, mb = eval_group(cfg_b, c2, o1, c1, turn1, is_up, "1日前", "2日前") if ub else (True, [])
                if not (ok_a and ok_b):
                    continue
                if not (ua or ub) and uc and not use_jp_rt and not eval_group(cfg_c, c1, o0, c0, turn0, is_up, "当日", "前日")[0]:
                    continue
                candidates.append({"code": code, "c3": c3, "c2": c2, "c1": c1, "turn2": turn2, "turn1": turn1, "o0": o0, "c0": c0, "turn0": turn0, "has_today": has_today, "ma": ma, "mb": mb})
            except Exception:
                continue
        pbar.progress((bi + 1) / tot_b)

    rt_map = {}
    if use_jp_rt and candidates:
        stxt.text(f"② 候補 {len(candidates)} 銘柄の株探リアルタイム株価を取得中...")
        cand_codes = [c["code"] for c in candidates]
        with ThreadPoolExecutor(max_workers=2) as ex:
            for cd, rt in zip(cand_codes, ex.map(fetch_jp_realtime, cand_codes)):
                if rt:
                    rt_map[cd] = rt

    hits = []
    for it in candidates:
        code, o0, c0, turn0, has_today, src_tag = it["code"], it["o0"], it["c0"], it["turn0"], it["has_today"], "1分足/20分遅"
        if code in rt_map:
            rt = rt_map[code]
            o0, c0, turn0, src_tag, has_today = rt["open"], rt["close"], rt["turn"], rt["src"], True
        if (uc and not has_today) or (c0 is not None and c0 <= min_price):
            continue
        ok_c, mc = eval_group(cfg_c, it["c1"], o0, c0, turn0, is_up, "当日", "前日") if uc else (True, [])
        if not ok_c:
            continue
        c3, c2, c1 = it["c3"], it["c2"], it["c1"]
        hits.append({
            "コード": code,
            "銘柄名": name_map.get(code, ""),
            "取得": src_tag if has_today else "前日確定",
            "2日前比(%)": round((c2 - c3) / c3 * 100, 2),
            "2日前代金(億)": round(it["turn2"] / 100_000_000, 1),
            "前日終値": round(c1, 1),
            "1日前比(%)": round((c1 - c2) / c2 * 100, 2),
            "1日前代金(億)": round(it["turn1"] / 100_000_000, 1),
            "現在値": round(c0, 1) if c0 is not None else None,
            "当日比(%)": round((c0 - c1) / c1 * 100, 2) if c0 is not None else None,
            "当日寄り比(%)": round((c0 - o0) / o0 * 100, 2) if (c0 is not None and o0) else None,
            "当日代金(億)": round(turn0 / 100_000_000, 1) if turn0 is not None else None,
            "合致A": ", ".join(it["ma"]) if ua else "-",
            "合致B": ", ".join(it["mb"]) if ub else "-",
            "合致C": ", ".join(mc) if uc else "-",
        })
    pbar.empty()
    stxt.empty()
    sort_col = "当日比(%)" if uc else ("1日前比(%)" if ub else "2日前比(%)")
    st.session_state["elapsed"] = time.time() - t0_sec
    st.session_state["hit_count"] = len(hits)
    st.session_state["cand_count"] = len(candidates)
    st.session_state["res_df"] = pd.DataFrame(hits).sort_values(by=sort_col, ascending=not is_up) if hits else pd.DataFrame()

if "res_df" in st.session_state:
    st.success(f"完了！（{st.session_state.get('elapsed', 0):.1f}秒 / 一次候補:{st.session_state.get('cand_count', 0)}銘柄） **{st.session_state['hit_count']} 銘柄** ヒット")
    if not st.session_state["res_df"].empty:
        st.dataframe(st.session_state["res_df"], use_container_width=True, hide_index=True)
        st.download_button("📥 CSVダウンロード", st.session_state["res_df"].to_csv(index=False).encode("utf-8-sig"), "tse_realtime.csv", "text/csv")
