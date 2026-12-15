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

st.set_page_config(
    page_title="東証リアルタイムスクリーナー",
    layout="wide",
)
st.title("⚡ 東証リアルタイム・スクリーナー")


@st.cache_data
def get_jpx_tickers():
    files = sorted(glob.glob("*.xls*") + glob.glob("*.csv"))
    if not files:
        st.warning("Excel/CSVがありません。")
        return pd.DataFrame()
    jpx_df = pd.DataFrame()
    for f in files:
        try:
            if f.endswith(".csv"):
                df = pd.read_csv(f)
            elif f.endswith(".xlsx"):
                df = pd.read_excel(f, engine="openpyxl")
            else:
                df = pd.read_excel(f, engine="xlrd")
            df.columns = df.columns.astype(str).str.strip()
            cols = ["コード", "銘柄名", "市場・商品区分"]
            if all(c in df.columns for c in cols):
                df["コード"] = (
                    df["コード"]
                    .astype(str)
                    .str.strip()
                    .str.replace(r"\.0$", "", regex=True)
                )
                jpx_df = df.copy()
                break
        except Exception:
            continue
    if jpx_df.empty:
        st.error("有効なJPX一覧がありません。")
        return pd.DataFrame()
    m_col = "市場・商品区分"
    jpx_df = jpx_df[
        jpx_df[m_col].str.contains(
            "プライム|スタンダード|グロース",
            na=False,
        )
    ]
    ex_w = "ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO"
    jpx_df = jpx_df[~jpx_df[m_col].str.contains(ex_w, na=False)]
    return (
        jpx_df[["コード", "銘柄名", m_col]]
        .dropna(subset=["コード"])
        .drop_duplicates(subset=["コード"])
    )


def get_price_limit(p):
    limits = [
        (100, 30), (200, 50), (500, 80), (700, 100),
        (1000, 150), (1500, 300), (2000, 400), (3000, 500),
        (5000, 700), (7000, 1000), (10000, 1500), (15000, 3000),
        (20000, 4000), (30000, 5000), (50000, 7000), (70000, 10000),
        (100000, 15000), (150000, 30000), (200000, 40000),
        (300000, 50000), (500000, 70000), (700000, 100000),
        (1000000, 150000), (1500000, 300000), (2000000, 400000),
        (3000000, 500000), (5000000, 700000), (7000000, 1000000),
        (10000000, 1500000), (15000000, 3000000),
        (20000000, 4000000), (30000000, 5000000), (50000000, 7000000),
    ]
    for price, limit in limits:
        if p < price:
            return limit
    return 10000000


def fetch_jp_realtime(code):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; "
            "Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "ja,en-US;q=0.9",
    }
    try:
        time.sleep(0.3)
        url_kb = "https://kabutan.jp" + str(code)
        res = requests.get(url_kb, headers=headers, timeout=5)
        if res.status_code == 200:
            soup = BeautifulSoup(res.text, "html.parser")
            c_el = soup.select_one("span.kabuka")
            c_val = None
            if c_el:
                raw_c = re.sub(r"[^\d.]", "", c_el.text)
                if raw_c:
                    c_val = float(raw_c)
            o_val = h_val = l_val = None
            v_val = t_val = None
            for th in soup.find_all("th"):
                lbl = th.get_text(strip=True)
                td = th.find_next_sibling("td")
                if not td:
                    continue
                val_s = re.sub(r"[^\d.]", "", td.get_text())
                if not val_s:
                    continue
                num = float(val_s)
                if lbl == "始値":
                    o_val = num
                elif lbl == "高値":
                    h_val = num
                elif lbl == "安値":
                    l_val = num
                elif lbl == "出来高":
                    v_val = num
                elif lbl == "売買代金":
                    t_val = num * 1_000_000
            if c_val and o_val and v_val is not None and v_val > 0:
                if not t_val:
                    t_val = (
                        (o_val + (h_val or o_val) + (l_val or o_val) + c_val)
                        / 4.0
                    ) * v_val
                return {
                    "open": o_val,
                    "close": c_val,
                    "vol": v_val,
                    "turn": t_val,
                    "src": "株探即時",
                }
    except Exception:
        pass
    return None
