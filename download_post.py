import argparse
import random
import sys
import time
from urllib.parse import urlparse

from igclient import DOWNLOAD_DIR
from common import (add_date_to_existing, build_items, cl, clean_tmp,
                    date_prefix, describe_error, fatal_reason, fetch, media_index,
                    save_caption_if_missing, say)

MAX_CONSECUTIVE_FAIL = 3
POST_SEGMENTS = ("p", "reel", "reels", "tv")  # 單篇貼文網址的路徑關鍵字


def parse_args():
    p = argparse.ArgumentParser(description="下載單一（或多個）Instagram 貼文：照片、影片、Reels、相簿")
    p.add_argument("urls", nargs="*", help="貼文網址（可一次給多個，網址要用雙引號包住）")
    return p.parse_args()


def resolve_media_pk(url: str):
    """
    貼文網址 → media pk。
    不是單篇貼文網址（例如帳號首頁）時，回傳 (None, 給使用者的說明)。
    """
    raw = url.strip()
    if "instagram.com" not in raw.lower():
        return None, "這不是單篇貼文的網址（應該像 https://www.instagram.com/p/XXXX/ 或 /reel/XXXX/）。"
    if "://" not in raw:
        raw = "https://" + raw
    parts = [seg for seg in urlparse(raw).path.split("/") if seg]

    if parts and parts[0] == "share":  # 分享連結要先跟著轉址才知道真正的貼文代碼
        try:
            resp = cl.public.get(raw, allow_redirects=False, timeout=15)
            location = resp.headers.get("Location") or resp.headers.get("location") or ""
            parts = [seg for seg in urlparse(location).path.split("/") if seg]
        except Exception:  # noqa: BLE001
            return None, "這是分享連結，無法解析。請在瀏覽器打開後，複製網址列的完整網址再試一次。"

    for i, seg in enumerate(parts[:-1]):
        if seg in POST_SEGMENTS:
            return cl.media_pk_from_code(parts[i + 1]), None

    if len(parts) == 1:
        return None, ("這是帳號首頁網址，不是單篇貼文。\n"
                      "  下載整個帳號請用 download_user.py（或雙擊 run.bat 選 1 或 2）。")
    return None, "這不是單篇貼文的網址（應該像 https://www.instagram.com/p/XXXX/ 或 /reel/XXXX/）。"


def download_one(url: str):
    """下載一則貼文。回傳 ('ok' | 'skipped', 資料夾, 檔案數)"""
    pk, problem = resolve_media_pk(url)
    if problem:
        raise ValueError(problem)

    m = cl.media_info(pk)
    owner = m.user.username
    folder = DOWNLOAD_DIR / owner / "posts"
    clean_tmp(folder)
    index = media_index(folder)

    base = f"{owner}_{m.pk}"
    prefix = date_prefix(getattr(m, "taken_at", None))
    items = build_items(m, base)
    for stem, _, _ in items:
        add_date_to_existing(index, stem, prefix)
    missing = [it for it in items if it[0] not in index]

    for stem, file_url, is_video in missing:
        index[stem] = fetch(file_url, prefix + stem, folder, is_video)
    save_caption_if_missing(folder, m, prefix, base, len(items))
    clean_tmp(folder)
    return ("ok" if missing else "skipped"), folder, len(missing)


def main():
    args = parse_args()
    urls = args.urls or [input("貼文網址: ").strip()]
    urls = [u for u in urls if u]

    ok = skipped = failed = consecutive_fail = 0
    stop_msg = None

    try:
        for n, url in enumerate(urls, 1):
            prefix = f"[{n}/{len(urls)}] " if len(urls) > 1 else ""
            try:
                status, folder, count = download_one(url)
            except ValueError as e:  # 網址不對：不是 Instagram 的錯，也不用等待
                failed += 1
                say(f"{prefix}{e}")
                continue
            except Exception as e:  # noqa: BLE001
                reason = fatal_reason(e)
                if reason:  # 被限制、登入失效、需要驗證 → 立刻停止
                    stop_msg = reason
                    break
                failed += 1
                consecutive_fail += 1
                say(f"{prefix}無法下載：{describe_error(e)}\n"
                    f"  可能原因：私人帳號且你沒有追蹤、貼文已刪除，或網址不正確。")
                if consecutive_fail >= MAX_CONSECUTIVE_FAIL:
                    stop_msg = f"連續失敗 {MAX_CONSECUTIVE_FAIL} 次，可能被限制或網路有問題，已停止。請稍後再試。"
                    break
            else:
                consecutive_fail = 0
                if status == "ok":
                    ok += 1
                    say(f"{prefix}已下載 {count} 個檔案 → {folder}")
                else:
                    skipped += 1
                    say(f"{prefix}已下載過，略過 → {folder}")

            if n < len(urls):
                time.sleep(random.uniform(3, 8))  # 多個網址之間隨機等待
    except KeyboardInterrupt:
        stop_msg = "已手動中斷。已下載的檔案都是完整的。"

    if stop_msg:
        print(f"\n[已停止] {stop_msg}")
    print(f"結果：新下載 {ok} 則，已下載過 {skipped} 則，失敗 {failed} 則")
    if stop_msg or failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
