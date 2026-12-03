# InstagramDownloader_CLI

用 Python 寫的 Instagram 命令列下載工具，可以下載單一貼文、整個帳號的所有貼文，以及限時動態與精選動態。

底層使用 [instagrapi](https://github.com/subzeroid/instagrapi)。

> ⚠️ 本工具使用 Instagram 非官方 API，有帳號被限制或封鎖的風險。請使用小號，並且只下載自己有權使用的內容。與 Instagram 無關，非官方工具。詳見文末「注意事項」。

---

## 功能

| 腳本 | 功能 |
|---|---|
| `download_post.py` | 下載單一（或多個）貼文：照片、影片、Reels、相簿 |
| `download_user.py` | 下載整個帳號的一般貼文 |
| `download_stories.py` | 下載限時動態（24 小時內）與所有精選動態 |
| `igclient.py` | 讀取 `.env`、登入 Instagram（內部使用） |
| `common.py` | 各腳本共用的函式：下載、檔名、進度條、錯誤判斷（內部使用） |
| `run.bat` | Windows 雙擊啟動的選單，不用每次手動輸入指令 |

共通特性：

- **增量下載**：`download_user.py` 預設只抓新貼文，遇到連續 5 則已下載的貼文就停止，不會每次都重掃整個帳號
- **不會留下殘缺檔案**：檔案先存到暫存資料夾，確認下載完整後才移進正式資料夾
- **相簿完整性檢查**：相簿只下載到一半時，重跑會自動補齊缺少的部分
- **檔名帶發文日期**：照片、影片、限時動態、精選動態的檔名開頭都是 `2026-11-30_`（本機時區），在資料夾內按名稱排序就是時間順序
- **保存貼文說明與連結**：每則貼文會多存一個同名的 `.txt`，內含貼文連結、作者、發文時間、類型與完整的文字說明
- **進度條**：下載時顯示「新下載 / 已下載過 / 失敗」的數量與用時（安裝 `tqdm` 才有，沒安裝會自動改成純文字輸出）。第一次下載或加 `--full` 時會顯示百分比與總數；增量模式因為事先不知道有幾則新貼文，只顯示「已檢查 N 則」
- **不產生空資料夾**：私人帳號沒追蹤、帳號不存在、沒有任何內容時，會在建立資料夾之前就停止
- 已下載的檔案會自動略過，中斷後重跑同一行指令即可續傳
- 批次下載時每則之間會隨機等待，降低被 Instagram 限制的風險
- **被限制時立即停止**：遇到被限流、登入失效、需要安全驗證、帳號被限制等情況，會立刻停止並說明原因與處理方式，不會繼續重試而讓情況惡化
- 一般性錯誤（單一檔案失敗）連續 3 次也會自動停止
- **私人帳號提示**：取得不到內容時，會明確告訴你是「私人帳號且沒追蹤」「追蹤請求未核准」「已封鎖」，而不是只顯示 0 則

---

## 環境需求

- Windows、macOS 或 Linux（以下指令以 Windows 為例）
- Python 3.10 以上
- 一個 Instagram 帳號（建議用小號）

---

## 安裝

### 1. 取得專案

```
git clone https://github.com/xm90271/InstagramDownloader_CLI.git
cd InstagramDownloader_CLI
```

沒有安裝 Git 的話，也可以從 GitHub 下載 ZIP 後解壓縮。

### 2. 建立並啟動虛擬環境

```
python -m venv venv
venv\Scripts\activate
```

macOS / Linux 則使用 `source venv/bin/activate`。啟動成功後，命令列最前面會出現 `(venv)`。

> 在 PowerShell 若出現「禁止執行指令碼」，先執行 `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`，或改用 cmd。

### 3. 安裝套件

```
pip install -r requirements.txt
```

---

## 設定

### 取得 sessionid

1. 用 Chrome 或 Edge 登入 [instagram.com](https://www.instagram.com)（建議用小號）。
2. 按 `F12` 開啟開發者工具，進入 **Application（應用程式）** 分頁。
3. 左側選 **Cookies → https://www.instagram.com**。
4. 找到名稱為 `sessionid` 的列，複製它的 Value。

> 取得後請不要在瀏覽器按「登出」，登出會讓 sessionid 失效，直接關閉分頁即可。

### 建立 `.env`

把專案裡的 `.env.example` 複製一份，改名為 `.env`（與 `download_user.py` 同一層），填入你的值：

```
SESSIONID=你的sessionid
DOWNLOAD_PATH=./temp
```

- `=` 前後的空格會被忽略，值可加可不加引號
- 檔名必須是 `.env`，不是 `.env.txt`
- `DOWNLOAD_PATH` 是下載檔案的存放位置，預設為專案內的 `temp` 資料夾（相對路徑以專案資料夾為基準，不受你在哪個目錄執行影響；也可以填完整路徑，例如 `D:\ig`）
- 也可以改用系統環境變數 `SESSIONID` / `DOWNLOAD_PATH`，優先順序高於 `.env`

第一次執行時，程式會自動產生 `INSTAGRAMsettings.json`（登入快取）。之後換了新的 sessionid，直接更新 `.env` 再執行即可。

---

## 使用方式

每次使用前，先進入專案資料夾並啟動虛擬環境：

```
cd /d D:\InstagramDownloader_CLI
venv\Scripts\activate
```

### 下載單一貼文

```
python download_post.py "https://www.instagram.com/p/XXXXXXXXXXX/"
```

網址須為單篇貼文連結（`/p/`、`/reel/`），並用雙引號包住。可以一次給多個網址（用空格隔開），不帶網址直接執行 `python download_post.py` 則會提示你貼上。貼成帳號首頁網址時，程式會提醒你改用 `download_user.py`。

### 下載整個帳號的貼文

```
python download_user.py 帳號名稱
```

也可以直接貼首頁網址（需加雙引號）：

```
python download_user.py "https://www.instagram.com/帳號名稱/"
```

只處理最新的 N 則：

```
python download_user.py 帳號名稱 10
```

**增量模式與完整掃描**

預設是增量模式：從最新的貼文開始往回處理，連續遇到 5 則「已完整下載」的貼文就停止。第一次下載某個帳號時資料夾是空的，所以會自然掃完全部；之後再執行就只會抓新貼文。

如果想重新檢查所有舊貼文（例如補回先前失敗或缺漏的檔案），加上 `--full`：

```
python download_user.py 帳號名稱 --full
```

### 下載限時動態與精選動態

```
python download_stories.py 帳號名稱
```

限時動態只能抓到發布後 24 小時內的，想保存的話需要當天下載；精選動態則可以一次抓完。

### 用 run.bat 快速啟動（Windows）

在檔案總管雙擊專案資料夾內的 `run.bat`，會自動啟動虛擬環境並顯示選單：

| 編號 | 功能 |
|---|---|
| 1（直接按 Enter 即為 1） | 全部下載：一般貼文 + 限時動態 + 精選動態 |
| 2 | 只下載一般貼文 |
| 3 | 只下載限時動態與精選動態 |
| 4 | 下載單一貼文（貼上貼文網址） |
| 0 | 離開 |

輸入編號後，再輸入帳號名稱或首頁網址即可。選 1 時，如果下載貼文的過程被限流、登入失效或需要驗證，會直接停止，不會接著下載限時動態。做完可以繼續選下一項。

需要指定下載數量或完整重掃（`--full`）時，請改用上面的指令。

> `run.bat` 需要先依照上面的「安裝」步驟建立好 `venv` 虛擬環境並安裝套件。

---

## 檔案存放位置

單篇貼文與整個帳號的貼文，都放在同一個 `posts` 資料夾，照片與影片混在一起：

```
temp/
└── 帳號名稱/
    ├── posts/                ← download_post.py、download_user.py
    │   ├── 2026-11-30_帳號_貼文編號.jpg
    │   ├── 2026-11-30_帳號_貼文編號.txt     ← 這則貼文的連結與文字說明
    │   ├── 2026-12-01_帳號_貼文編號.mp4
    │   └── 2026-12-02_帳號_貼文編號_1.jpg   ← 相簿的第 1 張，依序編號（相簿只有一個 .txt）
    ├── stories/              ← download_stories.py（限時動態）
    │   └── 2026-12-03_動態編號.jpg
    └── highlights/           ← download_stories.py（精選動態）
        └── 標題_編號/
            └── 2026-10-05_動態編號.mp4
```

`.txt` 說明檔的內容範例：

```
連結：https://www.instagram.com/p/XXXXXXXXXXX/
作者：帳號名稱
發文時間：2026-11-30 17:05:12（本機時區）
類型：照片
貼文編號：4035162137220442520

說明文字：
貼文的文字說明（含換行、中文、emoji）
```

**舊版下載的檔案（沒有日期的）**：執行一次 `python download_user.py 帳號名稱 --full`，程式掃描到舊貼文時會自動幫檔案補上日期前綴，並補存說明檔，**不會重新下載**。限時動態與精選動態的舊檔案，下次執行 `download_stories.py` 時也會自動補上日期。

說明檔不想要的話，把 `common.py` 裡的 `SAVE_CAPTION = True` 改成 `False`。

---

## 疑難排解

| 狀況 | 解法 |
|---|---|
| `'python' 不是內部或外部命令` | 安裝 Python 時沒勾選 Add to PATH，重新安裝並勾選 |
| `ModuleNotFoundError` | 沒有啟動虛擬環境，執行 `venv\Scripts\activate`；或還沒執行 `pip install -r requirements.txt` |
| 顯示「找不到 SESSIONID」 | `.env` 不存在、檔名錯誤（例如變成 `.env.txt`）、或裡面沒有 `SESSIONID=` 這一行 |
| 顯示「sessionid 格式不正確」 | 複製不完整。sessionid 很長（通常 40 個字元以上），請整串複製 |
| 顯示「登入失效」或 `login_required` | sessionid 過期。重新取得 sessionid、更新 `.env` 後重跑；仍異常再刪除 `INSTAGRAMsettings.json` |
| 顯示「是私人帳號，而你目前沒有追蹤它」 | 用小號先送出追蹤請求，等對方核准後再下載 |
| 顯示「取得 0 則貼文…可能還沒有發過貼文」 | 帳號確實沒有貼文，或 Instagram 暫時沒回傳資料，稍後再試 |
| 貼上帳號首頁給 `download_post.py` | 該腳本只接受單篇貼文網址；整個帳號請用 `download_user.py` |
| 顯示「[注意] Instagram 顯示共有 N 則貼文，但這次只取得 M 則」 | 不是下載失敗：那幾則沒有出現在 Instagram 回傳的清單裡（可能是受限制或共同發布的貼文，或計數有延遲）。用瀏覽器打開帳號，實際數一數首頁看得到幾則來確認 |
| 顯示「請求太頻繁，被 Instagram 限流了」 | 程式已自動停止。請等 1～2 小時以上再試，不要反覆重跑 |
| `We're sorry, but something went wrong` | 可能被暫時限制或 Instagram 改版，停止操作數小時後再試；仍無效就 `pip install -U instagrapi` |
| 連續失敗或出現驗證（challenge） | 先在瀏覽器登入該帳號完成驗證，隔一陣子再試 |
| 某個檔案打不開或特別小 | 舊版程式中斷時留下的殘缺檔，刪除該檔案後重跑（相簿則加 `--full`）；新版不會再產生殘缺檔 |
| 更新 instagrapi 後或隔一段時間突然失效 | Instagram 常更改內部介面，嘗試 `pip install -U instagrapi` |

---

## 注意事項

1. **保護你的登入憑證。** `.env` 與 `INSTAGRAMsettings.json` 等同帳號登入憑證，已列入 `.gitignore`，請勿上傳或分享給任何人。
2. **使用小號。** 本工具使用非官方 API，短時間大量請求可能導致帳號被限制或封鎖。請勿反覆執行或同時開啟多個視窗。
3. **不再使用時請清除憑證。** 刪除 `.env` 與 `INSTAGRAMsettings.json`，並到 Instagram「帳號中心 → 密碼和安全性 → 登入的位置」登出不需要的工作階段。
4. **限時動態不能補抓。** 已過期的限時動態無法取得。
5. **私人帳號。** 只有你的帳號已追蹤（且對方已核准）的私人帳號才能下載。

---

## 免責聲明

本專案僅供個人學習與備份自己的內容使用。下載、散布他人的作品可能涉及著作權、隱私與 Instagram 使用條款問題，使用者須自行承擔相關責任。作者不對因使用本工具造成的任何後果負責。

---

## 致謝與授權

- 核心函式庫：[instagrapi](https://github.com/subzeroid/instagrapi)（MIT）

本專案以 [MIT License](LICENSE) 授權。
