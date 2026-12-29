import datetime
import glob
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

st.set_page_config(page_title="東証リアルタイムスクリーナー", layout="wide")
st.title("⚡ 東証リアルタイム・スクリーナー")

st.markdown(
    """
<style>
div[data-testid='stNumberInput']{max-width:78px;}
div[data-testid='stNumberInput'] button{display:none;}
.st-key-grp_a div[data-testid='stNumberInput'],
.st-key-grp_b div[data-testid='stNumberInput'],
.st-key-grp_c div[data-testid='stNumberInput']{max-width:34px;width:34px;}
.st-key-grp_a div[data-testid='stNumberInput'] > div,
.st-key-grp_b div[data-testid='stNumberInput'] > div,
.st-key-grp_c div[data-testid='stNumberInput'] > div{
border-radius:0;border-left:none;border-right:none;height:28px;min-height:28px;
}
.st-key-grp_a div[data-testid='stNumberInput'] input,
.st-key-grp_b div[data-testid='stNumberInput'] input,
.st-key-grp_c div[data-testid='stNumberInput'] input{
padding:0 1px;text-align:center;font-size:12px;height:26px;
}
div[class*='st-key-step_']{gap:0 !important;}
div[class*='st-key-step_'] button{
min-height:28px;height:28px;width:22px;min-width:22px;padding:0;font-size:12px;line-height:1;
}
div[class*='_dec_'] button{border-radius:6px 0 0 6px;}
div[class*='_inc_'] button{border-radius:0 6px 6px 0;}
div[class*='_bulk_'] button{min-height:26px;height:26px;padding:0 8px;font-size:12px;}
.st-key-grp_a{background:rgba(59,130,246,0.08);border:1.5px solid #3b82f6 !important;border-radius:10px;}
.st-key-grp_b{background:rgba(16,185,129,0.08);border:1.5px solid #10b981 !important;border-radius:10px;}
.st-key-grp_c{background:rgba(245,158,11,0.08);border:1.5px solid #f59e0b !important;border-radius:10px;}
</style>
""",
    unsafe_allow_html=True,
)

_THREAD_LOCAL = threading.local()
_LAST_RT_ERR = ""


def _get_session():
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.headers.update(
            {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
                "Accept-Language": "ja,en-US;q=0.9",
            }
        )
        _THREAD_LOCAL.session = sess
    return sess


@st.cache_data
def get_jpx_tickers():
    files = sorted(glob.glob("*.xls*") + glob.glob("*.csv"))
    if not files:
        st.warning("Excel/CSVがありません。")
        return pd.DataFrame()
    cols = ["コード", "銘柄名", "市場・商品区分"]
    for f in files:
        try:
            eng = "openpyxl" if f.endswith(".xlsx") else "xlrd"
            df = pd.read_csv(f) if f.endswith(".csv") else pd.read_excel(f, engine=eng)
            df.columns = df.columns.astype(str).str.strip()
            if all(c in df.columns for c in cols):
                s = df["コード"].astype(str).str.strip()
                df["コード"] = s.str.replace(r"\.0$", "", regex=True)
                m = "市場・商品区分"
                df = df[df[m].str.contains("プライム|スタンダード|グロース", na=False)]
                ng = "ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO"
                df = df[~df[m].str.contains(ng, na=False)]
                return df[cols].dropna(subset=["コード"]).drop_duplicates(subset=["コード"])
        except Exception:
            continue
    st.error("有効なJPX一覧がありません。")
    return pd.DataFrame()


