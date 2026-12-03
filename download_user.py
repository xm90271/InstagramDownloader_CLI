import argparse
import random
import sys
import time

from igclient import DOWNLOAD_DIR
from common import (account_hint, add_date_to_existing, build_items, cl,
                    clean_tmp, date_prefix, describe_error, explain_list_error, fatal_reason,
                    fetch, media_index, parse_username, progress, resolve_user,
                    save_caption_if_missing, say)

PAGE_SIZE = 33           # 每次向 Instagram 要幾則貼文
STOP_AFTER_KNOWN = 5     # 增量模式：連續遇到幾則「已完整下載」的貼文就停止
MAX_CONSECUTIVE_FAIL = 3 # 一般錯誤連續失敗幾次就停止


def parse_args():
    p = argparse.ArgumentParser(description="下載 Instagram 帳號的一般貼文（照片、影片、Reels、相簿）")
    p.add_argument("username", nargs="?", help="帳號名稱或首頁網址")
    p.add_argument("limit", nargs="?", type=int, default=0,
                   help="只處理最新的 N 則貼文（預設 0 = 不限）")
    p.add_argument("--full", action="store_true",
                   help="完整掃描所有貼文，不會因為遇到已下載的貼文而提前停止")
    return p.parse_args()


def iter_medias(user_id):
    """一頁一頁取得貼文（新到舊）。呼叫端提前停止時，就不會再多要下一頁。"""
    cursor = ""
    while True:
        page, cursor = cl.user_medias_paginated(user_id, amount=PAGE_SIZE, end_cursor=cursor)
        for m in page:
            yield m
        if not cursor or not page:
            return
        time.sleep(random.uniform(2, 5))


def main():
    args = parse_args()
    target = args.username or input("帳號名稱或首頁網址: ")
    username = parse_username(target)

    # 先確認帳號可以下載（找不到、私人帳號沒追蹤都會在這裡結束，不會建立任何資料夾）
    info = resolve_user(username)
    user_id = str(info.pk)
    username = getattr(info, "username", username) or username

    folder = DOWNLOAD_DIR / username / "posts"  # 資料夾在第一次真的存檔時才會建立
    clean_tmp(folder)
    index = media_index(folder)

    if args.full:
        print(f"帳號 {username}：完整掃描模式")
    else:
        print(f"帳號 {username}：增量模式（連續遇到 {STOP_AFTER_KNOWN} 則已下載的貼文就停止；要完整掃描請加 --full）")

    # 進度條總數：只有「會掃完全部」的情況才知道，增量模式提前停止時總數未知
    total = None
    media_count = getattr(info, "media_count", 0) or 0
    if (args.full or not index) and media_count:
        total = min(args.limit, media_count) if args.limit else media_count
    bar = progress(total, f"貼文 {username}")

    seen = ok = skipped = failed = streak = consecutive_fail = 0
    stop_msg = None  # 不為 None 代表「被迫提前停止」，內容是原因
    interrupted = False
    completed = False  # True = 貼文清單自然走到盡頭（不是被提前停止、限制數量或出錯）

    try:
        for m in iter_medias(user_id):
            seen += 1
            base = f"{m.user.username}_{m.pk}"
            prefix = date_prefix(getattr(m, "taken_at", None))

            try:
                items = build_items(m, base)
            except Exception as e:
                failed += 1
                say(f"[{seen}] 貼文 {m.pk} 無法處理，略過：{e}")
                bar.step("failed")
                continue

            # 舊版下載、沒有日期前綴的檔案，順便補上日期
            for stem, _, _ in items:
                add_date_to_existing(index, stem, prefix)
            missing = [it for it in items if it[0] not in index]

            if not missing:
                skipped += 1
                streak += 1
                save_caption_if_missing(folder, m, prefix, base, len(items))  # 舊貼文補存說明
                bar.step("skipped")
                if not args.full and streak >= STOP_AFTER_KNOWN:
                    say(f"已連續遇到 {STOP_AFTER_KNOWN} 則下載過的貼文，後面應該都已備份，停止。")
                    break
            else:
                streak = 0
                say(f"[{seen}] 下載 {m.pk}（{len(missing)}/{len(items)} 個檔案）")
                try:
                    for stem, url, is_video in missing:
                        index[stem] = fetch(url, prefix + stem, folder, is_video)
                    save_caption_if_missing(folder, m, prefix, base, len(items))
                    ok += 1
                    consecutive_fail = 0
                    bar.step("ok")
                except Exception as e:
                    reason = fatal_reason(e)
                    if reason:  # 被限制、登入失效、需要驗證 → 立刻停止，不再嘗試
                        stop_msg = reason
                        break
                    failed += 1
                    consecutive_fail += 1
                    bar.step("failed")
                    say(f"失敗，略過：{describe_error(e)}")
                    if consecutive_fail >= MAX_CONSECUTIVE_FAIL:
                        stop_msg = f"連續失敗 {MAX_CONSECUTIVE_FAIL} 次，可能被限制或網路有問題，已停止。請稍後再試。"
                        break
                time.sleep(random.uniform(5, 12))  # 隨機等待，降低被限制的風險

            if args.limit and seen >= args.limit:
                say(f"已處理到指定的 {args.limit} 則，停止。")
                break
        else:
            completed = True
    except KeyboardInterrupt:
        interrupted = True
        say("\n已手動中斷。已下載的檔案都是完整的，下次執行會從缺的地方繼續。")
    except Exception as e:
        stop_msg = explain_list_error(e, user_id, username, "取得貼文清單")
    finally:
        bar.close()

    clean_tmp(folder)

    # 一則貼文都沒取得，且沒有其他錯誤 → 檢查常見原因（例如已封鎖），都不是就是單純沒有內容
    if seen == 0 and not stop_msg and not interrupted:
        stop_msg = account_hint(user_id, username)
        if not stop_msg:
            print(f"取得 0 則貼文：{username} 可能還沒有發過貼文，或 Instagram 暫時沒有回傳資料。")

    if stop_msg:
        print(f"\n[已停止] {stop_msg}")

    # Instagram 說有 N 則，但清單只給了比較少 → 明確告訴使用者，而不是悄悄少幾則
    if completed and not args.limit and media_count and seen < media_count:
        gap = media_count - seen
        print(f"\n[注意] Instagram 顯示 {username} 共有 {media_count} 則貼文，但這次只取得 {seen} 則（少 {gap} 則）。\n"
              f"  這不是下載失敗：那 {gap} 則沒有出現在 Instagram 回傳的清單裡，程式無從得知它們是什麼。\n"
              f"  可能原因：貼文計數包含清單不會回傳的貼文（例如受限制的內容、共同發布的貼文），或計數有延遲。\n"
              f"  確認方式：用瀏覽器打開這個帳號，實際數一數首頁看得到幾則貼文。")
    print(f"結果：新下載 {ok} 則，已存在略過 {skipped} 則，失敗 {failed} 則")
    if folder.exists():
        print(f"檔案位置：{folder}")
    if stop_msg or interrupted:
        sys.exit(1)  # 非 0 結束代碼：run.bat 會據此跳過後面的步驟


if __name__ == "__main__":
    main()
