# 台股營收與 EPS 追蹤

月營收趨勢 ・ 季度與年度試算 ・ 預估歷史 —— Streamlit 版。

## 功能

- **月營收**：選擇追蹤公司，顯示最新月營收、月增率、年增率、資料來源，並畫出 24 個月的月營收、3 個月平均、12 個月平均趨勢，可展開完整月營收表。
- **更新全部月營收**：從證交所、櫃買中心 OpenAPI 抓最新「每月營業收入彙總表」，更新所有追蹤公司（當月覆蓋，上月與去年同月只補空缺）。
- **EPS 試算**：選季度或全年，已公告月份自動帶入，空白月份可填預估。
  預估 EPS ＝ 期間營收 × 稅後淨利率 ÷ 股數（股數＝股本 ÷ 面額 10 元）。
  稅後淨利率＝營業利益率 × 稅後／營業倍數，或直接指定。初始假設帶自最近一次 Excel 試算。
- **預估紀錄**：儲存預估版本，與實際 EPS 比較預估差；保留原 Excel 試算紀錄。
- **實際 EPS**：歷史實際 EPS、營益率、稅後率，可手動新增。

## 本機執行

```bash
pip install -r requirements.txt
streamlit run app.py
```

## 資料

所有資料存在 `data/companies.json`（月營收單位：新台幣千元），同步狀態在 `data/sync.json`。
從舊網站搬資料：登入舊網站後，在瀏覽器 Console 執行 `scripts/export_from_old_site.js`，把下載的 `companies.json` 放進 `data/`。

新增追蹤公司：在 `companies.json` 加一筆 `"代號": {"name": "名稱", "monthly": {}, "actual": {}, "snapshots": [], "history": []}`，再按「更新全部月營收」。

## 部署到 Streamlit Community Cloud

1. 到 <https://share.streamlit.io> 用 GitHub 登入，選這個 repo、主檔 `app.py`。
2. Streamlit Cloud 的檔案系統在重啟後會還原。若要讓「儲存預估／實際值／同步」永久保存，在 App 的 **Settings → Secrets** 加上：

```toml
GITHUB_TOKEN = "github_pat_..."   # Fine-grained token，只給這個 repo 的 Contents: Read and write
GITHUB_REPO = "你的帳號/tw-revenue-eps-tracker"
GITHUB_BRANCH = "main"
```

設定後每次儲存都會把 `data/*.json` commit 回 repo。
