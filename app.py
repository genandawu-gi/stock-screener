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
    div[data-testid='stNumberInput']{max-width:74px;}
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
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/124.0.0.0",
        "Accept-Language": "ja,en-US;q=0.9",
    }
    try:
        time.sleep(0.3)
        base = "https://kabutan.jp"
        res = requests.get(
            base + "/stock/",
            params={"code": code},
            headers=headers,
            timeout=5,
        )
        if res.status_code != 200:
            return None
        soup = BeautifulSoup(res.text, "html.parser")
        c_el = soup.select_one("span.kabuka")
        c_val = _num(c_el.get_text()) if c_el else None
        o_val = None
        for th in soup.find_all("th"):
            if th.get_text(strip=True) == "始値":
                td = th.find_next_sibling("td")
                o_val = _num(td.get_text(" ", strip=True) if td else "")
                break
        if c_val and o_val:
            return {"open": o_val, "close": c_val, "src": "株探即時"}
    except Exception:
        pass
    return None
def _clamp_pct(val):
    return round(min(100.0, max(0.1, float(val))), 2)


def _set_group_checks(key, state):
    for i in range(4):
        st.session_state[f"{key}_c{i}"] = state


def _step_value(state_key, delta):
    cur = st.session_state.get(state_key, 5.0)
    st.session_state[state_key] = _clamp_pct(cur + delta)


def _step_group_values(key, delta):
    for i in range(3):
        sk = f"{key}_v{i}"
        st.session_state[sk] = _clamp_pct(st.session_state.get(sk, 5.0) + delta)


def render_group(col, key, title, prev_lbl, use_default, defaults, dvals):
    rows = [
        ("②順寄比(±％)", dvals[0]),
        ("③逆寄比(±％)", dvals[1]),
        (f"④逆&{prev_lbl}比(±％)", dvals[2]),
    ]
    with col, st.container(border=True, key=f"grp_{key}"):
        with st.container(horizontal=True, vertical_alignment="center"):
            use = st.checkbox(title, value=use_default, key=f"use_{key}")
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
        with st.container(horizontal=True, vertical_alignment="center"):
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
        for idx, (lbl, dval) in enumerate(rows):
            vkey = f"{key}_v{idx}"
            with st.container(horizontal=True, vertical_alignment="center"):
                c = st.checkbox(lbl, value=defaults[idx], key=f"{key}_c{idx}", disabled=not use)
                chks.append(c)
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
                    max_value=100.0,
                    value=dval,
                    step=1.0,
                    format="%g",
                    key=vkey,
                    disabled=not use,
                    label_visibility="collapsed",
                    width=66,
                )
                vals.append(v)
                st.button(
                    "＋",
                    key=f"{key}_inc_{idx}",
                    on_click=_step_value,
                    args=(vkey, 1.0),
                    disabled=not use,
                )
        c3 = st.checkbox("⑤S高/S安", value=defaults[3], key=f"{key}_c3", disabled=not use)
        chks.append(c3)
    return {"use": use, "chk": chks, "val": vals}


