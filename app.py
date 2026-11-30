import uuid
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st

import core

st.set_page_config(page_title="台股營收與 EPS 追蹤", page_icon="📈", layout="wide")


# ---------- 狀態 ----------
def secret(name):
    try:
        return st.secrets.get(name)
    except Exception:  # 沒有 secrets.toml
        return None


if "data" not in st.session_state:
    st.session_state.data = core.load_data()
    st.session_state.meta = core.load_meta()
data: dict = st.session_state.data
meta: dict = st.session_state.meta


def persist(message: str):
    """存到本機檔案；若有設定 GitHub token，也寫回 repo。"""
    text = core.save_data(data)
    meta_text = core.save_meta(meta)
    token, repo = secret("GITHUB_TOKEN"), secret("GITHUB_REPO")
    if token and repo:
        try:
            core.push_to_github("data/companies.json", text, message, token, repo,
                                secret("GITHUB_BRANCH") or "main")
            core.push_to_github("data/sync.json", meta_text, message, token, repo,
                                secret("GITHUB_BRANCH") or "main")
        except Exception as e:  # noqa: BLE001
            st.warning(f"已存到本機，但寫回 GitHub 失敗：{e}")


def fmt(v, d=2):
    return "—" if v is None else f"{v:,.{d}f}"


# ---------- 標題 ----------
st.title("台股營收與 EPS 追蹤")
st.caption("月營收趨勢 ・ 季度與年度試算 ・ 預估歷史")

if not data:
    st.warning("尚無公司資料。請把原網站匯出的 companies.json 放到 data/ 資料夾，或在下方匯入。")
    up = st.file_uploader("匯入 companies.json", type="json")
    if up:
        import json
        st.session_state.data = json.loads(up.read().decode("utf-8"))
        persist("匯入公司資料")
        st.rerun()
    st.stop()

# ---------- 公司選擇與同步 ----------
codes = sorted(data)
labels = {c: f"{c} {data[c]['name']}" for c in codes}
default_code = "3293" if "3293" in data else codes[0]

c1, c2 = st.columns([3, 1])
with c1:
    code = st.selectbox("股票代號或公司名稱", codes, index=codes.index(default_code),
                        format_func=lambda c: labels[c])
with c2:
    st.write("")
    st.write("")
    refresh = st.button("更新全部月營收", use_container_width=True)

if refresh:
    with st.spinner("正在查詢上市、上櫃月營收…"):
        results = core.refresh_all(data, meta)
    if any(r["count"] for r in results):
        persist("同步月營收")
    st.session_state.sync_results = results

status = []
for r in st.session_state.get("sync_results") or [
        {"market": m, "ok": True, "month": meta.get(m)} for m in core.SOURCES]:
    if r["ok"] and r["month"]:
        status.append(f"{r['market']} 已同步至 {r['month']}")
    elif r["ok"]:
        status.append(f"{r['market']} 尚未同步")
    else:
        status.append(f"{r['market']} 更新失敗" + (f"，上次 {r['month']}" if r["month"] else ""))
st.caption("　".join(status))

stock = data[code]

