import glob
import time
import pandas as pd
import streamlit as st
import yfinance as yf

st.set_page_config(
    page_title="東証リアルタイムスクリーナー",
    layout="wide",
)
st.title("⚡ 東証リアルタイム・スクリーナー")


@st.cache_data
def get_jpx_tickers():
    files = sorted(
        glob.glob("*.xls*") + glob.glob("*.csv")
    )
    if not files:
        st.warning("Excel/CSVがありません。")
        return pd.DataFrame()
    jpx_df = pd.DataFrame()
    for f in files:
        try:
            if f.endswith(".csv"):
                df = pd.read_csv(f)
            elif f.endswith(".xlsx"):
                df = pd.read_excel(
                    f, engine="openpyxl"
                )
            else:
                df = pd.read_excel(
                    f, engine="xlrd"
                )
            df.columns = (
                df.columns.astype(str).str.strip()
            )
            cols = [
                "コード", "銘柄名", "市場・商品区分"
            ]
            if all(c in df.columns for c in cols):
                df["コード"] = (
                    df["コード"]
                    .astype(str)
                    .str.strip()
                    .str.replace(
                        r"\.0$", "", regex=True
                    )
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
    ex_w = (
        "ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO"
    )
    jpx_df = jpx_df[
        ~jpx_df[m_col].str.contains(
            ex_w, na=False
        )
    ]
    return (
        jpx_df[["コード", "銘柄名", m_col]]
        .dropna(subset=["コード"])
        .drop_duplicates(subset=["コード"])
    )


def get_price_limit(p):
    limits = [
        (100, 30), (200, 50), (500, 80),
        (700, 100), (1000, 150), (1500, 300),
        (2000, 400), (3000, 500), (5000, 700),
        (7000, 1000), (10000, 1500),
        (15000, 3000), (20000, 4000),
        (30000, 5000), (50000, 7000),
        (70000, 10000), (100000, 15000),
        (150000, 30000), (200000, 40000),
        (300000, 50000), (500000, 70000),
        (700000, 100000), (1000000, 150000),
        (1500000, 300000), (2000000, 400000),
        (3000000, 500000), (5000000, 700000),
        (7000000, 1000000), (10000000, 1500000),
        (15000000, 3000000), (20000000, 4000000),
        (30000000, 5000000), (50000000, 7000000),
    ]
    for price, limit in limits:
        if p < price:
            return limit
    return 10000000


jpx_df = get_jpx_tickers()
with st.expander(
    "⚙️ スクリーニング条件・設定", expanded=True
):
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
        speed_mode = st.selectbox(
            "取得モード",
            [
                "⚡ 超高速・日足モード",
                "🔴 ザラ場低遅延モード（1分足併用）",
            ],
        )

    is_1m = "ザラ場低遅延" in speed_mode
    is_up = "上昇" in direction
    sign = "+" if is_up else "-"
    s_lbl = "S高" if is_up else "S安"
    g_lbl_a = (
        "GDスタート＆2日前比"
        if is_up
        else "GUスタート＆2日前比"
    )
    g_lbl_b = (
        "GDスタート＆前日比"
        if is_up
        else "GUスタート＆前日比"
    )

    st.markdown("---")
    st.markdown(
        "**判定：グループA かつ グループB**"
        "（①必須AND かつ ②〜⑤OR）"
    )
    g1, g2 = st.columns(2)

    with g1:
        st.info("🅰️ **グループA（1日前）**")
        a_t_chk = st.checkbox(
            "① 【必須】1日前売買代金 (億円以上)",
            value=False,
        )
        a_t_oku = st.number_input(
            "①基準売買代金(億)",
            0.0, 10000.0, 5.0, 1.0, key="at",
        )
        a1_chk = st.checkbox(
            f"② 2日前引け比 1日前 ({sign}%以上)",
            value=True,
        )
        pa1_in = st.number_input(
            "②基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pa1",
        )
        a2_chk = st.checkbox(
            f"③ 1日前 寄り比 ({sign}%以上)",
            value=True,
        )
        pa2_in = st.number_input(
            "③基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pa2",
        )
        a3_chk = st.checkbox(
            f"④ 1日前 {g_lbl_a} ({sign}%以上)",
            value=True,
        )
        pa3_in = st.number_input(
            "④基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pa3",
        )
        a4_chk = st.checkbox(
            f"⑤ 1日前 {s_lbl}", value=True
        )

    with g2:
        st.success("🅱️ **グループB（当日）**")
        b_t_chk = st.checkbox(
            "① 【必須】当日売買代金 (億円以上)",
            value=False,
        )
        b_t_oku = st.number_input(
            "①基準売買代金(億)",
            0.0, 10000.0, 5.0, 1.0, key="bt",
        )
        b1_chk = st.checkbox(
            f"② 1日前引け比 当日 ({sign}%以上)",
            value=True,
        )
        pb1_in = st.number_input(
            "②基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pb1",
        )
        b2_chk = st.checkbox(
            f"③ 当日 寄り比 ({sign}%以上)",
            value=True,
        )
        pb2_in = st.number_input(
            "③基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pb2",
        )
        b3_chk = st.checkbox(
            f"④ 当日 {g_lbl_b} ({sign}%以上)",
            value=True,
        )
        pb3_in = st.number_input(
            "④基準(%)",
            0.1, 100.0, 8.0, 0.5, key="pb3",
        )
        b4_chk = st.checkbox(
            f"⑤ 当日 {s_lbl}", value=True
        )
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
    target_df = jpx_df[
        jpx_df[m_col].str.contains(kw, na=False)
    ]
    st.caption(
        f"スキャン対象：{len(target_df):,} 銘柄"
        f"（株価 {min_price}円超）"
    )

if st.button(
    "🚀 高速スクリーニング開始",
    type="primary",
    use_container_width=True,
):
    if target_df.empty:
        st.warning("対象銘柄が0件です。")
        st.stop()
    fa = [
        a_t_chk, a1_chk, a2_chk, a3_chk, a4_chk
    ]
    fb = [
        b_t_chk, b1_chk, b2_chk, b3_chk, b4_chk
    ]
    ua, ub = any(fa), any(fb)
    if not ua and not ub:
        st.warning(
            "条件を1つ以上チェックしてください。"
        )
        st.stop()

    t0_sec = time.time()
    name_map = dict(
        zip(target_df["コード"], target_df["銘柄名"])
    )
    mkt_map = dict(
        zip(
            target_df["コード"],
            target_df["市場・商品区分"],
        )
    )
    codes = target_df["コード"].tolist()
    pa1 = pa1_in / 100.0
    pa2 = pa2_in / 100.0
    pa3 = pa3_in / 100.0
    pb1 = pb1_in / 100.0
    pb2 = pb2_in / 100.0
    pb3 = pb3_in / 100.0
    mta = a_t_oku * 100_000_000
    mtb = b_t_oku * 100_000_000

    hits = []
    bsz = 250 if not is_1m else 150
    tot_b = (len(codes) + bsz - 1) // bsz
    pbar = st.progress(0)
    stxt = st.empty()

    for bi in range(tot_b):
        s_i = bi * bsz
        e_i = (bi + 1) * bsz
        bcodes = codes[s_i:e_i]
        tks = [f"{c}.T" for c in bcodes]
        done = min(e_i, len(codes))
        sec = time.time() - t0_sec
        stxt.text(
            f"⚡ 解析中... ({done:,}/{len(codes):,})"
            f" | {sec:.1f}秒"
        )
        try:
            d_day = yf.download(
                tks,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=True,
            )
            d_1m = None
            if is_1m:
                d_1m = yf.download(
                    tks,
                    period="1d",
                    interval="1m",
                    group_by="ticker",
                    progress=False,
                    threads=True,
                )
        except Exception:
            pbar.progress((bi + 1) / tot_b)
            continue

        for code in bcodes:
            ts = f"{code}.T"
            try:
                if len(bcodes) == 1:
                    df = d_day.dropna(how="all")
                else:
                    df = d_day[ts].dropna(how="all")
                if len(df) < 3:
                    continue

                op_l = df["Open"].tolist()
                hi_l = df["High"].tolist()
                lo_l = df["Low"].tolist()
                cl_l = df["Close"].tolist()
                vo_l = df["Volume"].tolist()

                c2 = float(cl_l[-3])
                o1 = float(op_l[-2])
                h1 = float(hi_l[-2])
                l1 = float(lo_l[-2])
                c1 = float(cl_l[-2])
                v1 = float(vo_l[-2])

                o0 = float(op_l[-1])
                h0 = float(hi_l[-1])
                l0 = float(lo_l[-1])
                c0 = float(cl_l[-1])
                v0 = float(vo_l[-1])
                turn0 = None

                if is_1m and d_1m is not None:
                    try:
                        df1 = (
                            d_1m
                            if len(bcodes) == 1
                            else d_1m[ts]
                        )
                        df1 = df1.dropna(
                            subset=["Close"]
                        )
                        if not df1.empty:
                            op1_l = df1["Open"].tolist()
                            cl1_l = df1["Close"].tolist()
                            fo = float(op1_l.pop(0))
                            lc = float(cl1_l[-1])
                            sv = float(
                                df1["Volume"].sum()
                            )
                            sturn = float(
                                (
                                    df1["Close"]
                                    * df1["Volume"]
                                ).sum()
                            )
                            d_d = df.index[-1].date()
                            d_m = df1.index[-1].date()
                            if d_m > d_d:
                                c2 = c1
                                o1, h1, l1, c1, v1 = (
                                    o0, h0, l0, c0, v0
                                )
                            o0 = fo
                            c0 = lc
                            v0 = sv
                            turn0 = sturn
                    except Exception:
                        pass
                if (
                    min(c2, o1, c1, o0, c0) <= 0
                    or c0 <= min_price
                    or c1 <= min_price
                ):
                    continue

                turn1 = (
                    (o1 + h1 + l1 + c1) / 4.0
                ) * v1
                if turn0 is None:
                    turn0 = (
                        (o0 + h0 + l0 + c0) / 4.0
                    ) * v0

                lim1 = get_price_limit(c2)
                lim0 = get_price_limit(c1)

                if is_up:
                    ra = [
                        turn1 >= mta,
                        (c1 - c2) / c2 >= pa1,
                        (c1 - o1) / o1 >= pa2,
                        (o1 < c2)
                        and ((c1 - c2) / c2 >= pa3),
                        c1 >= (c2 + lim1 - 0.01),
                    ]
                    na = [
                        f"①1日前売買代金({a_t_oku}億)",
                        f"②2日前比({pa1_in}%)",
                        f"③1日前寄り比({pa2_in}%)",
                        f"④1日前GD反発({pa3_in}%)",
                        "⑤S高",
                    ]
                    rb = [
                        turn0 >= mtb,
                        (c0 - c1) / c1 >= pb1,
                        (c0 - o0) / o0 >= pb2,
                        (o0 < c1)
                        and ((c0 - c1) / c1 >= pb3),
                        c0 >= (c1 + lim0 - 0.01),
                    ]
                    nb = [
                        f"①当日売買代金({b_t_oku}億)",
                        f"②1日前比({pb1_in}%)",
                        f"③当日寄り比({pb2_in}%)",
                        f"④GD反発({pb3_in}%)",
                        "⑤当日S高",
                    ]
                else:
                    ra = [
                        turn1 >= mta,
                        (c1 - c2) / c2 <= -pa1,
                        (c1 - o1) / o1 <= -pa2,
                        (o1 > c2)
                        and ((c1 - c2) / c2 <= -pa3),
                        c1 <= (c2 - lim1 + 0.01),
                    ]
                    na = [
                        f"①1日前売買代金({a_t_oku}億)",
                        f"②2日前比(-{pa1_in}%)",
                        f"③1日前寄り比(-{pa2_in}%)",
                        f"④1日前GU失速(-{pa3_in}%)",
                        "⑤S安",
                    ]
                    rb = [
                        turn0 >= mtb,
                        (c0 - c1) / c1 <= -pb1,
                        (c0 - o0) / o0 <= -pb2,
                        (o0 > c1)
                        and ((c0 - c1) / c1 <= -pb3),
                        c0 <= (c1 - lim0 + 0.01),
                    ]
                    nb = [
                        f"①当日売買代金({b_t_oku}億)",
                        f"②1日前比(-{pb1_in}%)",
                        f"③当日寄り比(-{pb2_in}%)",
                        f"④GU失速(-{pb3_in}%)",
                        "⑤当日S安",
                    ]

                cond_at = (
                    turn1 >= mta if a_t_chk else True
                )
                cond_ap = (
                    any(
                        r
                        for r, f in zip(
                            ra[1:], fa[1:]
                        )
                        if f
                    )
                    if any(fa[1:])
                    else True
                )
                ma_ok = (
                    (cond_at and cond_ap)
                    if ua
                    else True
                )

                cond_bt = (
                    turn0 >= mtb if b_t_chk else True
                )
                cond_bp = (
                    any(
                        r
                        for r, f in zip(
                            rb[1:], fb[1:]
                        )
                        if f
                    )
                    if any(fb[1:])
                    else True
                )
                mb_ok = (
                    (cond_bt and cond_bp)
                    if ub
                    else True
                )

                if ma_ok and mb_ok:
                    m_a = [
                        n
                        for r, f, n in zip(ra, fa, na)
                        if f and r
                    ]
                    m_b = [
                        n
                        for r, f, n in zip(rb, fb, nb)
                        if f and r
                    ]
                    hits.append(
                        {
                            "コード": code,
                            "銘柄名": name_map.get(
                                code, ""
                            ),
                            "市場": mkt_map.get(
                                code, ""
                            ),
                            "前日終値": round(c1, 1),
                            "前日比(%)": round(
                                (c1 - c2) / c2 * 100, 2
                            ),
                            "1日前売買代金(億)": round(
                                turn1 / 100_000_000,
                                1,
                            ),
                            "現在値/終値": round(
                                c0, 1
                            ),
                            "当日比(%)": round(
                                (c0 - c1) / c1 * 100, 2
                            ),
                            "当日寄り比(%)": round(
                                (c0 - o0) / o0 * 100, 2
                            ),
                            "当日売買代金(億)": round(
                                turn0 / 100_000_000,
                                1,
                            ),
                            "合致A": (
                                ", ".join(m_a)
                                if ua
                                else "-"
                            ),
                            "合致B": (
                                ", ".join(m_b)
                                if ub
                                else "-"
                            ),
                        }
                    )
            except Exception:
                continue
        pbar.progress((bi + 1) / tot_b)

    stxt.empty()
    st.session_state["elapsed"] = (
        time.time() - t0_sec
    )
    st.session_state["hit_count"] = len(hits)
    if hits:
        st.session_state["res_df"] = pd.DataFrame(
            hits
        ).sort_values(
            by="当日比(%)", ascending=not is_up
        )
    else:
        st.session_state["res_df"] = pd.DataFrame()

if "res_df" in st.session_state:
    el = st.session_state.get("elapsed", 0)
    hc = st.session_state["hit_count"]
    st.success(
        f"完了！（{el:.1f}秒） **{hc} 銘柄** ヒット"
    )
    if not st.session_state["res_df"].empty:
        st.dataframe(
            st.session_state["res_df"],
            use_container_width=True,
            hide_index=True,
        )
        csv_b = (
            st.session_state["res_df"]
            .to_csv(index=False)
            .encode("utf-8-sig")
        )
        st.download_button(
            "📥 CSVダウンロード",
            csv_b,
            "tse_screener.csv",
            "text/csv",
        )
