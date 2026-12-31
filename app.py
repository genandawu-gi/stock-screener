from concurrent.futures import ThreadPoolExecutor
import datetime
import glob
import json
import os
import re
import threading
import time
import numpy as np
import pandas as pd
import requests
import streamlit as st
import yfinance as yf

try:
    import jpholiday
except ImportError:
    jpholiday = None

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
div[class*='st-key-preset_'] button{min-height:28px;height:28px;padding:0 10px;font-size:12px;}
.st-key-grp_a{background:rgba(59,130,246,0.08);border:1.5px solid #3b82f6 !important;border-radius:10px;}
.st-key-grp_b{background:rgba(16,185,129,0.08);border:1.5px solid #10b981 !important;border-radius:10px;}
.st-key-grp_c{background:rgba(245,158,11,0.08);border:1.5px solid #f59e0b !important;border-radius:10px;}
</style>
""",
    unsafe_allow_html=True,
)

_THREAD_LOCAL = threading.local()
_LAST_RT_ERR = ""
_PRESET_FILE = "presets.json"

BUILTIN_PRESETS = {
    "デフォルト": {
        "a": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "b": {
            "use": True,
            "chk": [False, True, True, True, False],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "c": {
            "use": True,
            "chk": [False, True, True, True, False],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
    },
    "当日(C)のみ急動": {
        "a": {
            "use": False,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "b": {
            "use": False,
            "chk": [False, True, True, True, False],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "c": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
    },
    "2日連続(B+C)": {
        "a": {
            "use": False,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "b": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [8.0, 5.0, 8.0, 5.0],
            "g2": 8.0,
        },
        "c": {
            "use": True,
            "chk": [False, True, True, True, True],
            "val": [8.0, 5.0, 8.0, 5.0],
            "g2": 8.0,
        },
    },
    "3日連続(A+B+C)": {
        "a": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "b": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
        "c": {
            "use": True,
            "chk": [True, True, True, True, True],
            "val": [10.0, 5.0, 10.0, 5.0],
            "g2": 10.0,
        },
    },
}

def is_tse_business_day(dt_date):
    """東証の営業日判定（土日・年末年始12/31〜1/3・国民の祝日を除外）"""
    if dt_date.weekday() >= 5:
        return False
    if (dt_date.month == 12 and dt_date.day == 31) or (
        dt_date.month == 1 and dt_date.day in (1, 2, 3)
    ):
        return False
    if jpholiday is not None and jpholiday.is_holiday(dt_date):
        return False
    return True

def get_daily_reset_key(now_dt):
    """毎朝 8:30 を境にキャッシュキーを切り替える（8:30以前は前日扱い）"""
    if now_dt.time() < datetime.time(8, 30):
        base_date = now_dt.date() - datetime.timedelta(days=1)
        return f"{base_date.strftime('%Y-%m-%d')}_pre830"
    return f"{now_dt.date().strftime('%Y-%m-%d')}_post830"

def _read_presets_file():
    if os.path.exists(_PRESET_FILE):
        try:
            with open(_PRESET_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict):
                    return data
        except Exception:
            pass
    return {}

def _write_presets_file(slots):
    try:
        with open(_PRESET_FILE, "w", encoding="utf-8") as f:
            json.dump(slots, f, ensure_ascii=False, indent=2)
    except Exception as e:
        st.error(f"プリセット保存エラー: {e}")

def _apply_preset_dict(pdata):
    for k in ("a", "b", "c"):
        g = pdata[k]
        st.session_state[f"use_{k}"] = bool(g["use"])
        for i in range(5):
            st.session_state[f"{k}_c{i}"] = bool(g["chk"][i])
        for i in range(4):
            st.session_state[f"{k}_v{i}"] = float(g["val"][i])
        st.session_state[f"{k}_g2"] = float(g["g2"])

def _save_user_preset(slot_idx):
    slots = st.session_state.setdefault("user_presets", _read_presets_file())
    slots[str(slot_idx)] = {
        k: {
            "use": st.session_state.get(f"use_{k}", True),
            "chk": [st.session_state.get(f"{k}_c{i}", False) for i in range(5)],
            "val": [st.session_state.get(f"{k}_v{i}", 5.0) for i in range(4)],
            "g2": st.session_state.get(f"{k}_g2", 10.0),
        }
        for k in ("a", "b", "c")
    }
    _write_presets_file(slots)
    st.toast(f"「マイプリセット {slot_idx}」をファイルに永続保存しました")

def _load_user_preset(slot_idx):
    slots = st.session_state.setdefault("user_presets", _read_presets_file())
    pdata = slots.get(str(slot_idx))
    if pdata:
        _apply_preset_dict(pdata)
        st.toast(f"「マイプリセット {slot_idx}」を読み込みました")

def _get_session():
    sess = getattr(_THREAD_LOCAL, "session", None)
    if sess is None:
        sess = requests.Session()
        sess.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0"
            ),
            "Accept-Language": "ja,en-US;q=0.9",
        })
        _THREAD_LOCAL.session = sess
    return sess

@st.cache_data(persist="disk", show_spinner=False)
def get_jpx_tickers(reset_key=""):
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
                df["コード"] = (
                    df["コード"]
                    .astype(str)
                    .str.strip()
                    .str.replace(r"\.0$", "", regex=True)
                )
                m = "市場・商品区分"
                df = df[df[m].str.contains("プライム|スタンダード|グロース", na=False)]
                df = df[
                    ~df[m].str.contains(
                        "ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO", na=False
                    )
                ]
                return df[cols].dropna(subset=["コード"]).drop_duplicates(subset=["コード"])
        except Exception:
            continue
    st.error("有効なJPX一覧がありません。")
    return pd.DataFrame()

@st.cache_data(ttl=3600, show_spinner=False)
def get_auto_tob_exclusions(day_str, reset_key=""):
    excluded, details = set(), {}
    sess = _get_session()
    tob_kw = re.compile(r"(?:公開買付|ＴＯＢ|TOB|ＭＢＯ|MBO|スクイーズアウト)")
    sl = chr(47)
    try:
        r = sess.get("".join(["https:", sl, sl, "tob-memo", ".com"]), timeout=5)
        if r.status_code == 200:
            r.encoding = r.apparent_encoding
            for m in re.finditer(
                r"[（\(]\s*([0-9][0-9A-Z]{3})\s*[）\)]",
                r.text.split("TOB案件一覧を見る")[0],
            ):
                c = m.group(1)
                excluded.add(c)
                details[c] = "TOB進行中(TOBメモ)"
    except Exception:
        pass
    try:
        r = sess.get(
            "".join(["https:", sl, sl, "maonline", ".jp", sl, "tob_list"]),
            timeout=5,
        )
        if r.status_code == 200:
            r.encoding = r.apparent_encoding
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
                if any(k in row for k in ("買付中", "予定", "実施中")):
                    codes_in_row = re.findall(r"[＜<]\s*([0-9][0-9A-Z]{3})\s*[＞>]", row)
                    if codes_in_row:
                        tc = codes_in_row[-1]
                        excluded.add(tc)
                        details[tc] = "TOB進行中(MAonline)"
    except Exception:
        pass
    base_dt = datetime.datetime.strptime(day_str, "%Y-%m-%d").date()
    for d_off in range(8):
        dt_str = (base_dt - datetime.timedelta(days=d_off)).strftime("%Y%m%d")
        for page in range(1, 5):
            try:
                u = "".join([
                    "https:", sl, sl, "kabutan", ".jp", sl, "disclosures", sl,
                    f"?date={dt_str}&page={page}",
                ])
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
                        if tob_kw.search(re.sub(r"<[^>]+>", " ", row)):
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
        (70000, 10000), (100000, 15000), (150000, 30000), (200000, 40000),
        (300000, 50000), (500000, 70000), (700000, 100000), (1000000, 150000),
        (1500000, 300000), (2000000, 400000), (3000000, 500000), (5000000, 700000),
        (7000000, 1000000), (10000000, 1500000), (15000000, 3000000),
        (20000000, 4000000), (30000000, 5000000), (50000000, 7000000),
    ]
    return next((lim for price, lim in table if p < price), 10000000)

def _fetch_kabutan_quote(code, today_str=None):
    try:
        sl = chr(47)
        url = "".join(
            ["https:", sl, sl, "kabutan", ".jp", sl, "stock", sl, f"?code={code}"]
        )
        res = _get_session().get(url, timeout=5)
        if res.status_code != 200:
            return None
        html = res.text
        if today_str:
            md_slash = f"{int(today_str[5:7])}/{int(today_str[8:10])}"
            md_kanji = f"{int(today_str[5:7])}月{int(today_str[8:10])}日"
            if (
                (today_str not in html)
                and (md_slash not in html)
                and (md_kanji not in html)
            ):
                return None
        mc = re.search(
            r'<span class="kabuka">([\d,]+(?:\.\d+)?)円</span>', html
        )
        c_val = float(mc.group(1).replace(",", "")) if mc else None
        mo = re.search(
            r"<th[^>]*>始値</th>\s*<td[^>]*>([\d,]+(?:\.\d+)?)</td>", html, re.S
        )
        o_val = float(mo.group(1).replace(",", "")) if mo else c_val
        if c_val and o_val:
            return {"open": o_val, "close": c_val, "src": "株探確定"}
    except Exception:
        pass
    return None

def fetch_jp_realtime(code, today_str=None, strict_date=True):
    global _LAST_RT_ERR
    try:
        time.sleep(0.06)
        sl = chr(47)
        url = "".join(
            ["https:", sl, sl, "finance.", "yahoo.co.jp", sl, "quote", sl, f"{code}.T"]
        )
        res = _get_session().get(url, timeout=5)
        if res.status_code == 200:
            html = res.text
            date_ok = True
            if strict_date and today_str:
                md_str = f"{int(today_str[5:7])}/{int(today_str[8:10])}"
                if (today_str not in html) and (md_str not in html):
                    date_ok = False
            if date_ok:
                c_val = None
                for pat in (
                    r'"price"\s*:\s*"?([\d,\.]+)"?',
                    r'"regularMarketPrice"\s*:\s*\{\s*"raw"\s*:\s*([\d\.]+)',
                    r'class=["\'][^"\']*PriceBoard__price[^"\']*["\'][^>]*>.*?<span[^>]*>([\d,\.]+)</span>',
                ):
                    mc = re.search(pat, html, re.S)
                    if mc:
                        c_val = float(mc.group(1).replace(",", ""))
                        break
                o_val = None
                for pat in (
                    r'"openPrice"\s*:\s*"?([\d,\.]+)"?',
                    r'"regularMarketOpen"\s*:\s*\{\s*"raw"\s*:\s*([\d\.]+)',
                ):
                    mo = re.search(pat, html, re.S)
                    if mo:
                        o_val = float(mo.group(1).replace(",", ""))
                        break
                if not o_val:
                    m = re.search(
                        r">始値<.*?</(?:dt|th)>\s*<dd[^>]*>(.*?)</dd>", html, re.S
                    )
                    if m:
                        nm = re.search(
                            r"([\d,]+(?:\.\d+)?)", re.sub(r"<[^>]+>", " ", m.group(1))
                        )
                        if nm:
                            o_val = float(nm.group(1).replace(",", ""))
                if c_val and o_val:
                    return {"open": o_val, "close": c_val, "src": "Yahoo即時"}
        kb = _fetch_kabutan_quote(code, today_str)
        if kb:
            return kb
        _LAST_RT_ERR = "本日取引なし/取得不可"
    except Exception as e:
        _LAST_RT_ERR = str(e)
    return None

def _clamp_pct(val):
    return round(min(99.0, max(0.1, float(val))), 2)

def _set_group_checks(key, state):
    for i in range(5):
        st.session_state[f"{key}_c{i}"] = state

def _step_value(state_key, delta):
    dv = 10.0 if state_key.endswith(("_v0", "_v2", "_g2")) else 5.0
    st.session_state[state_key] = _clamp_pct(
        st.session_state.get(state_key, dv) + delta
    )

def _step_group_values(key, delta):
    for i in range(4):
        sk = f"{key}_v{i}"
        dv = 10.0 if i in (0, 2) else 5.0
        st.session_state[sk] = _clamp_pct(st.session_state.get(sk, dv) + delta)

def render_group(col, key, title, prev_lbl, use_default, defaults, dvals):
    rows = [
        (f"①{prev_lbl}比(±％)", dvals[0]),
        ("②順寄比(±％)", dvals[1]),
        ("③逆%→寄比%", dvals[2]),
        (f"④逆&{prev_lbl}比(±％)", dvals[3]),
    ]
    st.session_state.setdefault(f"use_{key}", use_default)
    for idx in range(4):
        st.session_state.setdefault(f"{key}_c{idx}", defaults[idx])
        st.session_state.setdefault(f"{key}_v{idx}", dvals[idx])
    st.session_state.setdefault(f"{key}_g2", 10.0)
    st.session_state.setdefault(f"{key}_c4", defaults[4])
    with col, st.container(border=True, key=f"grp_{key}"):
        with st.container(horizontal=True, vertical_alignment="center"):
            use = st.checkbox(title, key=f"use_{key}")
            st.button(
                "全ON",
                key=f"{key}_all_on",
                on_click=_set_group_checks,
                args=(key, True),
                disabled=not use,
            )
            st.button(
                "全OFF",
                key=f"{key}_all_off",
                on_click=_set_group_checks,
                args=(key, False),
                disabled=not use,
            )
            st.button(
                "−1%",
                key=f"{key}_bulk_dec",
                on_click=_step_group_values,
                args=(key, -1.0),
                disabled=not use,
            )
            st.button(
                "＋1%",
                key=f"{key}_bulk_inc",
                on_click=_step_group_values,
                args=(key, 1.0),
                disabled=not use,
            )
        chks, vals = [], []
        for idx, (lbl, _) in enumerate(rows):
            vkey = f"{key}_v{idx}"
            with st.container(
                horizontal=True,
                vertical_alignment="center",
                horizontal_alignment="distribute",
            ):
                chks.append(st.checkbox(lbl, key=f"{key}_c{idx}", disabled=not use))
                with st.container(
                    horizontal=True,
                    vertical_alignment="center",
                    key=f"step_{key}_{idx}",
                ):
                    if idx == 2:
                        gkey = f"{key}_g2"
                        st.button(
                            "−",
                            key=f"{key}_gdec_2",
                            on_click=_step_value,
                            args=(gkey, -1.0),
                            disabled=not use,
                        )
                        st.number_input(
                            gkey,
                            0.1,
                            99.0,
                            step=1.0,
                            format="%g",
                            key=gkey,
                            disabled=not use,
                            label_visibility="collapsed",
                            width=34,
                        )
                        st.button(
                            "＋",
                            key=f"{key}_ginc_2",
                            on_click=_step_value,
                            args=(gkey, 1.0),
                            disabled=not use,
                        )
                        st.markdown(
                            "<span style='margin:0 3px;font-size:12px;'>→</span>",
                            unsafe_allow_html=True,
                        )
                    st.button(
                        "−",
                        key=f"{key}_dec_{idx}",
                        on_click=_step_value,
                        args=(vkey, -1.0),
                        disabled=not use,
                    )
                    vals.append(
                        st.number_input(
                            vkey,
                            0.1,
                            99.0,
                            step=1.0,
                            format="%g",
                            key=vkey,
                            disabled=not use,
                            label_visibility="collapsed",
                            width=34,
                        )
                    )
                    st.button(
                        "＋",
                        key=f"{key}_inc_{idx}",
                        on_click=_step_value,
                        args=(vkey, 1.0),
                        disabled=not use,
                    )
        chks.append(st.checkbox("⑤S高/S安", key=f"{key}_c4", disabled=not use))
    return {
        "use": use,
        "chk": chks,
        "val": vals,
        "g2": st.session_state[f"{key}_g2"],
    }

def eval_group(cfg, prev_c, op, cl, is_up, tag, prev_lbl):
    f1, f2, f3, f4, f5 = cfg["chk"]
    if not cfg["use"] or not any(cfg["chk"]):
        return True, []
    if prev_c is None or op is None or cl is None or prev_c <= 0 or op <= 0:
        return False, []
    p1, p2, p3, p4 = cfg["val"]
    g2 = cfg["g2"]
    r_prev = (cl - prev_c) / prev_c
    r_open = (cl - op) / op
    r_gap = (op - prev_c) / prev_c
    gap_th = g2 / 100.0
    sgn = "+" if is_up else "-"
    conds, labels = [], []
    if is_up:
        if f1:
            conds.append(r_prev >= p1 / 100.0)
            labels.append(f"①{prev_lbl}比({sgn}{p1:g}%)")
        if f2:
            conds.append((op >= prev_c) and (r_open >= p2 / 100.0))
            labels.append(f"②GU/同寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((r_gap <= -gap_th) and (r_open >= p3 / 100.0))
            labels.append(f"③GD{g2:g}%寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op < prev_c) and (r_prev >= p4 / 100.0))
            labels.append(f"④GD{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl >= (prev_c + get_price_limit(prev_c) - 0.01))
            labels.append(f"⑤{tag}S高")
    else:
        if f1:
            conds.append(r_prev <= -p1 / 100.0)
            labels.append(f"①{prev_lbl}比({sgn}{p1:g}%)")
        if f2:
            conds.append((op <= prev_c) and (r_open <= -p2 / 100.0))
            labels.append(f"②GD/同寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((r_gap >= gap_th) and (r_open <= -p3 / 100.0))
            labels.append(f"③GU{g2:g}%寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op > prev_c) and (r_prev <= -p4 / 100.0))
            labels.append(f"④GU{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl <= (prev_c - get_price_limit(prev_c) + 0.01))
            labels.append(f"⑤{tag}S安")
    matched = [lb for r, lb in zip(conds, labels) if r]
    return bool(matched), matched

def _download_chunk(bcodes, period_str="10d"):
    tks = [f"{c}.T" for c in bcodes]
    try:
        d_day = yf.download(
            tks,
            period=period_str,
            interval="1d",
            group_by="ticker",
            progress=False,
            threads=False,
        )
    except Exception:
        return {}
    if d_day is None or d_day.empty:
        return {}
    multi_day = isinstance(d_day.columns, pd.MultiIndex)
    top_cols = set(d_day.columns.get_level_values(0)) if multi_day else set()
    out = {}
    for code in bcodes:
        ts = f"{code}.T"
        try:
            if multi_day and ts not in top_cols:
                continue
            df = (d_day[ts] if multi_day else d_day)[["Open", "Close"]].dropna(
                subset=["Close"]
            )
            if not df.empty:
                out[code] = (
                    df.index.strftime("%Y-%m-%d").tolist(),
                    df["Open"].to_numpy(dtype=np.float32),
                    df["Close"].to_numpy(dtype=np.float32),
                )
        except Exception:
            continue
    return out

def _fetch_yf_parallel(codes_tuple, period_str, msg_prefix):
    """チャンク分割（300件単位）＋欠損銘柄の自動リトライ（最大2回）付き一括取得"""
    codes = list(codes_tuple)
    chunk_size = 300
    chunks = [codes[i : i + chunk_size] for i in range(0, len(codes), chunk_size)]
    pbar, stxt = st.progress(0), st.empty()
    raw = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for idx, part in enumerate(
            ex.map(lambda c: _download_chunk(c, period_str), chunks), start=1
        ):
            raw.update(part)
            stxt.text(f"{msg_prefix} ({idx}/{len(chunks)})")
            pbar.progress(idx / len(chunks))

    for retry_idx in range(1, 3):
        missing = [c for c in codes if c not in raw]
        if not missing:
            break
        stxt.text(
            f"🔄 欠損 {len(missing)}銘柄を自動リトライ中... ({retry_idx}/2回目)"
        )
        time.sleep(0.5)
        retry_chunks = [
            missing[i : i + 150] for i in range(0, len(missing), 150)
        ]
        with ThreadPoolExecutor(max_workers=2) as ex:
            for part in ex.map(
                lambda c: _download_chunk(c, period_str), retry_chunks
            ):
                raw.update(part)

    pbar.empty()
    stxt.empty()
    return raw

@st.cache_data(persist="disk", show_spinner=False)
def get_market_bars(day_str, reset_key, phase_key, market_kw, codes_tuple):
    raw = _fetch_yf_parallel(
        codes_tuple, "10d", "📦 株価データ(直近10日足)を一括取得中..."
    )
    fixed = {}
    today_bars = {}
    for code, (dates, ops, cls) in raw.items():
        if dates[-1] >= day_str:
            today_bars[code] = (float(ops[-1]), float(cls[-1]))
            dates, ops, cls = dates[:-1], ops[:-1], cls[:-1]
        if len(cls) >= 3:
            fixed[code] = (
                float(cls[-3]),
                float(ops[-2]),
                float(cls[-2]),
                float(ops[-1]),
                float(cls[-1]),
            )
        elif len(cls) == 2:
            fixed[code] = (
                None,
                float(ops[-2]),
                float(cls[-2]),
                float(ops[-1]),
                float(cls[-1]),
            )
    return fixed, today_bars

def _render_result_table(title, df, csv_name):
    st.subheader(f"{title} — {len(df)}件")
    if not df.empty:
        st.dataframe(
            df,
            width="stretch",
            hide_index=True,
            height=(len(df) + 1) * 35 + 18,
        )
        st.download_button(
            f"📥 {title.split()[1]}CSV",
            df.to_csv(index=False).encode("utf-8-sig"),
            csv_name,
            "text/csv",
        )
    else:
        st.caption("該当なし")

def _execute_screening(
    target_df,
    kw,
    min_price,
    use_jp_rt,
    cfg_a,
    cfg_b,
    cfg_c,
    today_str,
    now_jst,
    reset_key,
):
    if target_df.empty:
        st.warning("対象銘柄が0件です。")
        return
    ua, ub, uc = (
        cfg["use"] and any(cfg["chk"]) for cfg in (cfg_a, cfg_b, cfg_c)
    )
    if not (ua or ub or uc):
        st.warning("条件を1つ以上チェックしてください。")
        return
    t0_sec = time.time()

    is_biz_day = is_tse_business_day(now_jst.date())
    is_closed_time = (not is_biz_day) or (now_jst.hour < 9)
    is_intraday = is_biz_day and (
        datetime.time(9, 0) <= now_jst.time() < datetime.time(15, 30)
    )
    is_today_after_close = is_biz_day and (
        now_jst.time() >= datetime.time(15, 30)
    )

    if is_closed_time and uc:
        st.warning(
            "⚠️ 休場日（土日祝・年末年始）または開場前（9:00前）のため、当日(C)のデータはまだ存在しません。「🇨(当日)」のチェックを外して実行してください。"
        )
    phase_key = (
        "intraday"
        if is_intraday
        else ("after_close" if is_today_after_close else "closed")
    )
    if is_intraday:
        mode_label = f"🟢 ザラ場リアルタイム（C = {today_str} 現在値）"
    elif is_today_after_close:
        mode_label = f"🔵 本日大引け確定（C = {today_str} 終値）"
    else:
        mode_label = "🌙 休場日・取引時間外（A・B確定足のみ）"

    target_codes = tuple(target_df["コード"].tolist())
    fixed_map, today_map = get_market_bars(
        today_str, reset_key, phase_key, kw, target_codes
    )
    if not fixed_map:
        st.error("株価データの取得に失敗しました。「🔄 再取得」をお試しください。")
        return
    yf_has_today = len(today_map) > 0
    only_c = uc and not (ua or ub)
    need_scrape = (
        uc and (not is_closed_time) and (use_jp_rt or is_today_after_close)
    )
    name_map = dict(zip(target_df["コード"], target_df["銘柄名"]))
    candidates = []
    for code in target_codes:
        hist = fixed_map.get(code)
        if hist is None:
            continue
        c3, o2, c2, o1, c1 = hist
        if (ua and c3 is None) or c1 <= min_price or c1 <= 0:
            continue
        o0, c0 = today_map.get(code, (None, None))
        dir_hits = {}
        for is_up in (True, False):
            ok_a, ma = (
                eval_group(cfg_a, c3, o2, c2, is_up, "2日前", "3日前")
                if ua
                else (True, [])
            )
            ok_b, mb = (
                eval_group(cfg_b, c2, o1, c1, is_up, "1日前", "2日前")
                if ub
                else (True, [])
            )
            if not (ok_a and ok_b):
                continue
            if (
                only_c
                and yf_has_today
                and not eval_group(cfg_c, c1, o0, c0, is_up, "当日", "前日")[0]
            ):
                continue
            dir_hits[is_up] = (ma, mb)
        if dir_hits:
            candidates.append({
                "code": code,
                "c3": c3,
                "c2": c2,
                "c1": c1,
                "o0": o0,
                "c0": c0,
                "dir_hits": dir_hits,
            })

    rt_map, rt_ok, rt_ng, rt_cached = {}, 0, 0, 0
    if need_scrape and candidates:
        rt_store = st.session_state.setdefault("rt_cache", {})
        now_ts = time.time()
        cache_ttl = 55 if is_intraday else 3600
        to_fetch = []
        for c in candidates:
            cd = c["code"]
            if is_today_after_close and c["o0"] is not None and c["c0"] is not None:
                continue
            hit = rt_store.get(cd)
            if hit and (now_ts - hit[0]) < cache_ttl:
                rt_map[cd] = hit[1]
                rt_cached += 1
            else:
                to_fetch.append(cd)
        if to_fetch:
            stxt = st.empty()
            stxt.text(
                f"② 候補 {len(to_fetch)}件の当日値を取得中... (キャッシュ:{rt_cached}件)"
            )
            with ThreadPoolExecutor(max_workers=4) as ex:
                for cd, rt in zip(
                    to_fetch,
                    ex.map(
                        lambda x: fetch_jp_realtime(
                            x, today_str, strict_date=is_intraday
                        ),
                        to_fetch,
                    ),
                ):
                    if rt:
                        if not is_intraday and rt["src"] == "Yahoo即時":
                            rt["src"] = "Yahoo確定"
                        rt_map[cd] = rt
                        rt_store[cd] = (time.time(), rt)
                        rt_ok += 1
                    else:
                        rt_ng += 1
            stxt.empty()

    failed_codes = [
        it["code"]
        for it in candidates
        if need_scrape and it["code"] not in rt_map and it["o0"] is None
    ]
    if uc and failed_codes and not is_closed_time:
        fallback_raw = _download_chunk(failed_codes, "1d")
        for it in candidates:
            cd = it["code"]
            if cd in fallback_raw and fallback_raw[cd][0][-1] >= today_str:
                it["o0"], it["c0"] = (
                    float(fallback_raw[cd][1][-1]),
                    float(fallback_raw[cd][2][-1]),
                )

    up_hits, dn_hits = [], []
    default_src = "20分遅" if is_intraday else "大引確定"
    for it in candidates:
        code = it["code"]
        o0, c0, src_tag = it["o0"], it["c0"], default_src
        if code in rt_map:
            o0, c0, src_tag = (
                rt_map[code]["open"],
                rt_map[code]["close"],
                rt_map[code]["src"],
            )
        has_today = (o0 is not None) and (c0 is not None)
        if uc and (not has_today or c0 <= min_price):
            continue
        c3, c2, c1 = it["c3"], it["c2"], it["c1"]
        for is_up, (ma, mb) in it["dir_hits"].items():
            ok_c, mc = (
                eval_group(cfg_c, c1, o0, c0, is_up, "当日", "前日")
                if uc
                else (True, [])
            )
            if not ok_c:
                continue
            row = {
                "コード": code,
                "銘柄名": name_map.get(code, ""),
                "取得": src_tag if has_today else "前日確定",
                "前日終値": round(c1, 1),
            }
            if ua and c3:
                row["2日前比(%)"] = round((c2 - c3) / c3 * 100, 2)
            if (ua or ub) and c2:
                row["1日前比(%)"] = round((c1 - c2) / c2 * 100, 2)
            if uc:
                row["現在値"] = round(c0, 1)
                row["当日比(%)"] = round((c0 - c1) / c1 * 100, 2)
                row["当日寄比(%)"] = round((c0 - o0) / o0 * 100, 2)
            if ua:
                row["合致A"] = ", ".join(ma)
            if ub:
                row["合致B"] = ", ".join(mb)
            if uc:
                row["合致C"] = ", ".join(mc)
            (up_hits if is_up else dn_hits).append(row)

    sort_col = "当日比(%)" if uc else ("1日前比(%)" if ub else "2日前比(%)")
    st.session_state["elapsed"] = time.time() - t0_sec
    st.session_state["cand_count"] = len(candidates)
    st.session_state["mode_label"] = mode_label
    st.session_state["rt_stats"] = (
        need_scrape,
        rt_ok,
        rt_ng,
        rt_cached,
        _LAST_RT_ERR,
    )
    st.session_state["last_run_time"] = now_jst.strftime("%H:%M:%S")
    st.session_state["up_df"] = (
        pd.DataFrame(up_hits).sort_values(by=sort_col, ascending=False)
        if up_hits
        else pd.DataFrame()
    )
    st.session_state["dn_df"] = (
        pd.DataFrame(dn_hits).sort_values(by=sort_col, ascending=True)
        if dn_hits
        else pd.DataFrame()
    )

st.session_state.setdefault("user_presets", _read_presets_file())
jst = datetime.timezone(datetime.timedelta(hours=9))
now_jst = datetime.datetime.now(jst)
today_str = now_jst.date().strftime("%Y-%m-%d")
reset_key = get_daily_reset_key(now_jst)

# 8:30を跨いでセッションが継続している場合も即時キャッシュを自動クリア
if st.session_state.get("last_reset_key") != reset_key:
    st.session_state["last_reset_key"] = reset_key
    st.session_state.pop("rt_cache", None)

jpx_df = get_jpx_tickers(reset_key)

with st.expander("⚙️ 条件・設定", expanded=True):
    c1_ui, c2_ui, c3_ui, c4_ui = st.columns([1.5, 1.2, 0.8, 0.7])
    market_opt = c1_ui.selectbox(
        "対象市場",
        [
            "東証全株式（プライム・スタンダード・グロース）",
            "プライムのみ",
            "スタンダードのみ",
            "グロースのみ",
        ],
    )
    rt_mode = c2_ui.selectbox(
        "取得方式", ["🔴 2段階（Yahoo即時）", "⚡ 一括（日足キャッシュ）"]
    )
    min_price = c3_ui.number_input("最低株価(円超)", min_value=0, value=100, step=10)
    with c4_ui:
        st.write("")
        if st.button("🔄 再取得"):
            get_jpx_tickers.clear()
            get_market_bars.clear()
            get_auto_tob_exclusions.clear()
            st.session_state.pop("rt_cache", None)
            st.toast("全キャッシュをクリアしました")

    t1_ui, t2_ui = st.columns([1.3, 2.4])
    auto_exclude_tob = t1_ui.checkbox(
        "🛡️ TOB/MBO銘柄を事前除外（監理・整理は残す）",
        value=True,
        help="TOB進行中リスト・直近の適時開示から公開買付(TOB)・MBOの被買収銘柄のみ事前除外します。",
    )
    manual_exclude_str = t2_ui.text_input(
        "手動除外コード（カンマ・スペース区切り）",
        value="",
        placeholder="例: 7203, 9984",
    )

    with st.container(
        horizontal=True, vertical_alignment="center", key="preset_bar"
    ):
        st.markdown("**📌 プリセット:**")
        for pname, pdata in BUILTIN_PRESETS.items():
            st.button(
                pname,
                key=f"preset_bi_{pname}",
                on_click=_apply_preset_dict,
                args=(pdata,),
            )
        st.markdown("｜")
        user_slots = st.session_state.get("user_presets", {})
        for s_idx in (1, 2, 3):
            has_saved = str(s_idx) in user_slots
            st.button(
                f"📂 読込{s_idx}" + ("●" if has_saved else ""),
                key=f"preset_uload_{s_idx}",
                on_click=_load_user_preset,
                args=(s_idx,),
                disabled=not has_saved,
                help=f"ファイル({_PRESET_FILE})からマイプリセット{s_idx}を呼び出します",
            )
            st.button(
                f"💾 保存{s_idx}",
                key=f"preset_usave_{s_idx}",
                on_click=_save_user_preset,
                args=(s_idx,),
                help=f"現在のA・B・Cの条件をファイル({_PRESET_FILE})に永続保存します",
            )

    use_jp_rt = "2段階" in rt_mode
    st.caption(
        "判定：上昇(+)・下落(-)を同時検索｜有効A・B・CのAND（各内：①〜⑤のOR）"
    )
    ga, gb, gc = st.columns(3)
    d_all = [10.0, 5.0, 10.0, 5.0]
    cfg_a = render_group(
        ga, "a", "🅰️(2日前)を有効にする", "3日前", True, [True, True, True, True, True], d_all
    )
    cfg_b = render_group(
        gb, "b", "🅱️(1日前)を有効にする", "2日前", True, [False, True, True, True, False], d_all
    )
    cfg_c = render_group(
        gc, "c", "🇨(当日)を有効にする", "前日", True, [False, True, True, True, False], d_all
    )

auto_excl_set, auto_excl_details = (
    get_auto_tob_exclusions(today_str, reset_key) if auto_exclude_tob else (set(), {})
)
manual_excl_set = {
    c.strip().upper()
    for c in re.split(r"[,\s、]+", manual_exclude_str)
    if c.strip()
}
all_excl_set = auto_excl_set | manual_excl_set

target_df, kw, excluded_hit_count = pd.DataFrame(), "", 0
if not jpx_df.empty:
    m_keys = ["プライム", "スタンダード", "グロース"]
    kw = next((k for k in m_keys if f"{k}のみ" in market_opt), "|".join(m_keys))
    sub_df = jpx_df[jpx_df["市場・商品区分"].str.contains(kw, na=False)]
    if all_excl_set:
        is_excl = sub_df["コード"].isin(all_excl_set)
        excluded_hit_count = int(is_excl.sum())
        target_df = sub_df[~is_excl]
    else:
        target_df = sub_df

excl_caption = (
    f" ｜ 事前除外: {excluded_hit_count}銘柄（TOB/MBO検知:{len(auto_excl_set)} /"
    f" 手動:{len(manual_excl_set)}）"
    if (auto_exclude_tob or manual_excl_set)
    else ""
)
st.caption(
    f"対象：{len(target_df):,}銘柄（{min_price}円超）{excl_caption}"
)
if auto_exclude_tob and excluded_hit_count > 0:
    with st.expander(
        f"🛡️ 事前除外されたTOB/MBO銘柄を確認（{excluded_hit_count}件）",
        expanded=False,
    ):
        excl_rows = jpx_df[jpx_df["コード"].isin(all_excl_set)].copy()
        excl_rows["除外理由"] = excl_rows["コード"].map(
            lambda c: "手動指定"
            if c in manual_excl_set
            else auto_excl_details.get(c, "TOB/MBO")
        )
        st.dataframe(excl_rows, width="stretch", hide_index=True)

b_col1, b_col2 = st.columns([3.2, 1.0], vertical_alignment="center")
manual_run = b_col1.button(
    "🚀 スクリーニング開始", type="primary", width="stretch"
)
auto_reload = b_col2.toggle(
    "⏱️ 1分ごとに自動更新",
    value=False,
    help="ザラ場中（9:00〜15:30）に60秒ごとに自動で最新株価を取得して更新します",
)

if manual_run:
    _execute_screening(
        target_df,
        kw,
        min_price,
        use_jp_rt,
        cfg_a,
        cfg_b,
        cfg_c,
        today_str,
        now_jst,
        reset_key,
    )

@st.fragment(run_every=60 if auto_reload else None)
def _live_result_section():
    cur_jst = datetime.datetime.now(jst)
    cur_reset_key = get_daily_reset_key(cur_jst)
    is_market_open = is_tse_business_day(cur_jst.date()) and (
        datetime.time(9, 0) <= cur_jst.time() < datetime.time(15, 30)
    )
    if auto_reload:
        if is_market_open:
            _execute_screening(
                target_df,
                kw,
                min_price,
                use_jp_rt,
                cfg_a,
                cfg_b,
                cfg_c,
                cur_jst.date().strftime("%Y-%m-%d"),
                cur_jst,
                cur_reset_key,
            )
        else:
            st.info(
                f"⏸️ 現在は休場日または取引時間外（{cur_jst.strftime('%H:%M')}）のため、自動更新は一時停止中です（営業日 9:00〜15:30に自動再開）。"
            )
    if "up_df" in st.session_state:
        el = st.session_state.get("elapsed", 0)
        cc = st.session_state.get("cand_count", 0)
        t_str = st.session_state.get("last_run_time", "")
        m_lbl = st.session_state.get("mode_label", "")
        ran_rt, ok_n, ng_n, ch_n, err_msg = st.session_state.get(
            "rt_stats", (False, 0, 0, 0, "")
        )
        rt_txt = (
            f" / 即時 新規:{ok_n} 失敗:{ng_n} 再利用:{ch_n}" if ran_rt else ""
        )
        if ran_rt and ng_n > 0 and err_msg:
            rt_txt += f" [{err_msg}]"
        up_df, dn_df = st.session_state["up_df"], st.session_state["dn_df"]
        st.success(
            f"完了 [{t_str}] ｜ {m_lbl}（{el:.1f}秒 / 候補:{cc}{rt_txt}）"
            f" **上昇 {len(up_df)}件 / 下落 {len(dn_df)}件**"
        )
        _render_result_table("📈 上昇 (+)", up_df, "tse_up.csv")
        _render_result_table("📉 下落 (-)", dn_df, "tse_down.csv")

_live_result_section()
