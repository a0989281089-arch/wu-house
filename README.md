# 吳國禎 店經理 個人網站(wukuochen.tw)

信義房屋中科店 店經理 吳國禎 的個人網站,用 GitHub Pages 架設,網域 wukuochen.tw(在 Gandi 購買)。

## 給接手修改的人(或 AI)看的重點

### 可以修改的檔案
- `index.html`:首頁(關於我、商圈、物件、服務、買賣流程、試算工具、徵才、聯絡)。版面、文字、樣式都寫在這一個檔案裡。
- `communities.html`:社區行情地圖頁。
- `photo.jpg`、`logo.png`、`og.png`(LINE/Facebook 分享預覽圖)、`favicon.png`。

### 不要修改或刪除的檔案(每週自動更新會用到)
| 檔案/資料夾 | 用途 |
|---|---|
| `listings.json` | 在售物件資料,每週一 06:13 由 GitHub 自動流程(`.github/workflows/sinyi.yml` + `scripts/fetch_sinyi.py`)從信義官網更新 |
| `data/` | 社區名單、座標、實價登錄資料 |
| `community/` | 200 個社區行情頁,由程式自動產生(要改社區頁請改 `scripts/build_pages.py`,不要直接改 html) |
| `scripts/` | 產生社區頁、下載實價登錄、查座標的程式 |
| `.github/workflows/` | GitHub 自動流程 |
| `CNAME` | 網域設定,刪掉網站就會連不到 wukuochen.tw |
| `sitemap.xml`、`robots.txt` | 給 Google 收錄用 |

### 修改 index.html 時要保留的部分
- 「最新好案」物件區:會用 `fetch('listings.json')` 讀取物件資料,卡片由 JavaScript 產生。listings.json 每筆物件的欄位:
  `t` 標題、`road` 路名、`area` 區域(逢甲/中科/國安一路/世貿/水湳)、`type` 房型、`age` 屋齡、`ping` 坪數、`layout` 格局、`price` 總價(萬)、`car` 是否含車位、`url` 信義物件網址、`cm` 社區名、`tg` 標籤(降價/急售/賠售/店長推薦)。
  物件照片網址規則:`https://res.sinyi.com.tw/buy/<物件代碼>/smallimg/A.JPG`。
- 「社區行情」區塊會讀取 `data/` 裡的檔案,連到 `community/<社區代碼>.html`。
- `<head>` 裡的 description、og:*、canonical 標籤(分享預覽與 Google 搜尋用)。

### 固定資料
- LINE:https://line.me/ti/p/tVweMe2bYz
- 手機:0989-281-089、0963-378-119;分店電話 04-2369-2765
- 地址:台中市西屯區福雅路 141 號(信義房屋 中科店)
- 營業員證號:(105)登字第306740號(換發)
- 徵才推薦碼:359856

### 自動流程(都在 GitHub 上執行,不需要任何 AI)
1. 每週一 06:13「信義物件與社區資料」:更新 listings.json、data/communities_raw.json
2. 接著自動跑「社區座標查詢」與「社區分析頁」:更新座標、下載實價登錄、重新產生 community/*.html 和 sitemap.xml

### 怎麼上線
改好的檔案 commit 到 `main` 分支,GitHub Pages 約 1~2 分鐘後自動更新 https://wukuochen.tw 。
