import time
import random
import json
import os
import sys
import urllib.parse
import base64
import requests
import datetime
from bs4 import BeautifulSoup

# ==========================================
# 1. 基本設定エリア
# ==========================================
TOP_URL = "https://www.jbis.or.jp/"
SIRE_URL = "https://www.jbis.or.jp/horse/0001123166/"
ENTRY_URL = "https://www.jbis.or.jp/horse/0001123166/sire/entry/"

GITHUB_REPO = "ayaya902/Copano-rickey-hub"
FILE_PATH = "rickey_entries.json"
BRANCH = "main"

JRA_COURSES = {"札幌", "函館", "福島", "新潟", "東京", "中山", "中京", "京都", "阪神", "小倉"}
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0",
]
WEEKDAYS_JP = ["月", "火", "水", "木", "金", "土", "日"]

# GitHub Actionsのシークレットからトークンを読み込む（前後の空白・改行を自動除去）
PRIMARY_TOKEN = os.environ.get("MY_GITHUB_TOKEN", "").strip()
FALLBACK_TOKEN = os.environ.get("FALLBACK_GITHUB_TOKEN", "").strip()


# ==========================================
# 2. 処理関数
# ==========================================
def irregular_sleep(min_seconds, max_seconds, label=""):
    total_seconds = random.uniform(min_seconds, max_seconds)
    if total_seconds >= 60:
        print(f"⏳ [{label}] 約 {total_seconds / 60:.1f} 分間待機します...")
    else:
        print(f"⏳ [{label}] 約 {total_seconds:.1f} 秒間待機します...")
    time.sleep(total_seconds)


def fetch_with_retry(session, url, referer=None, max_retries=3):
    headers = {"Connection": "close"}
    if referer:
        headers["Referer"] = referer

    for attempt in range(1, max_retries + 1):
        try:
            res = session.get(url, headers=headers, timeout=30)
            res.raise_for_status()
            return res
        except requests.RequestException as e:
            print(f"⚠️ 通信エラー ({attempt}/{max_retries}): {e}")
            if attempt < max_retries:
                wait_sec = random.uniform(5, 10)
                print(f"🔁 {wait_sec:.1f} 秒後にリトライします...")
                time.sleep(wait_sec)
            else:
                raise


def try_upload_with_token(token, data_dict, token_label):
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{FILE_PATH}"
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github.v3+json"
    }

    json_str = json.dumps(data_dict, ensure_ascii=False, indent=2)
    content_b64 = base64.b64encode(json_str.encode("utf-8")).decode("utf-8")

    sha = None
    res = requests.get(url, headers=headers, timeout=30)
    if res.status_code == 200:
        sha = res.json().get("sha")
    elif res.status_code != 404:
        print(f"⚠️ [{token_label}] 既存ファイル取得失敗 (HTTP {res.status_code}): {res.text}")
        return False

    payload = {
        "message": f"🐎 出走情報自動更新: {data_dict['updated_at']}",
        "content": content_b64,
        "branch": BRANCH
    }
    if sha:
        payload["sha"] = sha

    put_res = requests.put(url, headers=headers, json=payload, timeout=30)
    if put_res.status_code in [200, 201]:
        print(f"✅ [{token_label}] GitHubへのアップロードに成功しました！")
        return True
    else:
        print(f"❌ [{token_label}] GitHubへのアップロードに失敗しました (HTTP {put_res.status_code}): {put_res.text}")
        return False


def upload_json_to_github(data_dict):
    candidates = []
    if PRIMARY_TOKEN:
        candidates.append(("MY_GITHUB_TOKEN", PRIMARY_TOKEN))
    if FALLBACK_TOKEN and FALLBACK_TOKEN != PRIMARY_TOKEN:
        candidates.append(("GITHUB_TOKEN(フォールバック)", FALLBACK_TOKEN))

    if not candidates:
        print("❌ 使用可能なトークンがありません。")
        sys.exit(1)

    print("🚀 GitHubへデータを送信中...")
    for label, token in candidates:
        if try_upload_with_token(token, data_dict, label):
            return

    print("❌ すべてのトークンでアップロードに失敗しました。")
    sys.exit(1)


def slow_screen_rickey_entries(target_day="土曜"):
    print(f"=== 🏇 コパノリッキー産駒 [{target_day}分] スクリーニング開始 ===")

    session = requests.Session()
    session.headers.update({
        "User-Agent": random.choice(USER_AGENTS),
        "Accept-Language": "ja,en-US;q=0.9,en;q=0.8"
    })

    # 合計待機時間：約4〜12分（開始3〜10分＋ページ遷移30〜60秒×2回）
    irregular_sleep(3 * 60, 10 * 60, "Step1: 初回アクセス待機")
    fetch_with_retry(session, TOP_URL)

    irregular_sleep(30, 60, "Step2: 馬ページ遷移待機")
    fetch_with_retry(session, SIRE_URL, referer=TOP_URL)

    irregular_sleep(30, 60, "Step3: 出走情報ページ待機")
    response = fetch_with_retry(session, ENTRY_URL, referer=SIRE_URL)
    response.encoding = response.apparent_encoding
    soup = BeautifulSoup(response.text, "html.parser")

    tables = soup.find_all("table", class_="tbl-data-04")
    extracted_entries = []

    for table in tables:
        prev_heading = table.find_previous(["h3", "h4", "p"])
        date_text = prev_heading.get_text(strip=True) if prev_heading else ""

        if target_day == "土曜" and "土" not in date_text:
            continue
        if target_day == "日曜" and "日" not in date_text:
            continue

        rows = table.find_all("tr")[1:]
        for row in rows:
            cols = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
            if len(cols) < 9:
                continue

            course, r_num, race_name, surface, distance, head_count, waku, umaban, horse_name = cols[:9]
            if course not in JRA_COURSES:
                continue

            encoded_name = urllib.parse.quote(horse_name)
            extracted_entries.append({
                "date_raw": date_text,
                "day_type": target_day,
                "course": course,
                "race_num": f"{r_num}R",
                "condition": f"{surface}{distance}",
                "race_name": race_name,
                "umaban": umaban,
                "horse_name": horse_name,
                "detail_url": f"https://db.netkeiba.com/?pid=horse_list&word={encoded_name}"
            })

    print(f"🐴 抽出したJRA出走頭数: {len(extracted_entries)} 頭")

    jst = datetime.timezone(datetime.timedelta(hours=9))
    now = datetime.datetime.now(jst)
    now_str = f"{WEEKDAYS_JP[now.weekday()]}曜 {now.strftime('%H:%M')}"

    output_data = {
        "updated_at": now_str,
        "entries": extracted_entries
    }

    upload_json_to_github(output_data)
    print(f"🎉 [{target_day}分] 全工程完了！")


# ==========================================================
# 3. 実行判定（曜日によって自動で切り替え）
# ==========================================================
if __name__ == "__main__":
    jst = datetime.timezone(datetime.timedelta(hours=9))
    weekday = datetime.datetime.now(jst).weekday()

    if weekday == 4:  # 金曜日
        slow_screen_rickey_entries(target_day="土曜")
    elif weekday == 5:  # 土曜日
        slow_screen_rickey_entries(target_day="日曜")
    else:
        print("今日は金・土曜日ではないため、スキップします。")
