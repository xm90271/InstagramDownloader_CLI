import argparse
import random
import sys
import time

from igclient import DOWNLOAD_DIR
from common import (StopRun, account_hint, add_date_to_existing, cl,
                    clean_tmp, date_prefix, describe_error, explain_list_error,
                    fatal_reason, fetch, media_index, parse_username, progress,
                    resolve_user, safe_name, say)

MAX_CONSECUTIVE_FAIL = 3  # 一般錯誤連續失敗幾次就停止


class Counter:
    def __init__(self):
        self.ok = 0
        self.skipped = 0
        self.failed = 0
        self.consecutive_fail = 0


def save_story(story, folder, index, c, bar):
    """下載單則限時動態/精選動態項目（已存在則略過），檔名開頭加上發布日期"""
    stem = str(story.pk)
    prefix = date_prefix(getattr(story, "taken_at", None))

    if stem in index:
        add_date_to_existing(index, stem, prefix)  # 舊版下載的檔案補上日期
        c.skipped += 1
        bar.step("skipped")
        return

    if story.media_type == 2 and story.video_url:
        url, is_video = str(story.video_url), True
    else:
        url, is_video = str(story.thumbnail_url), False

    try:
        index[stem] = fetch(url, prefix + stem, folder, is_video)
        c.ok += 1
        c.consecutive_fail = 0
        bar.step("ok")
    except Exception as e:
        reason = fatal_reason(e)
        if reason:  # 被限制、登入失效、需要驗證 → 立刻停止，不再嘗試
            raise StopRun(reason)
        c.failed += 1
        c.consecutive_fail += 1
        bar.step("failed")
        say(f"  失敗，略過：{describe_error(e)}")
        if c.consecutive_fail >= MAX_CONSECUTIVE_FAIL:
            raise StopRun(f"連續失敗 {MAX_CONSECUTIVE_FAIL} 次，可能被限制或網路有問題，已停止。請稍後再試。")
    time.sleep(random.uniform(3, 8))


def parse_args():
    p = argparse.ArgumentParser(description="下載 Instagram 帳號的限時動態（24 小時內）與所有精選動態")
    p.add_argument("username", nargs="?", help="帳號名稱或首頁網址")
    return p.parse_args()


def main():
    args = parse_args()
    target = args.username or input("帳號名稱或首頁網址: ")
    username = parse_username(target)

    # 先確認帳號可以下載（找不到、私人帳號沒追蹤都會在這裡結束，不會建立任何資料夾）
    info = resolve_user(username)
    user_id = str(info.pk)
    username = getattr(info, "username", username) or username

    base = DOWNLOAD_DIR / username
    c = Counter()
    stop_msg = None
    interrupted = False
    n_stories = n_highlights = 0
    touched = []  # 用過的資料夾，結束時一併清掉暫存檔

    try:
        # ---- 限時動態（目前 24 小時內） ----
        print("取得限時動態...")
        stories = cl.user_stories(user_id)
        n_stories = len(stories)
        print(f"目前有 {n_stories} 則限時動態")
        if stories:
            folder = base / "stories"
            touched.append(folder)
            clean_tmp(folder)
            index = media_index(folder)
            bar = progress(n_stories, "限時動態")
            try:
                for s in stories:
                    save_story(s, folder, index, c, bar)
            finally:
                bar.close()

        # ---- 精選動態 ----
        print("取得精選動態...")
        highlights = cl.user_highlights(user_id)
        n_highlights = len(highlights)
        print(f"共 {n_highlights} 個精選動態")
        for h in highlights:
            title = safe_name(h.title)
            try:
                items = cl.highlight_info(h.pk).items
            except Exception as e:
                reason = fatal_reason(e)
                if reason:
                    raise StopRun(reason)
                say(f"  [{title}] 取得失敗，略過：{describe_error(e)}")
                continue
            folder = base / "highlights" / safe_name(f"{title}_{h.id}")
            touched.append(folder)
            clean_tmp(folder)
            index = media_index(folder)
            bar = progress(len(items), f"精選 {title}"[:20])
            try:
                for s in items:
                    save_story(s, folder, index, c, bar)
            finally:
                bar.close()
            time.sleep(random.uniform(5, 12))
    except StopRun as s:
        stop_msg = str(s)
    except KeyboardInterrupt:
        interrupted = True
        print("\n已手動中斷。已下載的檔案都是完整的，下次執行會從缺的地方繼續。")
    except Exception as e:
        stop_msg = explain_list_error(e, user_id, username, "取得限時動態/精選動態")

    for f in touched:
        clean_tmp(f)

    # 限時動態和精選動態都是 0，而且沒有其他錯誤 → 檢查常見原因（例如已封鎖）
    if not stop_msg and not interrupted and n_stories == 0 and n_highlights == 0:
        hint = account_hint(user_id, username)
        if hint:
            stop_msg = hint
        else:
            print(f"{username} 目前沒有限時動態，也沒有精選動態。")

    if stop_msg:
        print(f"\n[已停止] {stop_msg}")
    print(f"結果：新下載 {c.ok}，已存在略過 {c.skipped}，失敗 {c.failed}")
    if stop_msg or interrupted:
        sys.exit(1)


if __name__ == "__main__":
    main()