def eval_group(cfg, prev_c, op, cl, is_up, tag, prev_lbl):
    f2, f3, f4, f5 = cfg["chk"]
    if not cfg["use"] or not (f2 or f3 or f4 or f5):
        return True, []
    if prev_c is None or op is None or cl is None or prev_c <= 0 or op <= 0:
        return False, []
    p2, p3, p4 = cfg["val"]
    r_open = (cl - op) / op
    sgn = "+" if is_up else "-"
    conds, labels = [], []
    if is_up:
        g_txt, r_txt, s_txt = "GU/同", "GD", f"{tag}S高"
        if f2:
            conds.append((op >= prev_c) and (r_open >= p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((op < prev_c) and (r_open >= p3 / 100.0))
            labels.append(f"③{r_txt}寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op < prev_c) and ((cl - prev_c) / prev_c >= p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl >= (prev_c + get_price_limit(prev_c) - 0.01))
            labels.append(f"⑤{s_txt}")
    else:
        g_txt, r_txt, s_txt = "GD/同", "GU", f"{tag}S安"
        if f2:
            conds.append((op <= prev_c) and (r_open <= -p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((op > prev_c) and (r_open <= -p3 / 100.0))
            labels.append(f"③{r_txt}寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op > prev_c) and ((cl - prev_c) / prev_c <= -p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl <= (prev_c - get_price_limit(prev_c) + 0.01))
            labels.append(f"⑤{s_txt}")
    matched = [lb for r, lb in zip(conds, labels) if r]
    return bool(matched), matched
def _clamp_pct(val):
    return round(min(100.0, max(0.1, float(val))), 2)


def _set_group_checks(key, state):
    for i in range(4):
        st.session_state[f"{key}_c{i}"] = state


def _step_value(state_key, delta):
    cur = st.session_state.get(state_key, 5.0)
    st.session_state[state_key] = _clamp_pct(cur + delta)


def _step_group_values(key, delta):
    for i in range(3):
        sk = f"{key}_v{i}"
        st.session_state[sk] = _clamp_pct(st.session_state.get(sk, 5.0) + delta)


def render_group(col, key, title, prev_lbl, use_default, defaults, dvals):
    rows = [
        ("②順寄比(±％)", dvals[0]),
        ("③逆寄比(±％)", dvals[1]),
        (f"④逆&{prev_lbl}比(±％)", dvals[2]),
    ]
    with col, st.container(border=True, key=f"grp_{key}"):
        with st.container(horizontal=True, vertical_alignment="center"):
            use = st.checkbox(title, value=use_default, key=f"use_{key}")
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
        with st.container(horizontal=True, vertical_alignment="center"):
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
        for idx, (lbl, dval) in enumerate(rows):
            vkey = f"{key}_v{idx}"
            with st.container(horizontal=True, vertical_alignment="center"):
                c = st.checkbox(lbl, value=defaults[idx], key=f"{key}_c{idx}", disabled=not use)
                chks.append(c)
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
                    max_value=100.0,
                    value=dval,
                    step=1.0,
                    format="%g",
                    key=vkey,
                    disabled=not use,
                    label_visibility="collapsed",
                    width=66,
                )
                vals.append(v)
                st.button(
                    "＋",
                    key=f"{key}_inc_{idx}",
                    on_click=_step_value,
                    args=(vkey, 1.0),
                    disabled=not use,
                )
        c3 = st.checkbox("⑤S高/S安", value=defaults[3], key=f"{key}_c3", disabled=not use)
        chks.append(c3)
    return {"use": use, "chk": chks, "val": vals}


def eval_group(cfg, prev_c, op, cl, is_up, tag, prev_lbl):
    f2, f3, f4, f5 = cfg["chk"]
    if not cfg["use"] or not (f2 or f3 or f4 or f5):
        return True, []
    if prev_c is None or op is None or cl is None or prev_c <= 0 or op <= 0:
        return False, []
    p2, p3, p4 = cfg["val"]
    r_open = (cl - op) / op
    sgn = "+" if is_up else "-"
    conds, labels = [], []
    if is_up:
        g_txt, r_txt, s_txt = "GU/同", "GD", f"{tag}S高"
        if f2:
            conds.append((op >= prev_c) and (r_open >= p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((op < prev_c) and (r_open >= p3 / 100.0))
            labels.append(f"③{r_txt}寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op < prev_c) and ((cl - prev_c) / prev_c >= p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl >= (prev_c + get_price_limit(prev_c) - 0.01))
            labels.append(f"⑤{s_txt}")
    else:
        g_txt, r_txt, s_txt = "GD/同", "GU", f"{tag}S安"
        if f2:
            conds.append((op <= prev_c) and (r_open <= -p2 / 100.0))
            labels.append(f"②{g_txt}寄比({sgn}{p2:g}%)")
        if f3:
            conds.append((op > prev_c) and (r_open <= -p3 / 100.0))
            labels.append(f"③{r_txt}寄比({sgn}{p3:g}%)")
        if f4:
            conds.append((op > prev_c) and ((cl - prev_c) / prev_c <= -p4 / 100.0))
            labels.append(f"④{r_txt}{prev_lbl}比({sgn}{p4:g}%)")
        if f5:
            conds.append(cl <= (prev_c - get_price_limit(prev_c) + 0.01))
            labels.append(f"⑤{s_txt}")
    matched = [lb for r, lb in zip(conds, labels) if r]
    return bool(matched), matched
    rt_map = {}
    rt_ok, rt_ng = 0, 0
    if run_jp_rt and candidates:
        stxt.text(f"② 株探取得中... ({len(candidates)}件)")
        cand_codes = [c["code"] for c in candidates]
        with ThreadPoolExecutor(max_workers=2) as ex:
            for cd, rt in zip(cand_codes, ex.map(fetch_jp_realtime, cand_codes)):
                if rt:
                    rt_map[cd] = rt
                    rt_ok += 1
                else:
                    rt_ng += 1

    up_hits, dn_hits = [], []
    for it in candidates:
        code = it["code"]
        o0, c0 = it["o0"], it["c0"]
        has_today, src_tag = it["has_today"], "20分遅"
        if code in rt_map:
            rt = rt_map[code]
            o0, c0, src_tag, has_today = rt["open"], rt["close"], rt["src"], True
        if uc and ((not has_today) or (c0 is not None and c0 <= min_price)):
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

    pbar.empty()
    stxt.empty()
    sort_col = "当日比(%)" if uc else ("1日前比(%)" if ub else "2日前比(%)")
    st.session_state["elapsed"] = time.time() - t0_sec
    st.session_state["cand_count"] = len(candidates)
    st.session_state["rt_stats"] = (run_jp_rt, rt_ok, rt_ng)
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
    ran_rt, ok_n, ng_n = st.session_state.get("rt_stats", (False, 0, 0))
    rt_txt = f" / 株探 成功:{ok_n} 失敗:{ng_n}" if ran_rt else ""
    up_df = st.session_state["up_df"]
    dn_df = st.session_state["dn_df"]
    st.success(
        f"完了（{el:.1f}秒 / 候補:{cc}{rt_txt}） "
        f"**上昇 {len(up_df)}件 / 下落 {len(dn_df)}件**"
    )
    st.subheader(f"📈 上昇 (+) — {len(up_df)}件")
    if not up_df.empty:
        st.dataframe(up_df, use_container_width=True, hide_index=True)
        up_csv = up_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("📥 上昇CSV", up_csv, "tse_up.csv", "text/csv")
    else:
        st.caption("該当なし")

    st.subheader(f"📉 下落 (-) — {len(dn_df)}件")
    if not dn_df.empty:
        st.dataframe(dn_df, use_container_width=True, hide_index=True)
        dn_csv = dn_df.to_csv(index=False).encode("utf-8-sig")
        st.download_button("📥 下落CSV", dn_csv, "tse_down.csv", "text/csv")
    else:
        st.caption("該当なし")
