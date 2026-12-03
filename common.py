"""download_user.py 與 download_stories.py 共用的小工具。"""
import os
import re
import shutil
import sys
from pathlib import Path

import requests
from instagrapi import exceptions as ex

# ---------------------------------------------------------------------------
# 錯誤判斷：哪些錯誤要「立刻停止」，並用白話告訴使用者怎麼辦
# ---------------------------------------------------------------------------

MSG_LOGIN = ("登入失效：sessionid 可能已過期，或帳號已被登出。\n"
             "  請到瀏覽器重新登入小號、複製新的 sessionid 更新 .env，\n"
             "  並刪除 INSTAGRAMsettings.json 後再試。")
MSG_CHALLENGE = ("Instagram 要求安全驗證。\n"
                 "  請先在瀏覽器登入這個帳號完成驗證，隔一陣子再試。")
MSG_RESTRICTED = ("這個帳號的操作被 Instagram 暫時限制（或封鎖）。\n"
                  "  請停止使用至少數小時到一天，並到瀏覽器登入看看有沒有通知。")
MSG_RATE = ("請求太頻繁，被 Instagram 限流了。\n"
            "  請停止操作至少 1～2 小時再試，不要反覆重試，否則會被限制更久。")
MSG_FORBIDDEN = ("Instagram 拒絕存取（403）。\n"
                 "  可能被限制，或 sessionid 已失效。請先停手，到瀏覽器確認帳號狀態。")
MSG_UPGRADE = ("Instagram 要求更新客戶端版本。\n"
               "  請執行 pip install -U instagrapi 後再試。")


def _classes(*names):
    """依名稱取得 instagrapi 的例外類別（不同版本缺少的名稱會自動略過）"""
    return tuple(getattr(ex, n) for n in names if hasattr(ex, n))


_UPGRADE = _classes("ClientNeedsUpgradeError")
_LOGIN = _classes("LoginRequired", "ClientLoginRequired", "ClientUnauthorizedError",
                  "BadCredentials", "BadPassword", "ReloginAttemptExceeded")
_CHALLENGE = _classes("ChallengeError", "CaptchaChallengeRequired", "TwoFactorRequired")
_RESTRICTED = _classes("AccountSuspended", "SentryBlock", "FeedbackRequired",
                       "ProxyAddressIsBlocked")
_RATE = _classes("PleaseWaitFewMinutes", "RateLimitError", "ClientThrottledError")
_FORBIDDEN = _classes("ClientForbiddenError")
_PRIVATE = _classes("PrivateAccount")
_UNKNOWN = _classes("UnknownError")


class StopRun(Exception):
    """需要立刻停止整個流程。訊息就是要顯示給使用者看的原因。"""


def fatal_reason(e: Exception):
    """
    判斷這個錯誤是不是「繼續試只會更糟」的類型。
    是 → 回傳給使用者看的說明；只是單一檔案的普通失敗 → 回傳 None。
    """
    # 注意順序：ClientNeedsUpgradeError 是 UnknownError 的子類別，要先判斷
    if _UPGRADE and isinstance(e, _UPGRADE):
        return MSG_UPGRADE
    if _LOGIN and isinstance(e, _LOGIN):
        return MSG_LOGIN
    if _CHALLENGE and isinstance(e, _CHALLENGE):
        return MSG_CHALLENGE
    if _RESTRICTED and isinstance(e, _RESTRICTED):
        return MSG_RESTRICTED
    if _RATE and isinstance(e, _RATE):
        return MSG_RATE
    if _FORBIDDEN and isinstance(e, _FORBIDDEN):
        return MSG_FORBIDDEN
    if isinstance(e, requests.HTTPError) and getattr(e.response, "status_code", None) == 429:
        return MSG_RATE
    return None


def is_private_account_error(e: Exception) -> bool:
    return bool(_PRIVATE) and isinstance(e, _PRIVATE)