jpx_df = get_jpx_tickers()

with st.expander("⚙️ スクリーニング条件・設定", expanded=True):
    c1_ui, c2_ui = st.columns(2)
    with c1_ui:
        market_opt = st.selectbox(
            "対象市場",
            [
                "東証全株式（プライム・スタンダード・グロース）",
                "プライム（内国株式）のみ",
                "スタンダード（内国株式）のみ",
                "グロース（内国株式）のみ",
            ],
        )
        min_price = st.number_input(
            "最低株価フィルタ (円超)",
            min_value=0,
            value=100,
            step=10,
        )
    with c2_ui:
        direction = st.selectbox(
            "モード切替",
            ["上昇パターン (+)", "下落パターン (-)"],
        )
        rt_mode = st.selectbox(
            "リアルタイム取得設定",
            [
                "🔴 2段階リアルタイム（絞り込み→株探即時取得）",
                "⚡ 従来一括モード（yfinance1分足併用）",
            ],
        )

    use_jp_rt = "2段階リアルタイム" in rt_mode
    is_up = "上昇" in direction
    sign = "+" if is_up else "-"
    s_lbl = "S高" if is_up else "S安"
    g_lbl_a = "GDスタート＆2日前比" if is_up else "GUスタート＆2日前比"
    g_lbl_b = "GDスタート＆前日比" if is_up else "GUスタート＆前日比"
    gap_lbl = "GU/同値スタート" if is_up else "GD/同値スタート"
    gd_open_lbl = "GDスタート" if is_up else "GUスタート"

    st.markdown("---")
    st.markdown(
        "**判定：グループA かつ グループB**"
        "（①必須AND かつ ②〜⑥OR／片方の全解除も可）"
    )
    g1, g2 = st.columns(2)
    with g1:
        st.info("🅰️ **グループA（1日前）**")
        a_t_chk = st.checkbox(
            "① 【必須】1日前売買代金 (億円以上)",
            value=False,
        )
        a_t_oku = st.number_input(
            "①基準売買代金(億)", 0.0, 10000.0, 5.0, 1.0, key="at"
        )
        a1_chk = st.checkbox(
            f"② 2日前引け比 1日前 ({sign}%以上)",
            value=True,
        )
        pa1_in = st.number_input(
            "②基準(%)", 0.1, 100.0, 5.0, 0.5, key="pa1"
        )
        a2_chk = st.checkbox(
            f"③ 1日前 {gap_lbl}＆寄り比 ({sign}%以上)",
            value=True,
        )
        pa2_in = st.number_input(
            "③基準(%)", 0.1, 100.0, 5.0, 0.5, key="pa2"
        )
        a3_chk = st.checkbox(
            f"④ 1日前 {g_lbl_a} ({sign}%以上)",
            value=True,
        )
        pa3_in = st.number_input(
            "④基準(%)", 0.1, 100.0, 5.0, 0.5, key="pa3"
        )
        a5_chk = st.checkbox(
            f"⑤ 1日前 {gd_open_lbl}＆寄り比 ({sign}%以上)",
            value=True,
        )
        pa5_in = st.number_input(
            "⑤基準(%)", 0.1, 100.0, 5.0, 0.5, key="pa5"
        )
        a4_chk = st.checkbox(f"⑥ 1日前 {s_lbl}", value=True)

    with g2:
        st.success("🅱️ **グループB（当日）**")
        b_t_chk = st.checkbox(
            "① 【必須】当日売買代金 (億円以上)",
            value=False,
        )
        b_t_oku = st.number_input(
            "①基準売買代金(億)", 0.0, 10000.0, 5.0, 1.0, key="bt"
        )
        b1_chk = st.checkbox(
            f"② 1日前引け比 当日 ({sign}%以上)",
            value=True,
        )
        pb1_in = st.number_input(
            "②基準(%)", 0.1, 100.0, 5.0, 0.5, key="pb1"
        )
        b2_chk = st.checkbox(
            f"③ 当日 {gap_lbl}＆寄り比 ({sign}%以上)",
            value=True,
        )
        pb2_in = st.number_input(
            "③基準(%)", 0.1, 100.0, 5.0, 0.5, key="pb2"
        )
        b3_chk = st.checkbox(
            f"④ 当日 {g_lbl_b} ({sign}%以上)",
            value=True,
        )
        pb3_in = st.number_input(
            "④基準(%)", 0.1, 100.0, 5.0, 0.5, key="pb3"
        )
        b5_chk = st.checkbox(
            f"⑤ 当日 {gd_open_lbl}＆寄り比 ({sign}%以上)",
            value=True,
        )
        pb5_in = st.number_input(
            "⑤基準(%)", 0.1, 100.0, 5.0, 0.5, key="pb5"
        )
        b4_chk = st.checkbox(f"⑥ 当日 {s_lbl}", value=True)