@st.cache_data(ttl=3600, show_spinner=False)
def get_auto_tob_exclusions(day_str):
    """現在実施中のTOB・MBO銘柄コードを複数ソースから事前取得（監理・整理銘柄は除外しない）"""
    excluded = set()
    details = {}
    sess = _get_session()
    tob_kw = re.compile(r"(?:公開買付|ＴＯＢ|TOB|ＭＢＯ|MBO|完全子会社化|スクイーズアウト)")

    tob_sites = [
        ("https://tob-memo.com", r"[（\(]\s*([0-9][0-9A-Z]{3})\s*[）\)]"),
        ("https://maonline.jp", r"[＜<]\s*([0-9][0-9A-Z]{3})\s*[＞>]"),
    ]
    for url, pat in tob_sites:
        try:
            r = sess.get(url, timeout=5)
            if r.status_code == 200:
                r.encoding = r.apparent_encoding
                for m in re.finditer(pat, r.text):
                    c = m.group(1)
                    excluded.add(c)
                    details[c] = "TOB進行中リスト"
        except Exception:
            pass

    base_dt = datetime.datetime.strptime(day_str, "%Y-%m-%d").date()
    for d_off in range(6):
        dt_str = (base_dt - datetime.timedelta(days=d_off)).strftime("%Y%m%d")
        for page in range(1, 5):
            try:
                u = f"https://kabutan.jp{dt_str}&page={page}"
                r = sess.get(u, timeout=4)
                if r.status_code != 200:
                    break
                html = r.text
                rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S)
                found_row = False
                for row in rows:
                    cm = re.search(r"/stock/\?code=([0-9A-Z]{4})", row)
                    if cm:
                        found_row = True
                        code = cm.group(1)
                        plain = re.sub(r"<[^>]+>", " ", row)
                        if tob_kw.search(plain):
                            excluded.add(code)
                            details[code] = f"適時開示({dt_str[4:6]}/{dt_str[6:]})"
                if not found_row or "次のページ" not in html:
                    break
            except Exception:
                break
    return excluded, details


def get_price_limit(p):
    table = [
        (100, 30), (200, 50), (500, 80), (700, 100), (1000, 150),
        (1500, 300), (2000, 400), (3000, 500), (5000, 700), (7000, 1000),
        (10000, 1500), (15000, 3000), (20000, 4000), (30000, 5000), (50000, 7000),
        (70000, 10000), (100000, 15000), (150000, 30000), (200000, 40000), (300000, 50000),
        (500000, 70000), (700000, 100000), (1000000, 150000), (1500000, 300000), (2000000, 400000),
        (3000000, 500000), (5000000, 700000), (7000000, 1000000), (10000000, 1500000),
        (15000000, 3000000), (20000000, 4000000), (30000000, 5000000), (50000000, 7000000),
    ]
    return next((lim for price, lim in table if p < price), 10000000)


def _extract_yahoo_field(html, label):
    pat = rf">{label}<.*?</(?:dt|th)>\s*<dd[^>]*>(.*?)</dd>"
    m = re.search(pat, html, re.S)
    if m:
        plain = re.sub(r"<[^>]+>", " ", m.group(1))
        nm = re.search(r"([\d,]+(?:\.\d+)?)", plain)
        if nm:
            return float(nm.group(1).replace(",", ""))
    return None


def fetch_jp_realtime(code):
    global _LAST_RT_ERR
    try:
        time.sleep(0.1)
        url = f"https://yahoo.co.jp{code}.T"
        res = _get_session().get(url, timeout=5)
        if res.status_code != 200:
            _LAST_RT_ERR = f"HTTP {res.status_code}"
            return None
        html = res.text

        c_val = None
        for pat in [
            r'"price"\s*:\s*"?([\d,\.]+)"?',
            r'"regularMarketPrice"\s*:\s*\{\s*"raw"\s*:\s*([\d\.]+)',
            r'class=["\'][^"\']*PriceBoard__price[^"\']*["\'][^>]*>.*?<span[^>]*>([\d,\.]+)</span>',
        ]:
            mc = re.search(pat, html, re.S)
            if mc:
                c_val = float(mc.group(1).replace(",", ""))
                break

        o_val = None
        for pat in [
            r'"openPrice"\s*:\s*"?([\d,\.]+)"?',
            r'"regularMarketOpen"\s*:\s*\{\s*"raw"\s*:\s*([\d\.]+)',
        ]:
            mo = re.search(pat, html, re.S)
            if mo:
                o_val = float(mo.group(1).replace(",", ""))
                break
        if not o_val:
            o_val = _extract_yahoo_field(html, "始値")

        if c_val and o_val:
            return {"open": o_val, "close": c_val, "src": "Yahoo即時", "is_tob": False}
        else:
            _LAST_RT_ERR = f"パース失敗(c={c_val}, o={o_val})"
    except Exception as e:
        _LAST_RT_ERR = str(e)
    return None


