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
        st.warning("Excel/CSVファイルがありません。")
        return pd.DataFrame()

    jpx_df = pd.DataFrame()
    for f in files:
        try:
            if f.endswith(".csv"):
                temp_df = pd.read_csv(f)
            elif f.endswith(".xlsx"):
                temp_df = pd.read_excel(
                    f, engine="openpyxl"
                )
            else:
                temp_df = pd.read_excel(
                    f, engine="xlrd"
                )
            temp_df.columns = (
                temp_df.columns.astype(str).str.strip()
            )

            cols = ["コード", "銘柄名", "市場・商品区分"]
            if (
                all(c in temp_df.columns for c in cols)
                and jpx_df.empty
            ):
                temp_df["コード"] = (
                    temp_df["コード"]
                    .astype(str)
                    .str.strip()
                    .str.replace(
                        r"\.0$", "", regex=True
                    )
                )
                jpx_df = temp_df.copy()
                break
        except Exception:
            continue

    if jpx_df.empty:
        st.error("有効なJPX一覧が見つかりません。")
        return pd.DataFrame()

    m_col = "市場・商品区分"
    jpx_df = jpx_df[
        jpx_df[m_col].str.contains(
            "プライム|スタンダード|グロース",
            na=False,
        )
    ]
    ex_words = (
        "ETF|ETN|REIT|インフラ|出資証券|TOKYO PRO"
    )
    jpx_df = jpx_df[
        ~jpx_df[m_col].str.contains(
            ex_words, na=False
        )
    ]
    jpx_df = (
        jpx_df[["コード", "銘柄名", m_col]]
        .dropna(subset=["コード"])
        .drop_duplicates(subset=["コード"])
    )
    return jpx_df


def get_price_limit(base_price):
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
        if base_price < price:
            return limit
    return 10000000


jpx_df = get_jpx_tickers()