# ---------- 月營收 ----------
st.subheader(f"{code} {stock['name']}｜月營收")
if stock["monthly"]:
    latest = max(stock["monthly"])
    m1, m2, m3, m4 = st.columns(4)
    m1.metric(f"{latest} 營收", f"{fmt(core.to_yi(core.revenue(stock, latest)))} 億")
    m2.metric("月增率", f"{fmt(core.growth(stock, latest, 1))}%")
    m3.metric("年增率", f"{fmt(core.growth(stock, latest, 12))}%")
    m4.metric("最新月份來源", stock["monthly"][latest][1])

    series = pd.DataFrame(core.chart_series(stock))
    chart = (
        alt.Chart(series)
        .mark_line(point=False, strokeWidth=2)
        .encode(
            x=alt.X("月份:O", axis=alt.Axis(labelAngle=0, values=sorted(series["月份"].unique())[::6])),
            y=alt.Y("營收（億）:Q", title="新台幣億元"),
            color=alt.Color("數列:N", scale=alt.Scale(
                domain=["月營收", "3 個月平均", "12 個月平均"],
                range=["#007e68", "#2957a8", "#9f5e0f"]), legend=alt.Legend(orient="top", title=None)),
            tooltip=["月份", "數列", alt.Tooltip("營收（億）:Q", format=",.2f")],
        )
        .properties(height=260)
    )
    st.altair_chart(chart, use_container_width=True)

    with st.expander("查看月營收表"):
        st.dataframe(pd.DataFrame(core.monthly_table(stock)), hide_index=True,
                     use_container_width=True,
                     column_config={k: st.column_config.NumberColumn(format="%.2f") for k in
                                    ["營收（億）", "月增率 %", "年增率 %", "3 個月平均（億）", "12 個月平均（億）"]})
else:
    st.info("尚無月營收資料")

# ---------- EPS 試算 ----------
st.subheader("EPS 試算")
options = core.period_options()
opt_keys = [k for k, _ in options]
opt_label = dict(options)
cur = core.current_period()
period = st.selectbox("試算期間", opt_keys, index=opt_keys.index(cur) if cur in opt_keys else 0,
                      format_func=lambda k: opt_label[k], key=f"period_{code}")

defaults = core.default_assumptions(stock)
left, right = st.columns(2)

with left:
    st.markdown("**各月營收（億元）**")
    month_vals, month_rows = [], []
    for m in core.period_months(period):
        row = stock["monthly"].get(m)
        if row:
            v = row[0] / 100000
            st.number_input(f"{m}（{row[1]}）", value=v, disabled=True, format="%.4f", key=f"m_{code}_{m}_ro")
            month_vals.append(row[0])
            month_rows.append({"period": m, "source": row[1], "revenue": row[0]})
        else:
            v = st.number_input(f"{m}（待填預估）", value=None, min_value=0.0, format="%.4f",
                                placeholder="預估營收", key=f"m_{code}_{m}")
            month_vals.append(None if v is None else v * 100000)
            month_rows.append({"period": m, "source": "預估",
                               "revenue": None if v is None else v * 100000})
    st.caption("已公告月份自動帶入，空白月份可填預估。")

with right:
    st.markdown("**獲利假設**")
    op = st.number_input("營業利益率（%）", value=defaults["op"], format="%.4f", key=f"op_{code}")
    ratio = st.number_input("稅後／營業倍數", value=defaults["ratio"], format="%.4f", key=f"ratio_{code}")
    cap = st.number_input("股本（百萬元）", value=None if defaults["cap"] is None else float(defaults["cap"]),
                          min_value=0.0, format="%.2f", key=f"cap_{code}")
    direct = st.number_input("直接指定稅後淨利率（%）", value=None, format="%.4f",
                             placeholder="留空則用營益率 × 倍數", key=f"direct_{code}")
    st.caption(f"初始假設帶自 Excel {defaults['preset']} 的試算，可自行調整。" if defaults["preset"]
               else "請填寫公司適用的獲利假設。")

net = core.net_margin(None if op is None else op / 100, ratio, None if direct is None else direct / 100)
rev, eps = core.estimate_eps(month_vals, net, cap)

st.caption("預估 EPS ＝ 期間營收 × 稅後淨利率 ÷ 估計股數。股數按每股面額 10 元由股本換算。")
e1, e2, e3 = st.columns(3)
e1.metric("期間營收（億）", fmt(core.to_yi(rev)))
e2.metric("稅後淨利率（%）", fmt(None if net is None else net * 100))
e3.metric("預估 EPS（元）", fmt(eps))