def _clamp_pct(val):
    return round(min(99.0, max(0.1, float(val))), 2)


def _set_group_checks(key, state):
    for i in range(5):
        st.session_state[f"{key}_c{i}"] = state


def _step_value(state_key, delta):
    default_v = 10.0 if (state_key.endswith("_v0") or state_key.endswith("_v2") or state_key.endswith("_g2")) else 5.0
    cur = st.session_state.get(state_key, default_v)
    st.session_state[state_key] = _clamp_pct(cur + delta)


def _step_group_values(key, delta):
    for i in range(4):
        sk = f"{key}_v{i}"
        default_v = 10.0 if i in (0, 2) else 5.0
        st.session_state[sk] = _clamp_pct(st.session_state.get(sk, default_v) + delta)


def render_group(col, key, title, prev_lbl, use_default, defaults, dvals):
    rows = [
        (f"①{prev_lbl}比(±％)", dvals[0]),
        ("②順寄比(±％)", dvals[1]),
        ("③逆%→寄比%", dvals[2]),
        (f"④逆&{prev_lbl}比(±％)", dvals[3]),
    ]
    with col, st.container(border=True, key=f"grp_{key}"):
        with st.container(horizontal=True, vertical_alignment="center"):
            use = st.checkbox(title, value=use_default, key=f"use_{key}")
            st.button(
                "全ON", key=f"{key}_all_on", on_click=_set_group_checks, args=(key, True), disabled=not use,
            )
            st.button(
                "全OFF", key=f"{key}_all_off", on_click=_set_group_checks, args=(key, False), disabled=not use,
            )
            st.button(
                "−1%", key=f"{key}_bulk_dec", on_click=_step_group_values, args=(key, -1.0), disabled=not use,
            )
            st.button(
                "＋1%", key=f"{key}_bulk_inc", on_click=_step_group_values, args=(key, 1.0), disabled=not use,
            )
        chks, vals = [], []
        g2_val = 10.0
        for idx, (lbl, dval) in enumerate(rows):
            vkey = f"{key}_v{idx}"
            with st.container(
                horizontal=True, vertical_alignment="center", horizontal_alignment="distribute",
            ):
                c = st.checkbox(
                    lbl, value=defaults[idx], key=f"{key}_c{idx}", disabled=not use
                )
                chks.append(c)
                with st.container(
                    horizontal=True, vertical_alignment="center", key=f"step_{key}_{idx}",
                ):
                    if idx == 2:
                        gkey = f"{key}_g2"
                        st.button(
                            "−", key=f"{key}_gdec_2", on_click=_step_value, args=(gkey, -1.0), disabled=not use,
                        )
                        g2_val = st.number_input(
                            gkey, min_value=0.1, max_value=99.0, value=10.0, step=1.0, format="%g",
                            key=gkey, disabled=not use, label_visibility="collapsed", width=34,
                        )
                        st.button(
                            "＋", key=f"{key}_ginc_2", on_click=_step_value, args=(gkey, 1.0), disabled=not use,
                        )
                        st.markdown("<span style='margin:0 3px;font-size:12px;'>→</span>", unsafe_allow_html=True)
                    st.button(
                        "−", key=f"{key}_dec_{idx}", on_click=_step_value, args=(vkey, -1.0), disabled=not use,
                    )
                    v = st.number_input(
                        vkey, min_value=0.1, max_value=99.0, value=dval, step=1.0, format="%g",
                        key=vkey, disabled=not use, label_visibility="collapsed", width=34,
                    )
                    vals.append(v)
                    st.button(
                        "＋", key=f"{key}_inc_{idx}", on_click=_step_value, args=(vkey, 1.0), disabled=not use,
                    )
        c4 = st.checkbox("⑤S高/S安", value=defaults[4], key=f"{key}_c4", disabled=not use)
        chks.append(c4)
    return {"use": use, "chk": chks, "val": vals, "g2": g2_val}
url = f"https://yahoo.co.jp{code}.T"