with st.expander(
    "⚙️ スクリーニング条件・設定", expanded=True
):
    col1, col2 = st.columns(2)
    with col1:
        market_option = st.selectbox(
            "対象市場（ETF・REIT等は除外済）",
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
    with col2:
        direction = st.selectbox(
            "モード切替",
            ["上昇パターン (+)", "下落パターン (-)"],
        )
        speed_mode = st.selectbox(
            "データ取得モード",
            [
                "⚡ 超高速・日足モード（高速スキャン）",
                "🔴 ザラ場低遅延モード（1分足併用）",
            ],
        )

    is_realtime_1m = "ザラ場低遅延" in speed_mode
    is_up = "上昇" in direction
    sign = "+" if is_up else "-"
    s_label = "S高" if is_up else "S安"
    gap_label_a = (
        "GDスタート＆2日前比"
        if is_up
        else "GUスタート＆2日前比"
    )
    gap_label_b = (
        "GDスタート＆前日比"
        if is_up
        else "GUスタート＆前日比"
    )

    st.markdown("---")
    st.markdown(
        "**判定：グループA かつ グループB**"
        "（①必須AND かつ ②〜⑤OR）"
    )

    g_col1, g_col2 = st.columns(2)

    with g_col1:
        st.info("🅰️ **グループA（1日前）**")
        a_turn_chk = st.checkbox(
            "① 【必須】1日前売買代金 (億円以上)",
            value=False,
        )
        a_turn_oku = st.number_input(
            "①の基準売買代金 (億円)",
            min_value=0.0,
            value=5.0,
            step=1.0,
            key="a_turn",
        )
        st.markdown("---")
        a1_chk = st.checkbox(
            f"② 2日前引け比 1日前 ({sign}%以上)",
            value=True,
        )
        pct_a1_input = st.number_input(
            "②の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_a1",
        )
        a2_chk = st.checkbox(
            f"③ 1日前 寄り比 ({sign}%以上)",
            value=True,
        )
        pct_a2_input = st.number_input(
            "③の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_a2",
        )
        a3_chk = st.checkbox(
            f"④ 1日前 {gap_label_a} ({sign}%以上)",
            value=True,
        )
        pct_a3_input = st.number_input(
            "④の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_a3",
        )
        a4_chk = st.checkbox(
            f"⑤ 1日前 {s_label}", value=True
        )
    with g_col2:
        st.success("🅱️ **グループB（当日）**")
        b_turn_chk = st.checkbox(
            "① 【必須】当日売買代金 (億円以上)",
            value=False,
        )
        b_turn_oku = st.number_input(
            "①の基準売買代金 (億円)",
            min_value=0.0,
            value=5.0,
            step=1.0,
            key="b_turn",
        )
        st.markdown("---")
        b1_chk = st.checkbox(
            f"② 1日前引け比 当日 ({sign}%以上)",
            value=True,
        )
        pct_b1_input = st.number_input(
            "②の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_b1",
        )
        b2_chk = st.checkbox(
            f"③ 当日 寄り比 ({sign}%以上)",
            value=True,
        )
        pct_b2_input = st.number_input(
            "③の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_b2",
        )
        b3_chk = st.checkbox(
            f"④ 当日 {gap_label_b} ({sign}%以上)",
            value=True,
        )
        pct_b3_input = st.number_input(
            "④の基準騰落率 (%)",
            min_value=0.1,
            max_value=100.0,
            value=8.0,
            step=0.5,
            key="pct_b3",
        )
        b4_chk = st.checkbox(
            f"⑤ 当日 {s_label}", value=True
        )

target_df = pd.DataFrame()
if not jpx_df.empty:
    m_col = "市場・商品区分"
    if (
        market_option
        == "東証全株式（プライム・スタンダード・グロース）"
    ):
        target_df = jpx_df[
            jpx_df[m_col].str.contains(
                "プライム|スタンダード|グロース",
                na=False,
            )
        ]
    elif market_option == "プライム（内国株式）のみ":
        target_df = jpx_df[
            jpx_df[m_col].str.contains(
                "プライム", na=False
            )
        ]
    elif (
        market_option == "スタンダード（内国株式）のみ"
    ):
        target_df = jpx_df[
            jpx_df[m_col].str.contains(
                "スタンダード", na=False
            )
        ]
    elif market_option == "グロース（内国株式）のみ":
        target_df = jpx_df[
            jpx_df[m_col].str.contains(
                "グロース", na=False
            )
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

    flags_a = [
        a_turn_chk, a1_chk, a2_chk, a3_chk, a4_chk
    ]
    flags_b = [
        b_turn_chk, b1_chk, b2_chk, b3_chk, b4_chk
    ]
    use_a = any(flags_a)
    use_b = any(flags_b)

    if not use_a and not use_b:
        st.warning(
         st.warning(
            "条件を少なくとも1つチェックしてください。"
        )
        st.stop()

    start_time = time.time()
    code_to_name = dict(
        zip(target_df["コード"], target_df["銘柄名"])
    )
    code_to_market = dict(
        zip(
            target_df["コード"],
            target_df["市場・商品区分"],
        )
    )
    codes = target_df["コード"].tolist()

    pct_a1 = pct_a1_input / 100.0
    pct_a2 = pct_a2_input / 100.0
    pct_a3 = pct_a3_input / 100.0
    pct_b1 = pct_b1_input / 100.0
    pct_b2 = pct_b2_input / 100.0
    pct_b3 = pct_b3_input / 100.0

    min_turn_a = a_turn_oku * 100_000_000
    min_turn_b = b_turn_oku * 100_000_000

    hits = []
    batch_size = 250 if not is_realtime_1m else 150
    total_batches = (
        len(codes) + batch_size - 1
    ) // batch_size

    progress_bar = st.progress(0)
    status_text = st.empty()

    for b_idx in range(total_batches):
        s_idx = b_idx * batch_size
        e_idx = (b_idx + 1) * batch_size
        batch_codes = codes[s_idx:e_idx]
        yf_tickers = [f"{c}.T" for c in batch_codes]
        done_cnt = min(e_idx, len(codes))
        elapsed_now = time.time() - start_time
        status_text.text(
            f"⚡ 解析中... ({done_cnt:,}/{len(codes):,})"
            f" | {elapsed_now:.1f}秒"
        )

        try:
            data_daily = yf.download(
                yf_tickers,
                period="5d",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=True,
            )
            data_1m = None
            if is_realtime_1m:
                data_1m = yf.download(
                    yf_tickers,
                    period="1d",
                    interval="1m",
                    group_by="ticker",
                    progress=False,
                    threads=True,
                )
        except Exception:
            progress_bar.progress(
                (b_idx + 1) / total_batches
            )
            continue

        for code in batch_codes:
            t_str = f"{code}.T"
            try:
                if len(batch_codes) == 1:
                    df = data_daily.dropna(how="all")
                else:
                    is_mi = isinstance(
                        data_daily.columns,
                        pd.MultiIndex,
                    )
                    cols_lv0 = (
                        data_daily.columns.get_level_values(0)
                        if is_mi
                        else []
                    )
                    if not is_mi or t_str not in cols_lv0:
                        continue
                    df = data_daily[t_str].dropna(
                        how="all"
                    )

                req = [
                    "Open", "High", "Low",
                    "Close", "Volume",
                ]
                if len(df) < 3 or not all(
                    c in df.columns for c in req
                ):
                    continue

                c2 = float(df["Close"].iloc[-3])
                o1 = float(df["Open"].iloc[-2])
                h1 = float(df["High"].iloc[-2])
                l1 = float(df["Low"].iloc[-2])
                c1 = float(df["Close"].iloc[-2])
                v1 = float(df["Volume"].iloc[-2])

                o0 = float(df["Open"].iloc[-1])
                h0 = float(df["High"].iloc[-1])
                l0 = float(df["Low"].iloc[-1])
                c0 = float(df["Close"].iloc[-1])
                v0 = float(df["Volume"].iloc[-1])

                turn0 = None
                if (
                    is_realtime_1m
                    and data_1m is not None
                ):
                    try:
                        df_1m = (
                            data_1m
                            if len(batch_codes) == 1
                            else data_1m[t_str]
                        )
                        df_1m = df_1m.dropna(
                            subset=["Close"]
                        )
                        if not df_1m.empty:
                            d_day = df.index[-1].date()
                            d_1m = (
                                df_1m.index[-1].date()
                            )
                            first_open = float(
                                df_1m["Open"].iat[0]
                            )
                            last_close = float(
                                df_1m["Close"].iat[-1]
                            )
                            sum_vol = float(
                                df_1m["Volume"].sum()
                            )
                            sum_turn = float(
                                (
                                    df_1m["Close"]
                                    * df_1m["Volume"]
                                ).sum()
                            )
                            if d_1m == d_day:
                                o0 = first_open
                                c0 = last_close
                                v0 = sum_vol
                                turn0 = sum_turn
                            elif d_1m > d_day:
                                c2 = c1
                                o1, h1, l1, c1, v1 = (
                                    o0, h0, l0, c0, v0
                                )
                                o0 = first_open
                                c0 = last_close
                                v0 = sum_vol
                                turn0 = sum_turn
                    except Exception:
                        pass

                if min(c2, o1, c1, o0, c0) <= 0:
                    continue
                if c0 <= min_price or c1 <= min_price:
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
                    res_a = [
                        turn1 >= min_turn_a,
                        (c1 - c2) / c2 >= pct_a1,
                        (c1 - o1) / o1 >= pct_a2,
                        (o1 < c2)
                        and ((c1 - c2) / c2 >= pct_a3),
                        c1 >= (c2 + lim1 - 0.01),
                    ]
                    names_a = [
                        f"①1日前売買代金({a_turn_oku}億)",
                        f"②2日前比({pct_a1_input}%)",
                        f"③1日前寄り比({pct_a2_input}%)",
                        f"④1日前GD反発({pct_a3_input}%)",
                        "⑤S高",
                    ]
                    res_b = [
                        turn0 >= min_turn_b,
                        (c0 - c1) / c1 >= pct_b1,
                        (c0 - o0) / o0 >= pct_b2,
                        (o0 < c1)
                        and ((c0 - c1) / c1 >= pct_b3),
                        c0 >= (c1 + lim0 - 0.01),
                    ]
                    names_b = [
                        f"①当日売買代金({b_turn_oku}億)",
                        f"②1日前比({pct_b1_input}%)",
                        f"③当日寄り比({pct_b2_input}%)",
                        f"④GD反発({pct_b3_input}%)",
                        "⑤当日S高",
                    ]
                else:
                    res_a = [
                        turn1 >= min_turn_a,
                        (c1 - c2) / c2 <= -pct_a1,
                        (c1 - o1) / o1 <= -pct_a2,
                        (o1 > c2)
                        and ((c1 - c2) / c2 <= -pct_a3),
                        c1 <= (c2 - lim1 + 0.01),
                    ]
                    names_a = [
                        f"①1日前売買代金({a_turn_oku}億)",
                        f"②2日前比(-{pct_a1_input}%)",
                        f"③1日前寄り比(-{pct_a2_input}%)",
                        f"④1日前GU失速(-{pct_a3_input}%)",
                        "⑤S安",
                    ]
                    res_b = [
                        turn0 >= min_turn_b,
                        (c0 - c1) / c1 <= -pct_b1,
                        (c0 - o0) / o0 <= -pct_b2,
                        (o0 > c1)
                        and ((c0 - c1) / c1 <= -pct_b3),
                        c0 <= (c1 - lim0 + 0.01),
                    ]
                    names_b = [
                        f"①当日売買代金({b_turn_oku}億)",
                        f"②1日前比(-{pct_b1_input}%)",
                        f"③当日寄り比(-{pct_b2_input}%)",
                        f"④GU失速(-{pct_b3_input}%)",
                        "⑤当日S安",
                    ]

                cond_a_turn = (
                    turn1 >= min_turn_a
                    if a_turn_chk
                    else True
                )
                cond_a_price = (
                    any(
                        r
                        for r, f in zip(
                            res_a[1:], flags_a[1:]
                        )
                        if f
                    )
                    if any(flags_a[1:])
                    else True
                )
                match_a = (
                    (cond_a_turn and cond_a_price)
                    if use_a
                    else True
                )

                cond_b_turn = (
                    turn0 >= min_turn_b
                    if b_turn_chk
                    else True
                )
                cond_b_price = (
                    any(
                        r
                        for r, f in zip(
                            res_b[1:], flags_b[1:]
                        )
                        if f
                    )
                    if any(flags_b[1:])
                    else True
                )
                match_b = (
                    (cond_b_turn and cond_b_price)
                    if use_b