def describe_error(e: Exception) -> str:
    """把任何錯誤轉成一段簡短、看得懂的說明"""
    reason = fatal_reason(e)
    if reason:
        return reason
    first_line = (str(e).splitlines() or [""])[0][:200]
    text = f"{type(e).__name__}: {first_line}" if first_line else type(e).__name__
    if _UNKNOWN and isinstance(e, _UNKNOWN):
        text += ("\n  Instagram 回傳了不明確的錯誤，常見原因是被暫時限制，或 Instagram 改版。"
                 "\n  請先停手一陣子；若一直如此，試試 pip install -U instagrapi。")
    return text


# ---------------------------------------------------------------------------
# 登入（用 .env 的 sessionid），失敗時給出友善說明，不顯示一大串錯誤追蹤
# ---------------------------------------------------------------------------
from igclient import ConfigError, create_client  # noqa: E402

try:
    cl = create_client()
except ConfigError as _e:
    sys.exit(str(_e))
except Exception as _e:  # noqa: BLE001
    sys.exit(f"登入失敗：\n  {describe_error(_e)}")

TMP_NAME = ".tmp"  # 暫存資料夾：檔案下載完整後才會搬到正式位置


# ---------------------------------------------------------------------------
# 帳號相關
# ---------------------------------------------------------------------------

def parse_username(text: str) -> str:
    """從帳號名稱或首頁網址取出帳號名稱"""
    text = text.strip()
    if "instagram.com/" in text:
        text = text.split("instagram.com/")[1]
    return text.split("/")[0].split("?")[0].lstrip("@")


def resolve_user(username: str):
    """
    取得帳號資訊（user_id_from_username 內部也是做同一個請求，所以不會增加請求量）。
    找不到帳號、私人帳號且沒追蹤等「無法下載」的情況，會在建立任何資料夾之前就結束。
    """
    try:
        info = cl.user_info_by_username(username.strip().lower())
    except ex.UserNotFound:
        sys.exit(f"找不到帳號「{username}」，請確認名稱拼寫是否正確。")
    except Exception as e:  # noqa: BLE001
        sys.exit(describe_error(e))

    if getattr(info, "is_private", False):
        # 只有私人帳號才多查一次追蹤狀態
        hint = account_hint(str(info.pk), username)
        if hint:
            print(f"[已停止] {hint}")
            sys.exit(1)
    return info


def account_hint(user_id: str, username: str):
    """
    帳號取不到任何內容時呼叫，檢查常見原因。
    只在「沒有內容」時才多發一次請求，平常不會增加請求量。
    查得出原因就回傳說明文字，查不出來回傳 None。
    """
    try:
        rel = cl.user_friendship_v1(user_id)
    except Exception as e:  # noqa: BLE001
        return fatal_reason(e)

    if getattr(rel, "blocking", False):
        return f"你已封鎖 {username}，解除封鎖後才能下載。"
    if getattr(rel, "is_private", False) and not getattr(rel, "following", False):
        if getattr(rel, "outgoing_request", False):
            return (f"{username} 是私人帳號。你已送出追蹤請求，但對方還沒核准，\n"
                    "  核准後才能下載。")
        return (f"{username} 是私人帳號，而你目前沒有追蹤它。\n"
                "  需要先追蹤並獲得對方核准，才能下載內容。")
    return None


def explain_list_error(e: Exception, user_id: str, username: str, what: str) -> str:
    """
    「取得貼文/限時動態清單」失敗時，產生要顯示的說明。
    Instagram 對私人帳號沒追蹤等情況，有時只回傳含糊的 UnknownError，
    所以遇到非致命的錯誤時，多查一次帳號狀態，找得出原因就直接告訴你。
    （只在出錯時才多發這一次請求）
    """
    if is_private_account_error(e):
        return (account_hint(user_id, username)
                or f"{username} 是私人帳號，你需要先追蹤並獲得核准。")
    if fatal_reason(e):
        return describe_error(e)
    hint = account_hint(user_id, username)
    if hint:
        return f"{hint}\n  （Instagram 回傳的原始錯誤：{type(e).__name__}）"
    return f"{what}時出錯：{describe_error(e)}"


# ---------------------------------------------------------------------------
# 進度條（沒安裝 tqdm 時自動改成純文字，程式照常執行）
# ---------------------------------------------------------------------------
try:
    from tqdm import tqdm as _tqdm
