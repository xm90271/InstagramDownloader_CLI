"""讀取設定（.env）並建立已登入的 Instagram 客戶端。"""
import os
from pathlib import Path

from instagrapi import Client

# 所有路徑都以這個檔案所在的資料夾為基準，不論你在哪個目錄執行都一樣
BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"
SETTINGS_FILE = BASE_DIR / "INSTAGRAMsettings.json"  # 登入後的快取（含憑證，已被 .gitignore 排除）


class ConfigError(Exception):
    """設定缺漏或格式不對。訊息是要直接顯示給使用者的說明。"""


def load_env(path: Path = ENV_FILE) -> dict:
    """讀取 .env（KEY=VALUE，每行一組；# 開頭為註解；值可以加引號）"""
    values = {}
    if not path.exists():
        return values
    for raw in path.read_text(encoding="utf-8-sig").splitlines():  # utf-8-sig：容許記事本存檔時加的 BOM
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


_env = load_env()


def setting(name: str, default=None):
    """系統環境變數優先，其次是 .env 檔"""
    return os.environ.get(name) or _env.get(name) or default


_download_path = Path(setting("DOWNLOAD_PATH", "./temp")).expanduser()
DOWNLOAD_DIR = _download_path if _download_path.is_absolute() else BASE_DIR / _download_path


def create_client() -> Client:
    """用 .env 裡的 SESSIONID 登入，並把登入狀態存到 INSTAGRAMsettings.json"""
    sessionid = setting("SESSIONID")
    if not sessionid:
        raise ConfigError(
            "找不到 SESSIONID：請確認專案資料夾內有 .env 檔，內容有 SESSIONID=你的sessionid"
            "（可參考 .env.example），而且檔名是 .env，不是 .env.txt。")

    cl = Client()
    if SETTINGS_FILE.exists():
        try:
            cl.load_settings(SETTINGS_FILE)  # 沿用上次的裝置資訊，看起來比較像同一支手機
        except Exception:  # noqa: BLE001  設定檔壞掉就當作沒有
            cl = Client()

    try:
        cl.login_by_sessionid(sessionid)
    except AssertionError:
        raise ConfigError(
            "sessionid 格式不正確：請確認整串都有複製（通常 40 個字元以上，開頭是一串數字）。") from None

    try:
        cl.dump_settings(SETTINGS_FILE)
    except OSError:
        pass  # 存不了快取不影響這次使用
    return cl