with st.form(f"save_{code}_{period}", clear_on_submit=True):
    note = st.text_input("備註")
    if st.form_submit_button("儲存預估版本"):
        if eps is None:
            st.error("營收或獲利假設尚未填完整，無法儲存。")
        else:
            stock.setdefault("history", []).insert(0, {
                "id": str(uuid.uuid4()), "period": period, "eps": eps,
                "saved": datetime.now(core.TAIPEI).isoformat(timespec="seconds"),
                "payload": {"rev": rev, "op": None if op is None else op / 100, "ratio": ratio,
                            "net": net, "cap": cap, "note": note, "months": month_rows},
            })
            persist(f"{code} 儲存 {period} 預估 EPS")
            st.success(f"已儲存預估 EPS {fmt(eps)} 元。")

# ---------- 預估紀錄 ----------
st.subheader("預估紀錄")
st.caption("展開紀錄可查看儲存當時的數字和假設。")
any_record = False
for r in stock.get("history", []):
    any_record = True
    p = r["payload"]
    actual = stock["actual"].get(r["period"])
    diff = "" if not actual else f" · 預估差 {fmt(r['eps'] - actual[0])}"
    saved = datetime.fromisoformat(r["saved"].replace("Z", "+00:00")).astimezone(core.TAIPEI)
    with st.expander(f"{r['period']} · {fmt(r['eps'])} 元 · {saved:%Y-%m-%d %H:%M}{diff}"):
        st.write(f"營收 {fmt(core.to_yi(p['rev']))} 億，營業利益率 {fmt(None if p['op'] is None else p['op'] * 100)}%，"
                 f"稅後／營業 {fmt(p['ratio'], 3)}，稅後淨利率 {fmt(None if p.get('net') is None else p['net'] * 100)}%，股本 {fmt(p['cap'])} 百萬元。")
        st.write("、".join(f"{m['period']} {fmt(core.to_yi(m['revenue']))} 億（{m['source']}）" for m in p["months"]))
        if p.get("note"):
            st.write(p["note"])
for s in sorted(stock.get("snapshots", []), key=lambda s: s["date"], reverse=True):
    any_record = True
    with st.expander(f"Excel · {s['date']} · {fmt(s['eps'])} 元 · {s.get('label', '')}"):
        st.write(f"原表營收 {fmt(core.to_yi(s.get('rev')))} 億、營業利益率 "
                 f"{fmt(None if s.get('op') is None else s['op'] * 100)}%、稅後淨利率 "
                 f"{fmt(None if s.get('net') is None else s['net'] * 100)}%、股本 {fmt(s.get('cap'))} 百萬元。")
        if s.get("formula"):
            st.write(f"原表營收公式 `{s['formula']}`")
if not any_record:
    st.caption("尚無預估紀錄。")

# ---------- 實際 EPS ----------
st.subheader("實際 EPS")
if stock["actual"]:
    st.dataframe(pd.DataFrame([
        {"期間": k, "EPS": v[0], "營益率 %": v[1] if len(v) > 1 else None,
         "稅後率 %": v[2] if len(v) > 2 else None, "來源": v[3] if len(v) > 3 and v[3] else "Excel"}
        for k, v in sorted(stock["actual"].items(), reverse=True)
    ]), hide_index=True, use_container_width=True,
        column_config={k: st.column_config.NumberColumn(format="%.2f") for k in ["EPS", "營益率 %", "稅後率 %"]})

with st.form(f"actual_{code}_{period}"):
    cur_actual = stock["actual"].get(period)
    a = st.number_input(f"所選期間（{opt_label[period]}）實際 EPS",
                        value=None if not cur_actual else float(cur_actual[0]), format="%.2f")
    if st.form_submit_button("儲存實際值"):
        if a is None:
            st.error("請輸入實際 EPS。")
        else:
            old = stock["actual"].get(period, [None, None, None])
            stock["actual"][period] = [a, old[1] if len(old) > 1 else None,
                                       old[2] if len(old) > 2 else None, "手動"]
            persist(f"{code} 儲存 {period} 實際 EPS")
            st.success("已儲存實際 EPS。")
            st.rerun()