target_df = pd.DataFrame()
if not jpx_df.empty:
    m_col = "市場・商品区分"
    kw = "プライム|スタンダード|グロース"
    if "プライム（" in market_opt:
        kw = "プライム"
    elif "スタンダード（" in market_opt:
        kw = "スタンダード"
    elif "グロース（" in market_opt:
        kw = "グロース"
    target_df = jpx_df[jpx_df[m_col].str.contains(kw, na=False)]

st.caption(f"スキャン対象：{len(target_df):,} 銘柄（株価 {min_price}円超）")

if st.button(
    "🚀 リアルタイムスクリーニング開始",
    type="primary",
    use_container_width=True,
):
    if target_df.empty:
        st.warning("対象銘柄が0件です。")
        st.stop()

    fa = [a_t_chk, a1_chk, a2_chk, a3_chk, a5_chk, a4_chk]
    fb = [b_t_chk, b1_chk, b2_chk, b3_chk, b5_chk, b4_chk]
    ua, ub = any(fa), any(fb)

    if not ua and not ub:
        st.warning("A・Bどちらかの条件を1つ以上チェックしてください。")
        st.stop()

    t0_sec = time.time()
    jst = datetime.timezone(datetime.timedelta(hours=9))
    now_jst = datetime.datetime.now(jst)
    today_jst = now_jst.date()
    is_pre_market = now_jst.weekday() >= 5 or now_jst.hour < 9

    if is_pre_market and ub:
        st.info(
            "ℹ️ 現在は市場開場前または休場日のため、"
            "当日（グループB）のデータが未確定の場合があります。"
        )

    name_map = dict(zip(target_df["コード"], target_df["銘柄名"]))
    codes = target_df["コード"].tolist()

    pa1, pa2, pa3, pa5 = (
        pa1_in / 100.0,
        pa2_in / 100.0,
        pa3_in / 100.0,
        pa5_in / 100.0,
    )
    pb1, pb2, pb3, pb5 = (
        pb1_in / 100.0,
        pb2_in / 100.0,
        pb3_in / 100.0,
        pb5_in / 100.0,
    )
    mta = a_t_oku * 100_000_000
    mtb = b_t_oku * 100_000_000

    candidates = list()
    bsz = 250
    tot_b = (len(codes) + bsz - 1) // bsz
    pbar = st.progress(0)
    stxt = st.empty()

    need_1m_prefetch = (not use_jp_rt) or (not ua and ub)

    for bi in range(tot_b):
        s_i = bi * bsz
        e_i = (bi + 1) * bsz
        bcodes = codes[s_i:e_i]
        tks = [f"{c}.T" for c in bcodes]
        done = min(e_i, len(codes))
        stxt.text(f"① データ一括スキャン中... ({done:,}/{len(codes):,})")

        try:
            d_day = yf.download(
                tks,
                period="7d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=True,
            )
            d_1m = (
                yf.download(
                    tks,
                    period="1d",
                    interval="1m",
                    group_by="ticker",
                    progress=False,
                    threads=True,
                )
                if need_1m_prefetch
                else None
            )
        except Exception:
            pbar.progress((bi + 1) / tot_b)
            continue

        is_multi_day = isinstance(d_day.columns, pd.MultiIndex)
        is_multi_1m = (
            isinstance(d_1m.columns, pd.MultiIndex)
            if d_1m is not None
            else False
        )

        for code in bcodes:
            ts = f"{code}.T"
            try:
                if not is_multi_day:
                    df = d_day.dropna(subset=["Close"])
                else:
                    if ts not in d_day.columns.get_level_values(0):
                        continue
                    df = d_day[ts].dropna(subset=["Close"])

                if len(df) < 3:
                    continue

                op_l = df["Open"].tolist()
                hi_l = df["High"].tolist()
                lo_l = df["Low"].tolist()
                cl_l = df["Close"].tolist()
                vo_l = df["Volume"].tolist()

                last_dt = df.index[-1].date()
                has_today_yf = last_dt >= today_jst

                if not has_today_yf:
                    c2 = float(cl_l[-2])
                    o1, h1, l1, c1, v1 = (
                        float(op_l[-1]),
                        float(hi_l[-1]),
                        float(lo_l[-1]),
                        float(cl_l[-1]),
                        float(vo_l[-1]),
                    )
                    o0 = h0 = l0 = c0 = v0 = None
                else:
                    c2 = float(cl_l[-3])
                    o1, h1, l1, c1, v1 = (
                        float(op_l[-2]),
                        float(hi_l[-2]),
                        float(lo_l[-2]),
                        float(cl_l[-2]),
                        float(vo_l[-2]),
                    )
                    o0, h0, l0, c0, v0 = (
                        float(op_l[-1]),
                        float(hi_l[-1]),
                        float(lo_l[-1]),
                        float(cl_l[-1]),
                        float(vo_l[-1]),
                    )

                turn0 = None
                if need_1m_prefetch and d_1m is not None:
                    try:
                        df1 = (
                            d_1m
                            if not is_multi_1m
                            else (
                                d_1m[ts]
                                if ts in d_1m.columns.get_level_values(0)
                                else pd.DataFrame()
                            )
                        )
                        df1 = df1.dropna(subset=["Close"])
                        if (
                            not df1.empty
                            and df1.index[-1].date() >= today_jst
                        ):
                            op1_l = df1["Open"].tolist()
                            cl1_l = df1["Close"].tolist()
                            o0 = float(op1_l[0])
                            c0 = float(cl1_l[-1])
                            v0 = float(df1["Volume"].sum())
                            turn0 = float(
                                (df1["Close"] * df1["Volume"]).sum()
                            )
                            has_today_yf = True
                    except Exception:
                        pass

                if min(c2, o1, c1) <= 0 or c1 <= min_price:
                    continue

                turn1 = ((o1 + h1 + l1 + c1) / 4.0) * v1
                if turn0 is None and o0 is not None and v0 is not None:
                    turn0 = ((o0 + h0 + l0 + c0) / 4.0) * v0

                m_a = list()
                if ua:
                    lim1 = get_price_limit(c2)
                    if is_up:
                        ra = [
                            turn1 >= mta,
                            (c1 - c2) / c2 >= pa1,
                            (o1 >= c2) and ((c1 - o1) / o1 >= pa2),
                            (o1 < c2) and ((c1 - c2) / c2 >= pa3),
                            (o1 < c2) and ((c1 - o1) / o1 >= pa5),
                            c1 >= (c2 + lim1 - 0.01),
                        ]
                        na = [
                            f"①1日前売買代金({a_t_oku}億)",
                            f"②2日前比({pa1_in}%)",
                            f"③1日前GU/同値寄り比({pa2_in}%)",
                            f"④1日前GD2日前比({pa3_in}%)",
                            f"⑤1日前GD寄り比({pa5_in}%)",
                            "⑥S高",
                        ]
                    else:
                        ra = [
                            turn1 >= mta,
                            (c1 - c2) / c2 <= -pa1,
                            (o1 <= c2) and ((c1 - o1) / o1 <= -pa2),
                            (o1 > c2) and ((c1 - c2) / c2 <= -pa3),
                            (o1 > c2) and ((c1 - o1) / o1 <= -pa5),
                            c1 <= (c2 - lim1 + 0.01),
                        ]
                        na = [
                            f"①1日前売買代金({a_t_oku}億)",
                            f"②2日前比(-{pa1_in}%)",
                            f"③1日前GD/同値寄り比(-{pa2_in}%)",
                            f"④1日前GU2日前比(-{pa3_in}%)",
                            f"⑤1日前GU寄り比(-{pa5_in}%)",
                            "⑥S安",
                        ]

                    cond_at = turn1 >= mta if a_t_chk else True
                    cond_ap = (
                        any(r for r, f in zip(ra[1:], fa[1:]) if f)
                        if any(fa[1:])
                        else True
                    )
                    if not (cond_at and cond_ap):
                        continue
                    m_a = [n for r, f, n in zip(ra, fa, na) if f and r]
                else:
                    if (
                        not has_today_yf
                        or o0 is None
                        or c0 is None
                        or o0 <= 0
                    ):
                        continue
                    lim0 = get_price_limit(c1)
                    if is_up:
                        rb_pre = [
                            (turn0 or 0) >= mtb,
                            (c0 - c1) / c1 >= pb1,
                            (o0 >= c1) and ((c0 - o0) / o0 >= pb2),
                            (o0 < c1) and ((c0 - c1) / c1 >= pb3),
                            (o0 < c1) and ((c0 - o0) / o0 >= pb5),
                            c0 >= (c1 + lim0 - 0.01),
                        ]
                    else:
                        rb_pre = [
                            (turn0 or 0) >= mtb,
                            (c0 - c1) / c1 <= -pb1,
                            (o0 <= c1) and ((c0 - o0) / o0 <= -pb2),
                            (o0 > c1) and ((c0 - c1) / c1 <= -pb3),
                            (o0 > c1) and ((c0 - o0) / o0 <= -pb5),
                            c0 <= (c1 - lim0 + 0.01),
                        ]
                    c_bt = (turn0 or 0) >= mtb if b_t_chk else True
                    c_bp = (
                        any(r for r, f in zip(rb_pre[1:], fb[1:]) if f)
                        if any(fb[1:])
                        else True
                    )
                    if not (c_bt and c_bp):
                        continue

                candidates.append(
                    {
                        "code": code,
                        "c2": c2,
                        "c1": c1,
    rt_map = {}
    if use_jp_rt and candidates:
        stxt.text(
            f"② 候補 {len(candidates)} 銘柄の株探リアルタイム株価を取得中..."
        )
        cand_codes = [c["code"] for c in candidates]
        with ThreadPoolExecutor(max_workers=2) as ex:
            results = list(ex.map(fetch_jp_realtime, cand_codes))
        for cd, rt in zip(cand_codes, results):
            if rt:
                rt_map[cd] = rt

    hits = []
    for item in candidates:
        code = item["code"]
        c1 = item["c1"]
        turn1 = item["turn1"]
        o0 = item["o0"]
        c0 = item["c0"]
        turn0 = item["turn0"]
        has_today = item["has_today"]
        src_tag = "1分足/20分遅"

        if code in rt_map:
            rt = rt_map[code]
            o0 = rt["open"]
            c0 = rt["close"]
            turn0 = rt["turn"]
            src_tag = rt["src"]
            has_today = True

        if ub and (not has_today or o0 is None or c0 is None or o0 <= 0):
            continue
        if c0 is not None and c0 <= min_price:
            continue

        m_b = []
        if ub:
            lim0 = get_price_limit(c1)
            if is_up:
                rb = [
                    (turn0 or 0) >= mtb,
                    (c0 - c1) / c1 >= pb1,
                    (o0 >= c1) and ((c0 - o0) / o0 >= pb2),
                    (o0 < c1) and ((c0 - c1) / c1 >= pb3),
                    (o0 < c1) and ((c0 - o0) / o0 >= pb5),
                    c0 >= (c1 + lim0 - 0.01),
                ]
                nb = [
                    f"①当日売買代金({b_t_oku}億)",
                    f"②1日前比({pb1_in}%)",
                    f"③当日GU/同値寄り比({pb2_in}%)",
                    f"④当日GD前日比({pb3_in}%)",
                    f"⑤当日GD寄り比({pb5_in}%)",
                    "⑥当日S高",
                ]
            else:
                rb = [
                    (turn0 or 0) >= mtb,
                    (c0 - c1) / c1 <= -pb1,
                    (o0 <= c1) and ((c0 - o0) / o0 <= -pb2),
                    (o0 > c1) and ((c0 - c1) / c1 <= -pb3),
                    (o0 > c1) and ((c0 - o0) / o0 <= -pb5),
                    c0 <= (c1 - lim0 + 0.01),
                ]
                nb = [
                    f"①当日売買代金({b_t_oku}億)",
                    f"②1日前比(-{pb1_in}%)",
                    f"③当日GD/同値寄り比(-{pb2_in}%)",
                    f"④当日GU前日比(-{pb3_in}%)",
                    f"⑤当日GU寄り比(-{pb5_in}%)",
                    "⑥当日S安",
                ]

            cond_bt = (turn0 or 0) >= mtb if b_t_chk else True
            cond_bp = (
                any(r for r, f in zip(rb[1:], fb[1:]) if f)
                if any(fb[1:])
                else True
            )
            mb_ok = cond_bt and cond_bp
            if not mb_ok:
                continue
            m_b = [n for r, f, n in zip(rb, fb, nb) if f and r]

        hits.append(
            {
                "コード": code,
                "銘柄名": name_map.get(code, ""),
                "取得": src_tag if has_today else "前日確定",
                "前日終値": round(c1, 1),
                "前日比(%)": round((c1 - item["c2"]) / item["c2"] * 100, 2),
                "1日前売買代金(億)": round(turn1 / 100_000_000, 1),
                "現在値": round(c0, 1) if c0 is not None else None,
                "当日比(%)": (
                    round((c0 - c1) / c1 * 100, 2) if c0 is not None else None
                ),
                "当日寄り比(%)": (
                    round((c0 - o0) / o0 * 100, 2)
                    if (c0 is not None and o0)
                    else None
                ),
                "当日売買代金(億)": (
                    round(turn0 / 100_000_000, 1)
                    if turn0 is not None
                    else None
                ),
                "合致A": ", ".join(item["m_a"]) if ua else "-",
                "合致B": ", ".join(m_b) if ub else "-",
            }
        )

    pbar.empty()
    stxt.empty()
    st.session_state["elapsed"] = time.time() - t0_sec
    st.session_state["hit_count"] = len(hits)
    st.session_state["cand_count"] = len(candidates)

    if hits:
        sort_col = "当日比(%)" if ub else "前日比(%)"
        st.session_state["res_df"] = pd.DataFrame(hits).sort_values(
            by=sort_col, ascending=not is_up
        )
    else:
        st.session_state["res_df"] = pd.DataFrame()

if "res_df" in st.session_state:
    el = st.session_state.get("elapsed", 0)
    hc = st.session_state["hit_count"]
    cc = st.session_state.get("cand_count", 0)
    st.success(f"完了！（{el:.1f}秒 / 一次候補:{cc}銘柄） **{hc} 銘柄** ヒット")
    if not st.session_state["res_df"].empty:
        st.dataframe(
            st.session_state["res_df"],
            use_container_width=True,
            hide_index=True,
        )
        csv_b = st.session_state["res_df"].to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            "📥 CSVダウンロード",
            csv_b,
            "tse_realtime.csv",
            "text/csv",
        )