except ImportError:  # pragma: no cover
    _tqdm = None
    print("（提示：安裝 tqdm 可以顯示進度條：pip install tqdm）")


class _NoBar:
    def step(self, kind: str, n: int = 1): pass
    def close(self): pass


class _Bar:
    """
    自訂進度條。
    - 已知總數（完整掃描／第一次下載）：  名稱 計數  30%|██████    | 3/10  用時 00:01
    - 總數未知（增量模式，不知道有幾則新貼文）：名稱 已檢查 3 則 | 計數  用時 00:01
    計數 = 新下載 / 已下載過（不重複下載）/ 失敗
    """

    def __init__(self, total, name: str):
        self._name = name
        self._known_total = bool(total)
        self._n = 0
        self._counts = {"ok": 0, "skipped": 0, "failed": 0}
        fmt = ("{desc}  {percentage:3.0f}%|{bar:20}| {n_fmt}/{total_fmt}  用時 {elapsed}"
               if self._known_total else "{desc}  用時 {elapsed}")
        self._bar = _tqdm(total=total if self._known_total else None,
                          bar_format=fmt, mininterval=0.2)
        self._refresh()

    def _refresh(self):
        c = self._counts
        counts = f"新下載 {c['ok']} | 已下載過 {c['skipped']} | 失敗 {c['failed']}"
        if self._known_total:
            desc = f"{self._name} {counts}"
        else:
            desc = f"{self._name} 已檢查 {self._n} 則 | {counts}"
        self._bar.set_description_str(desc)

    def step(self, kind: str, n: int = 1):
        """處理完一則：kind 是 'ok'（新下載）、'skipped'（已下載過）或 'failed'（失敗）"""
        self._counts[kind] += n
        self._n += n
        self._bar.update(n)
        self._refresh()

    def close(self):
        self._bar.close()


def progress(total, name: str):
    """建立進度條。total 為 None 代表總數未知"""
    if _tqdm is None:
        return _NoBar()
    return _Bar(total, name)


def say(msg: str) -> None:
    """在進度條上方印出訊息，不會把進度條弄亂"""
    if _tqdm is None:
        print(msg)
    else:
        _tqdm.write(msg)


# ---------------------------------------------------------------------------
# 檔案處理
# ---------------------------------------------------------------------------

def safe_name(text: str) -> str:
    """把字串轉成 Windows 可用的資料夾/檔案名稱"""
    text = re.sub(r'[\\/:*?"<>|]', "_", text).strip().rstrip(". ")
    return text or "untitled"


DATE_PREFIX = re.compile(r"^\d{4}-\d{2}-\d{2}_")


def norm_stem(stem: str) -> str:
    """去掉檔名開頭的日期前綴，讓有日期、沒日期的舊檔案都能用同一個名稱比對"""
    return DATE_PREFIX.sub("", stem, count=1)


def date_prefix(dt) -> str:
    """datetime → '2026-11-30_'（轉成本機時區）。沒有時間資料就回傳空字串"""
    if not dt:
        return ""
    try:
        return dt.astimezone().strftime("%Y-%m-%d_")
    except Exception:  # noqa: BLE001
        return ""


def media_index(folder: Path) -> dict:
    """資料夾內已完成的媒體檔：{去掉日期的檔名: 檔案路徑}。說明文字（.txt）不算。"""
    index = {}
    if not folder.exists():
        return index
    for p in folder.iterdir():
        if p.is_file() and p.suffix.lower() != ".txt":
            key = norm_stem(p.stem)
            # 同名有多個時，優先保留已有日期前綴的
            if key not in index or DATE_PREFIX.match(p.stem):
                index[key] = p
    return index


def add_date_to_existing(index: dict, key: str, prefix: str) -> None:
    """舊版下載的檔案沒有日期前綴，掃到時順便補上（不需要額外請求）"""
    p = index.get(key)
    if not p or not prefix or DATE_PREFIX.match(p.stem):
        return
    new = p.with_name(prefix + p.name)
    if not new.exists():
        try:
            os.replace(p, new)
            index[key] = new
        except OSError:
            pass


