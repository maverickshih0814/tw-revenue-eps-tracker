"""資料處理與計算邏輯（不依賴 Streamlit，方便測試）。

資料格式（data/companies.json）：
{
  "3293": {
    "name": "鈊象",
    "monthly":   {"2026-10": [2227767, "櫃買中心"], ...},   # 單位：新台幣千元
    "actual":    {"2026Q3": [12.46, 61.65, 52.05, "Excel"], ...},  # EPS, 營益率%, 稅後率%, 來源
    "snapshots": [{"date": "2026-11-06", "eps": 12.09, "rev": 6793731.57,
                   "op": 0.59, "net": 0.5015, "cap": 2818,
                   "formula": "=F14*1.19-F5", "label": "部分營收"}],
    "history":   [{"id": "...", "period": "2026Q4", "eps": 12.3, "saved": "ISO 時間",
                   "payload": {...}}]
  }
}
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone, timedelta
from pathlib import Path

import requests

TAIPEI = timezone(timedelta(hours=8))
DATA_FILE = Path(__file__).parent / "data" / "companies.json"
META_FILE = Path(__file__).parent / "data" / "sync.json"

# 公開資料：上市（證交所）、上櫃（櫃買中心）每月營業收入彙總表
SOURCES = {
    "證交所": "https://openapi.twse.com.tw/v1/opendata/t187ap05_L",
    "櫃買中心": "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap05_O",
}


# ---------- 讀寫資料 ----------
def load_data(path: Path = DATA_FILE) -> dict:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def save_data(data: dict, path: Path = DATA_FILE) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    path.write_text(text, encoding="utf-8")
    return text


def load_meta() -> dict:
    return json.loads(META_FILE.read_text(encoding="utf-8")) if META_FILE.exists() else {}


def save_meta(meta: dict) -> str:
    META_FILE.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(meta, ensure_ascii=False, indent=1)
    META_FILE.write_text(text, encoding="utf-8")
    return text


# ---------- 月份工具 ----------
def month_shift(month: str, offset: int) -> str:
    y, m = map(int, month.split("-"))
    idx = y * 12 + (m - 1) + offset
    return f"{idx // 12:04d}-{idx % 12 + 1:02d}"


def period_months(period: str) -> list[str]:
    """'2026Q3' -> 7~9 月；'2026FY' -> 1~12 月。"""
    year = period[:4]
    if period.endswith("FY"):
        return [f"{year}-{m:02d}" for m in range(1, 13)]
    q = int(period[-1])
    return [f"{year}-{m:02d}" for m in range((q - 1) * 3 + 1, q * 3 + 1)]


def period_options(today: date | None = None) -> list[tuple[str, str]]:
    today = today or datetime.now(TAIPEI).date()
    out = []
    for year in range(today.year + 1, 2020, -1):
        for p in ["Q4", "Q3", "Q2", "Q1", "FY"]:
            out.append((f"{year}{p}", f"{year} {'全年' if p == 'FY' else p}"))
    return out


def current_period(today: date | None = None) -> str:
    today = today or datetime.now(TAIPEI).date()
    return f"{today.year}Q{(today.month - 1) // 3 + 1}"


# ---------- 月營收趨勢 ----------
def revenue(stock: dict, month: str):
    row = stock["monthly"].get(month)
    return row[0] if row else None


def growth(stock: dict, month: str, lag: int):
    cur, prev = revenue(stock, month), revenue(stock, month_shift(month, -lag))
    if cur is None or not prev:
        return None
    return (cur / prev - 1) * 100


def moving_avg(stock: dict, month: str, n: int):
    vals = [revenue(stock, month_shift(month, -i)) for i in range(n)]
    if any(v is None for v in vals):
        return None
    return sum(vals) / n


def monthly_table(stock: dict) -> list[dict]:
    rows = []
    for m in sorted(stock["monthly"], reverse=True):
        rows.append({
            "月份": m,
            "營收（億）": to_yi(revenue(stock, m)),
            "月增率 %": growth(stock, m, 1),
            "年增率 %": growth(stock, m, 12),
            "3 個月平均（億）": to_yi(moving_avg(stock, m, 3)),
            "12 個月平均（億）": to_yi(moving_avg(stock, m, 12)),
            "來源": stock["monthly"][m][1],
        })
    return rows


def chart_series(stock: dict, months: int = 24) -> list[dict]:
    if not stock["monthly"]:
        return []
    latest = max(stock["monthly"])
    out = []
    for i in range(months):
        m = month_shift(latest, i - months + 1)
        for label, v in (("月營收", revenue(stock, m)),
                         ("3 個月平均", moving_avg(stock, m, 3)),
                         ("12 個月平均", moving_avg(stock, m, 12))):
            if v is not None:
                out.append({"月份": m, "數列": label, "營收（億）": v / 100000})
    return out


def to_yi(thousand):
    """千元 -> 億元"""
    return None if thousand is None else thousand / 100000


# ---------- EPS 試算 ----------
def net_margin(op, ratio, direct):
    """op / direct 為小數（0.59 = 59%）。直接指定稅後淨利率優先。"""
    if direct is not None:
        return direct
    if op is None or ratio is None:
        return None
    return op * ratio


def estimate_eps(month_revenues: list, net, cap):
    """month_revenues：千元；cap：股本（百萬元），面額 10 元。
    EPS = 營收(千元)*1000 * 稅後率 / (股本*1e6/10) = 營收 * 稅後率 / (股本 * 100)
    """
    if not month_revenues or any(v is None for v in month_revenues):
        return None, None
    rev = sum(month_revenues)
    if net is None or not cap or cap <= 0:
        return rev, None
    return rev, rev * net / (cap * 100)


def default_assumptions(stock: dict) -> dict:
    s = stock["snapshots"][0] if stock.get("snapshots") else None
    if not s:
        return {"op": None, "ratio": 1.0, "cap": None, "preset": None}
    op = s.get("op")
    ratio = (s["net"] / op) if op and s.get("net") is not None else 1.0
    return {"op": None if op is None else round(op * 100, 10),
            "ratio": round(ratio, 10), "cap": s.get("cap"), "preset": s.get("date")}


# ---------- 同步月營收 ----------
def roc_to_month(roc: str) -> str | None:
    """'11510' -> '2026-10'"""
    roc = str(roc).strip()
    if len(roc) < 4 or not roc.isdigit():
        return None
    return f"{int(roc[:-2]) + 1911:04d}-{int(roc[-2:]):02d}"


def _num(v):
    try:
        return int(float(str(v).replace(",", "")))
    except (TypeError, ValueError):
        return None


def fetch_market(url: str, timeout: int = 30) -> list[dict]:
    r = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
    r.raise_for_status()
    return r.json()


def merge_market(data: dict, rows: list[dict], market: str) -> tuple[str | None, int]:
    """把官方彙總表併入追蹤清單。回傳 (資料月份, 更新筆數)。"""
    month, count = None, 0
    for row in rows:
        code = str(row.get("公司代號", "")).strip()
        if code not in data:
            continue
        m = roc_to_month(row.get("資料年月", ""))
        if not m:
            continue
        month = max(month or m, m)
        monthly = data[code]["monthly"]
        updates = {
            m: _num(row.get("營業收入-當月營收")),
            month_shift(m, -1): _num(row.get("營業收入-上月營收")),
            month_shift(m, -12): _num(row.get("營業收入-去年當月營收")),
        }
        for mm, v in updates.items():
            if v is None:
                continue
            # 當月一律以官方值覆蓋；上月、去年同月只補空缺
            if mm == m or mm not in monthly:
                if monthly.get(mm) != [v, market]:
                    monthly[mm] = [v, market]
                    count += 1
    return month, count


def refresh_all(data: dict, meta: dict) -> list[dict]:
    results = []
    for market, url in SOURCES.items():
        try:
            month, count = merge_market(data, fetch_market(url), market)
            meta[market] = month or meta.get(market)
            results.append({"market": market, "ok": True, "month": meta[market], "count": count})
        except Exception as e:  # noqa: BLE001
            results.append({"market": market, "ok": False, "month": meta.get(market),
                            "count": 0, "error": str(e)})
    return results


# ---------- 選用：把資料寫回 GitHub（Streamlit Cloud 的檔案系統重啟後會重置） ----------
def push_to_github(path_in_repo: str, text: str, message: str,
                   token: str | None = None, repo: str | None = None,
                   branch: str = "main") -> bool:
    token = token or os.environ.get("GITHUB_TOKEN")
    repo = repo or os.environ.get("GITHUB_REPO")
    if not token or not repo:
        return False
    import base64
    api = f"https://api.github.com/repos/{repo}/contents/{path_in_repo}"
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    r = requests.get(api, headers=headers, params={"ref": branch}, timeout=30)
    sha = r.json().get("sha") if r.status_code == 200 else None
    body = {"message": message, "branch": branch,
            "content": base64.b64encode(text.encode("utf-8")).decode()}
    if sha:
        body["sha"] = sha
    r = requests.put(api, headers=headers, json=body, timeout=30)
    r.raise_for_status()
    return True
