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

BUILTIN_PRESETS = {
    "デフォルト": {
        "a": {"use": True, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "b": {"use": True, "chk": [False, True, True, True, False], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "c": {"use": True, "chk": [False, True, True, True, False], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
    },
    "当日(C)のみ急動": {
        "a": {"use": False, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "b": {"use": False, "chk": [False, True, True, True, False], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "c": {"use": True, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
    },
    "2日連続(B+C)": {
        "a": {"use": False, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "b": {"use": True, "chk": [True, True, True, True, True], "val": [8.0, 5.0, 8.0, 5.0], "g2": 8.0},
        "c": {"use": True, "chk": [False, True, True, True, True], "val": [8.0, 5.0, 8.0, 5.0], "g2": 8.0},
    },
    "3日連続(A+B+C)": {
        "a": {"use": True, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "b": {"use": True, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
        "c": {"use": True, "chk": [True, True, True, True, True], "val": [10.0, 5.0, 10.0, 5.0], "g2": 10.0},
    },
}


def _apply_preset_dict(pdata):
    for k in ("a", "b", "c"):
        g = pdata[k]
        st.session_state[f"use_{k}"] = bool(g["use"])
        for i in range(5):
            st.session_state[f"{k}_c{i}"] = bool(g["chk"][i])
        for i in range(4):
            st.session_state[f"{k}_v{i}"] = float(g["val"][i])
        st.session_state[f"{k}_g2"] = float(g["g2"])


def _capture_current_preset():
    out = {}
    for k in ("a", "b", "c"):
        out[k] = {
            "use": st.session_state.get(f"use_{k}", True),
            "chk": [st.session_state.get(f"{k}_c{i}", False) for i in range(5)],
            "val": [st.session_state.get(f"{k}_v{i}", 5.0) for i in range(4)],
            "g2": st.session_state.get(f"{k}_g2", 10.0),
        }
    return out


def _save_user_preset(slot_idx):
    slots = st.session_state.setdefault("user_presets", {})
    slots[slot_idx] = _capture_current_preset()
    st.toast(f"現在の条件を「マイプリセット {slot_idx}」に保存しました")


def _load_user_preset(slot_idx):
    slots = st.session_state.get("user_presets", {})
    if slot_idx in slots:
        _apply_preset_dict(slots[slot_idx])
        st.toast(f"「マイプリセット {slot_idx}」を読み込みました")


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
    """現在実施中のTOB・MBO対象銘柄のみ事前除外（買い手企業や単なる子会社再編の誤除外を防止）"""
    excluded = set()
    details = {}
    sess = _get_session()
    tob_kw = re.compile(r"(?:公開買付|ＴＯＢ|TOB|ＭＢＯ|MBO|スクイーズアウト)")
    sl = chr(47)

    try:
        u1 = "".join(["https:", sl, sl, "tob-memo", ".com"])
        r = sess.get(u1, timeout=5)
        if r.status_code == 200:
            r.encoding = r.apparent_encoding
            sec = r.text.split("TOB案件一覧を見る")[0]
            for m in re.finditer(r"[（\(]\s*([0-9][0-9A-Z]{3})\s*[）\)]", sec):
                c = m.group(1)
                excluded.add(c)
                details[c] = "TOB進行中(TOBメモ)"
    except Exception:
        pass

    try:
        u2 = "".join(["https:", sl, sl, "maonline", ".jp", sl, "tob_list"])
        r = sess.get(u2, timeout=5)
        if r.status_code == 200:
            r.encoding = r.apparent_encoding
            rows = re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, re.S)
            for row in rows:
                if any(k in row for k in ("買付中", "予定", "実施中")):
                    codes_in_row = re.findall(r"[＜<]\s*([0-9][0-9A-Z]{3})\s*[＞>]", row)
                    if codes_in_row:
                        target_c = codes_in_row[-1]
                        excluded.add(target_c)
                        details[target_c] = "TOB進行中(MAonline)"
    except Exception:
        pass

    base_dt = datetime.datetime.strptime(day_str, "%Y-%m-%d").date()
    for d_off in range(8):
        dt_str = (base_dt - datetime.timedelta(days=d_off)).strftime("%Y%m%d")
        for page in range(1, 5):
            try:
                u3 = "".join(
                    ["https:", sl, sl, "kabutan", ".jp", sl, "disclosures", sl, f"?date={dt_str}&page={page}"]
                )
                r = sess.get(u3, timeout=4)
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
        (3000000, 500000), (5000000, 700000), (7000000, 1000000), (10000000, 1500000), (15000000, 3000000),
        (20000000, 4000000), (30000000, 5000000), (50000000, 7000000),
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


def fetch_jp_realtime(code, today_str=None):
    """Yahoo!ファイナンスから即時株価を取得（特別気配・S高張り付き未寄付きも救済）"""
    global _LAST_RT_ERR
    try:
        time.sleep(0.08)
        sl = chr(47)
        url = "".join(["https:", sl, sl, "finance.", "yahoo.co.jp", sl, "quote", sl, f"{code}.T"])
        res = _get_session().get(url, timeout=5)
        if res.status_code != 200:
            _LAST_RT_ERR = f"HTTP {res.status_code}"
            return None
        html = res.text

        if today_str:
            md_str = f"{int(today_str[5:7])}/{int(today_str[8:10])}"
            if (today_str not in html) and (md_str not in html):
                _LAST_RT_ERR = "本日取引なし"
                return None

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

        if c_val and not o_val:
            o_val = c_val

        if c_val and o_val:
            return {"open": o_val, "close": c_val, "src": "Yahoo即時", "is_tob": False}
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
    default_v = (
        10.0
        if (state_key.endswith("_v0") or state_key.endswith("_v2") or state_key.endswith("_g2"))
        else 5.0
    )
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
    if f"use_{key}" not in st.session_state:
        st.session_state[f"use_{key}"] = use_default
    for idx in range(4):
        if f"{key}_c{idx}" not in st.session_state:
            st.session_state[f"{key}_c{idx}"] = defaults[idx]
        if f"{key}_v{idx}" not in st.session_state:
            st.session_state[f"{key}_v{idx}"] = dvals[idx]
    if f"{key}_g2" not in st.session_state:
        st.session_state[f"{key}_g2"] = 10.0
    if f"{key}_c4" not in st.session_state:
        st.session_state[f"{key}_c4"] = defaults[4]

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
                c = st.checkbox(lbl, key=f"{key}_c{idx}", disabled=not use)
                chks.append(c)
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
                            min_value=0.1,
                            max_value=99.0,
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
                    v = st.number_input(
                        vkey,
                        min_value=0.1,
                        max_value=99.0,
                        step=1.0,
                        format="%g",
                        key=vkey,
                        disabled=not use,
                        label_visibility="collapsed",
                        width=34,
                    )
                    vals.append(v)
                    st.button(
                        "＋",
                        key=f"{key}_inc_{idx}",
                        on_click=_step_value,
                        args=(vkey, 1.0),
                        disabled=not use,
                    )

        c4 = st.checkbox("⑤S高/S安", key=f"{key}_c4", disabled=not use)
        chks.append(c4)
        return {"use": use, "chk": chks, "val": vals, "g2": st.session_state[f"{key}_g2"]}


def eval_group(cfg, prev_c, op, cl, is_up, tag, prev_lbl):
    f1, f2, f3, f4, f5 = cfg["chk"]
    if not cfg["use"] or not (f1 or f2 or f3 or f4 or f5):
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
        g_txt, r_txt, s_txt = "GU/同", "GD", f"{tag}S高"
        if f1:
            conds.append(r_prev >= p1 / 100.0)
            labels.append(f"①{prev_lbl}比({sgn}{p1:g}%)")
        if f2:
            conds.append((op >= prev_c) and (r_open >= p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((r_gap <= -gap_th) and (r_open >= p3 / 100.0))
            labels.append(f"③{r_txt}{g2:g}%寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op < prev_c) and (r_prev >= p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl >= (prev_c + get_price_limit(prev_c) - 0.01))
            labels.append(f"⑤{s_txt}")
    else:
        g_txt, r_txt, s_txt = "GD/同", "GU", f"{tag}S安"
        if f1:
            conds.append(r_prev <= -p1 / 100.0)
            labels.append(f"①{prev_lbl}比({sgn}{p1:g}%)")
        if f2:
            conds.append((op <= prev_c) and (r_open <= -p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((r_gap >= gap_th) and (r_open <= -p3 / 100.0))
            labels.append(f"③{r_txt}{g2:g}%寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op > prev_c) and (r_prev <= -p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl <= (prev_c - get_price_limit(prev_c) + 0.01))
            labels.append(f"⑤{s_txt}")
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
            df = (d_day[ts] if multi_day else d_day)[["Open", "Close"]].dropna(subset=["Close"])
            if df.empty:
                continue
            out[code] = (
                df.index.strftime("%Y-%m-%d").tolist(),
                df["Open"].to_numpy(dtype=float),
                df["Close"].to_numpy(dtype=float),
            )
        except Exception:
            continue
    return out


@st.cache_data(persist="disk", show_spinner=False)
def get_fixed_history(day_str, market_kw, codes_tuple):
    codes = list(codes_tuple)
    bsz = 1000
    chunks = [codes[i : i + bsz] for i in range(0, len(codes), bsz)]
    pbar, stxt = st.progress(0), st.empty()
    raw = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for idx, part in enumerate(ex.map(lambda c: _download_chunk(c, "10d"), chunks), start=1):
            raw.update(part)
            stxt.text(f"📦 初回のみ過去確定足(3日前〜前日)を取得中... ({idx}/{len(chunks)})")
            pbar.progress(idx / len(chunks))
    pbar.empty()
    stxt.empty()
    fixed = {}
    for code, (dates, ops, cls) in raw.items():
        if dates[-1] >= day_str:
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
    return fixed


@st.cache_data(ttl=600, show_spinner=False)
def get_today_quotes(day_str, market_kw, codes_tuple):
    codes = list(codes_tuple)
    bsz = 1000
    chunks = [codes[i : i + bsz] for i in range(0, len(codes), bsz)]
    pbar, stxt = st.progress(0), st.empty()
    raw = {}
    with ThreadPoolExecutor(max_workers=4) as ex:
        for idx, part in enumerate(ex.map(lambda c: _download_chunk(c, "1d"), chunks), start=1):
            raw.update(part)
            stxt.text(f"⚡ 当日足(1日分のみ)を取得中... ({idx}/{len(chunks)})")
            pbar.progress(idx / len(chunks))
    pbar.empty()
    stxt.empty()
    today_map = {}
    for code, (dates, ops, cls) in raw.items():
        if dates[-1] >= day_str:
            today_map[code] = (float(ops[-1]), float(cls[-1]))
    return today_map


jpx_df = get_jpx_tickers()
jst = datetime.timezone(datetime.timedelta(hours=9))
now_jst = datetime.datetime.now(jst)
today_str = now_jst.date().strftime("%Y-%m-%d")

with st.expander("⚙️ 条件・設定", expanded=True):
    c1_ui, c2_ui, c3_ui, c4_ui = st.columns([1.5, 1.2, 0.8, 0.7])
    markets = [
        "東証全株式（プライム・スタンダード・グロース）",
        "プライムのみ",
        "スタンダードのみ",
        "グロースのみ",
    ]
    market_opt = c1_ui.selectbox("対象市場", markets)
    modes = ["🔴 2段階（Yahoo即時）", "⚡ 一括（日足キャッシュ）"]
    rt_mode = c2_ui.selectbox("取得方式", modes)
    min_price = c3_ui.number_input("最低株価(円超)", min_value=0, value=100, step=10)
    with c4_ui:
        st.write("")
        if st.button("🔄 再取得"):
            get_fixed_history.clear()
            get_today_quotes.clear()
            get_auto_tob_exclusions.clear()
            st.session_state.pop("rt_cache", None)
            st.toast("確定足・当日足・即時・TOB除外キャッシュをクリアしました")

    t1_ui, t2_ui = st.columns([1.3, 2.4])
    auto_exclude_tob = t1_ui.checkbox(
        "🛡️ TOB/MBO銘柄を事前除外（監理・整理は残す）",
        value=True,
        help="TOB進行中リスト・直近の適時開示から公開買付(TOB)・MBOの被買収銘柄のみ事前除外します。監理・整理銘柄は対象に残ります。",
    )
    manual_exclude_str = t2_ui.text_input(
        "手動除外コード（カンマ・スペース区切り）",
        value="",
        placeholder="例: 7203, 9984（個別に弾きたいコードがあれば入力）",
    )

    # --- 検索プリセットバー（内蔵4種＋マイプリセット3枠） ---
    with st.container(horizontal=True, vertical_alignment="center", key="preset_bar"):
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
            has_saved = s_idx in user_slots
            st.button(
                f"📂 読込{s_idx}" + ("●" if has_saved else ""),
                key=f"preset_uload_{s_idx}",
                on_click=_load_user_preset,
                args=(s_idx,),
                disabled=not has_saved,
                help=f"マイプリセット{s_idx}を呼び出します",
            )
            st.button(
                f"💾 保存{s_idx}",
                key=f"preset_usave_{s_idx}",
                on_click=_save_user_preset,
                args=(s_idx,),
                help=f"現在のA・B・Cの条件を枠{s_idx}に記憶します",
            )

    use_jp_rt = "2段階" in rt_mode
    st.caption("判定：上昇(+)・下落(-)を同時検索｜有効A・B・CのAND（各内：①〜⑤のOR）")

    ga, gb, gc = st.columns(3)
    chks_a = [True, True, True, True, True]
    chks_bc = [False, True, True, True, False]
    d_all = [10.0, 5.0, 10.0, 5.0]
    cfg_a = render_group(ga, "a", "🅰️(2日前)を有効にする", "3日前", True, chks_a, d_all)
    cfg_b = render_group(gb, "b", "🅱️(1日前)を有効にする", "2日前", True, chks_bc, d_all)
    cfg_c = render_group(gc, "c", "🇨(当日)を有効にする", "前日", True, chks_bc, d_all)

auto_excl_set, auto_excl_details = (
    get_auto_tob_exclusions(today_str) if auto_exclude_tob else (set(), {})
)
manual_excl_set = {
    c.strip().upper() for c in re.split(r"[,\s、]+", manual_exclude_str) if c.strip()
}
all_excl_set = auto_excl_set | manual_excl_set

target_df = pd.DataFrame()
kw = ""
excluded_hit_count = 0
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
    f" ｜ 事前除外: {excluded_hit_count}銘柄（TOB/MBO検知:{len(auto_excl_set)} / 手動:{len(manual_excl_set)}）"
    if (auto_exclude_tob or manual_excl_set)
    else ""
)
st.caption(f"対象：{len(target_df):,}銘柄（{min_price}円超）{excl_caption}")

if auto_exclude_tob and excluded_hit_count > 0:
    with st.expander(f"🛡️ 事前除外されたTOB/MBO銘柄を確認（{excluded_hit_count}件）", expanded=False):
        excl_rows = jpx_df[jpx_df["コード"].isin(all_excl_set)].copy()
        excl_rows["除外理由"] = excl_rows["コード"].map(
            lambda c: "手動指定" if c in manual_excl_set else auto_excl_details.get(c, "TOB/MBO")
        )
        st.dataframe(excl_rows, width="stretch", hide_index=True)

if st.button("🚀 スクリーニング開始", type="primary", width="stretch"):
    if target_df.empty:
        st.warning("対象銘柄が0件です。")
        st.stop()
    ua = cfg_a["use"] and any(cfg_a["chk"])
    ub = cfg_b["use"] and any(cfg_b["chk"])
    uc = cfg_c["use"] and any(cfg_c["chk"])
    if not (ua or ub or uc):
        st.warning("条件を1つ以上チェックしてください。")
        st.stop()

    t0_sec = time.time()
    is_closed_time = (now_jst.weekday() >= 5) or (now_jst.hour < 9)
    if is_closed_time and uc:
        st.warning(
            "⚠️ 休場日または開場前（9:00前）のため、当日(C)のデータはまだ存在しません。"
            "休場日に分析する場合は「🇨(当日)」のチェックを外して実行してください。"
        )

    only_c = uc and (not ua) and (not ub)
    target_codes = tuple(target_df["コード"].tolist())
    fixed_map = get_fixed_history(today_str, kw, target_codes)
    today_map = {}
    if uc and (not is_closed_time):
        today_map = get_today_quotes(today_str, kw, target_codes)
    yf_has_today = len(today_map) > 0
    direct_to_kabutan = uc and use_jp_rt and (not is_closed_time) and ((not only_c) or (not yf_has_today))

    if only_c and use_jp_rt and yf_has_today:
        st.info("ℹ️ 当日(C)のみ有効のため、当日足(1d)キャッシュで高速スキャンします。")
    elif only_c and use_jp_rt and (not yf_has_today) and (not is_closed_time):
        st.info("ℹ️ yfinanceに当日足が未反映のため、Yahoo即時データから直接取得します。")

    name_map = dict(zip(target_df["コード"], target_df["銘柄名"]))
    candidates = []
    for code in target_codes:
        hist = fixed_map.get(code)
        if hist is None:
            continue
        c3, o2, c2, o1, c1 = hist
        if ua and c3 is None:
            continue
        if c1 <= min_price or c1 <= 0:
            continue
        td = today_map.get(code)
        has_today = td is not None
        o0, c0 = td if has_today else (None, None)
        dir_hits = {}
        for is_up in (True, False):
            ok_a, ma = (
                eval_group(cfg_a, c3, o2, c2, is_up, "2日前", "3日前") if ua else (True, [])
            )
            ok_b, mb = (
                eval_group(cfg_b, c2, o1, c1, is_up, "1日前", "2日前") if ub else (True, [])
            )
            if not (ok_a and ok_b):
                continue
            if only_c and yf_has_today:
                if not eval_group(cfg_c, c1, o0, c0, is_up, "当日", "前日")[0]:
                    continue
            dir_hits[is_up] = (ma, mb)
        if not dir_hits:
            continue
        candidates.append(
            {
                "code": code,
                "c3": c3,
                "c2": c2,
                "c1": c1,
                "o0": o0,
                "c0": c0,
                "has_today": has_today,
                "dir_hits": dir_hits,
            }
        )

    rt_map = {}
    rt_ok, rt_ng, rt_cached = 0, 0, 0
    if direct_to_kabutan and candidates:
        rt_store = st.session_state.setdefault("rt_cache", {})
        now_ts = time.time()
        to_fetch = []
        for c in candidates:
            cd = c["code"]
            hit = rt_store.get(cd)
            if hit and (now_ts - hit[0]) < 60:
                rt_map[cd] = hit[1]
                rt_cached += 1
            else:
                to_fetch.append(cd)
        if to_fetch:
            stxt = st.empty()
            stxt.text(f"② 候補 {len(to_fetch)}件のみ即時取得中... (キャッシュ:{rt_cached}件)")
            with ThreadPoolExecutor(max_workers=4) as ex:
                for cd, rt in zip(to_fetch, ex.map(lambda x: fetch_jp_realtime(x, today_str), to_fetch)):
                    if rt:
                        rt_map[cd] = rt
                        rt_store[cd] = (time.time(), rt)
                        rt_ok += 1
                    else:
                        rt_ng += 1
            stxt.empty()

    failed_codes = [
        it["code"] for it in candidates if direct_to_kabutan and it["code"] not in rt_map
    ]
    if uc and failed_codes and (not is_closed_time):
        fallback_raw = _download_chunk(failed_codes, "1d")
        for it in candidates:
            cd = it["code"]
            if cd in fallback_raw:
                dates, ops, cls = fallback_raw[cd]
                if dates[-1] >= today_str:
                    it["o0"], it["c0"] = float(ops[-1]), float(cls[-1])
                    it["has_today"] = True

    up_hits, dn_hits = [], []
    for it in candidates:
        code = it["code"]
        o0, c0 = it["o0"], it["c0"]
        has_today, src_tag = it["has_today"], "20分遅"
        if code in rt_map:
            rt = rt_map[code]
            if auto_exclude_tob and rt.get("is_tob"):
                continue
            o0, c0, src_tag, has_today = rt["open"], rt["close"], rt["src"], True
        if uc and ((not has_today) or (c0 is not None and c0 <= min_price)):
            continue
        c3, c2, c1 = it["c3"], it["c2"], it["c1"]
        for is_up, (ma, mb) in it["dir_hits"].items():
            ok_c, mc = (
                eval_group(cfg_c, c1, o0, c0, is_up, "当日", "前日") if uc else (True, [])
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
                row["現在値"] = round(c0, 1) if c0 is not None else None
                row["当日比(%)"] = round((c0 - c1) / c1 * 100, 2) if c0 is not None else None
                row["当日寄比(%)"] = (
                    round((c0 - o0) / o0 * 100, 2) if (c0 is not None and o0) else None
                )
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
    st.session_state["rt_stats"] = (direct_to_kabutan, rt_ok, rt_ng, rt_cached, _LAST_RT_ERR)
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

if "up_df" in st.session_state:
    el = st.session_state.get("elapsed", 0)
    cc = st.session_state.get("cand_count", 0)
    stats = st.session_state.get("rt_stats", (False, 0, 0, 0, ""))
    ran_rt, ok_n, ng_n, ch_n = stats[:4]
    err_msg = stats[4] if len(stats) > 4 else ""
    rt_txt = f" / 即時 新規:{ok_n} 失敗:{ng_n} 再利用:{ch_n}" if ran_rt else ""
    if ran_rt and ng_n > 0 and err_msg:
        rt_txt += f" [{err_msg}]"
    up_df = st.session_state["up_df"]
    dn_df = st.session_state["dn_df"]
    st.success(
        f"完了（{el:.1f}秒 / 候補:{cc}{rt_txt}） "
        f"**上昇 {len(up_df)}件 / 下落 {len(dn_df)}件**"
    )
    st.subheader(f"📈 上昇 (+) — {len(up_df)}件")
    if not up_df.empty:
        up_h = (len(up_df) + 1) * 35 + 18
        st.dataframe(up_df, width="stretch", hide_index=True, height=up_h)
        up_csv = up_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("📥 上昇CSV", up_csv, "tse_up.csv", "text/csv")
    else:
        st.caption("該当なし")
    st.subheader(f"📉 下落 (-) — {len(dn_df)}件")
    if not dn_df.empty:
        dn_h = (len(dn_df) + 1) * 35 + 18
        st.dataframe(dn_df, width="stretch", hide_index=True, height=dn_h)
        dn_csv = dn_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("📥 下落CSV", dn_csv, "tse_down.csv", "text/csv")
    else:
        st.caption("該当なし")