def write_text_atomic(path: Path, text: str) -> None:
    """先寫到 .tmp 再搬過去，避免留下寫到一半的文字檔"""
    tmp_dir = path.parent / TMP_NAME
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_file = tmp_dir / path.name
    tmp_file.write_text(text, encoding="utf-8")
    os.replace(tmp_file, path)
    try:
        tmp_dir.rmdir()
    except OSError:
        pass


def clean_tmp(folder: Path) -> None:
    """清掉上次中斷留下的暫存檔"""
    shutil.rmtree(folder / TMP_NAME, ignore_errors=True)


def fetch(url: str, stem: str, folder: Path, is_video: bool) -> Path:
    """
    下載單一檔案。先存到 folder/.tmp，確認完整後才搬到 folder，
    所以 folder 裡出現的檔案一定是下載完成的。
    """
    folder.mkdir(parents=True, exist_ok=True)
    tmp_dir = folder / TMP_NAME
    tmp_dir.mkdir(exist_ok=True)

    # 一次只會有一個檔案在下載，先清掉殘留的暫存檔
    for old in tmp_dir.iterdir():
        try:
            old.unlink()
        except OSError:
            pass

    if is_video:
        tmp_file = cl.video_download_by_url(url, filename=stem, folder=tmp_dir)
    else:
        tmp_file = cl.photo_download_by_url(url, filename=stem, folder=tmp_dir)

    tmp_file = Path(tmp_file)
    if not tmp_file.exists() or tmp_file.stat().st_size == 0:
        raise IOError(f"下載的檔案是空的：{stem}")

    final = folder / tmp_file.name
    os.replace(tmp_file, final)

    try:
        tmp_dir.rmdir()  # 空了就順手刪掉
    except OSError:
        pass
    return final


# ---------------------------------------------------------------------------
# 貼文處理（download_user.py 與 download_post.py 共用）
# ---------------------------------------------------------------------------

SAVE_CAPTION = True  # 是否同時存下貼文的文字說明與連結（.txt）


def build_items(m, base):
    """回傳這則貼文需要的檔案清單：[(檔名不含日期與副檔名, 網址, 是否為影片), ...]"""
    if m.media_type == 8:  # 相簿
        items = []
        for idx, r in enumerate(m.resources, 1):
            stem = f"{base}_{idx}"
            if r.media_type == 2:
                items.append((stem, str(r.video_url), True))
            else:
                items.append((stem, str(r.thumbnail_url), False))
        return items
    if m.media_type == 2:  # 影片 / Reels / IGTV
        return [(base, str(m.video_url), True)]
    if m.media_type == 1:  # 照片
        return [(base, str(m.thumbnail_url), False)]
    raise ValueError(f"不支援的類型：{m.media_type}")


def caption_text(m, n_files):
    """產生貼文說明檔的內容：連結、作者、發文時間、類型、文字說明"""
    code = getattr(m, "code", "")
    link = f"https://www.instagram.com/p/{code}/" if code else "（無）"

    taken = getattr(m, "taken_at", None)
    try:
        when = taken.astimezone().strftime("%Y-%m-%d %H:%M:%S") + "（本機時區）"
    except Exception:  # noqa: BLE001
        when = "（未知）"

    if m.media_type == 8:
        kind = f"相簿（{n_files} 個檔案）"
    elif m.media_type == 2:
        kind = "Reels" if getattr(m, "product_type", "") == "clips" else "影片"
    else:
        kind = "照片"

    return (f"連結：{link}\n"
            f"作者：{m.user.username}\n"
            f"發文時間：{when}\n"
            f"類型：{kind}\n"
            f"貼文編號：{m.pk}\n"
            f"\n"
            f"說明文字：\n{getattr(m, 'caption_text', '') or '（沒有說明文字）'}\n")


def save_caption_if_missing(folder, m, prefix, base, n_files):
    """說明檔不存在才寫入。失敗只顯示警告，不影響媒體檔下載。"""
    if not SAVE_CAPTION:
        return
    path = folder / f"{prefix}{base}.txt"
    if path.exists():
        return
    try:
        write_text_atomic(path, caption_text(m, n_files))
    except Exception as e:  # noqa: BLE001
        say(f"  說明文字儲存失敗（不影響媒體檔）：{e}")
