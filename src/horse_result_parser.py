
from pathlib import Path
import csv
import re

# =====================================
# 設定
# =====================================

INPUT_FILE = Path(
    "data/official_extracted_text/2026-4tokyo2_race_ocr.txt"
)

OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "horse_result_data.csv"

VERSION = "2026-12-07-04"

MAX_PAGE = 6
MAX_RACE = 12

PAGE_PATTERN = re.compile(
    r"--- PAGE (\d+) (LEFT|RIGHT) ---"
)

SEX_AGE_PATTERN = re.compile(
    r"(牡|牝|セ|騙)\s*(\d+)"
)


# =====================================
# OCRテキスト整理
# =====================================

def normalize_text(text):
    text = text.replace("｜", "|")
    text = text.replace("　", " ")
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# =====================================
# ページ・レース分割
# 1～6ページのみ対象
# =====================================

def split_race_blocks(text):
    matches = list(PAGE_PATTERN.finditer(text))
    blocks = []

    for i, match in enumerate(matches):
        page = int(match.group(1))
        side = match.group(2)

        # 7ページ以降は除外
        if page < 1 or page > MAX_PAGE:
            continue

        start = match.end()

        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(text)

        race_number = (page - 1) * 2

        if side == "LEFT":
            race_number += 1
        else:
            race_number += 2

        # 13R・14Rなどは絶対に処理しない
        if race_number < 1 or race_number > MAX_RACE:
            continue

        blocks.append({
            "page": page,
            "side": side,
            "race_number": race_number,
            "text": text[start:end]
        })

    return blocks


# =====================================
# 障害レース判定
# =====================================

def is_obstacle_race(text):
    header = "\n".join(text.splitlines()[:15])
    return "障害" in header


# =====================================
# 馬の結果行抽出
# =====================================

def extract_horse_lines(text):
    horse_lines = []

    for line in text.splitlines():
        line = normalize_text(line)

        if not line:
            continue

        if SEX_AGE_PATTERN.search(line):
            horse_lines.append(line)

    return horse_lines


# =====================================
# 馬データ抽出
# =====================================

def extract_horse_data(line):
    match = SEX_AGE_PATTERN.search(line)

    if not match:
        return None

    prefix = line[:match.start()]
    sex = match.group(1)
    age = match.group(2)

    # 数字と区切りを保持して分解
    parts = [
        part.strip()
        for part in prefix.split("|")
    ]

    numeric_parts = []

    for part in parts:
        if re.fullmatch(r"\d{1,2}", part):
            numeric_parts.append(part)

    frame = ""
    horse_number = ""
    finish = ""

    # OCRに3つ以上の数字がある場合のみ
    # 着順・枠番・馬番の候補として記録
    if len(numeric_parts) >= 3:
        finish = numeric_parts[0]
        frame = numeric_parts[1]
        horse_number = numeric_parts[2]

    # 2つの場合は枠番・馬番の候補
    elif len(numeric_parts) == 2:
        frame = numeric_parts[0]
        horse_number = numeric_parts[1]

    # 1つの場合は馬番候補
    elif len(numeric_parts) == 1:
        horse_number = numeric_parts[0]

    # 馬名候補
    horse_name = prefix

    for number in numeric_parts:
        horse_name = re.sub(
            r"(?<!\d)" + re.escape(number) + r"(?!\d)",
            "",
            horse_name,
            count=1
        )

    horse_name = horse_name.replace("|", "")
    horse_name = re.sub(r"\s+", "", horse_name)
    horse_name = horse_name.strip("・:：")

    return {
        "finish": finish,
        "frame": frame,
        "horse_number": horse_number,
        "horse_name": horse_name,
        "sex": sex,
        "age": age,
        "sex_age": sex + age
    }


# =====================================
# レース解析
# =====================================

def parse_race(block):
    text = block["text"]

    if is_obstacle_race(text):
        return [], "obstacle"

    horse_lines = extract_horse_lines(text)

    if not horse_lines:
        return [], "no_horse_data"

    results = []

    for line in horse_lines:
        horse = extract_horse_data(line)

        if horse is None:
            continue

        missing = []

        if not horse["horse_name"]:
            missing.append("horse_name")

        if not horse["horse_number"]:
            missing.append("horse_number")

        if not horse["finish"]:
            missing.append("finish")

        status = (
            "parsed"
            if not missing
            else "check_required"
        )

        results.append({
            "page": block["page"],
            "side": block["side"],
            "race_number": block["race_number"],
            "finish": horse["finish"],
            "frame": horse["frame"],
            "horse_number": horse["horse_number"],
            "horse_name": horse["horse_name"],
            "sex": horse["sex"],
            "age": horse["age"],
            "sex_age": horse["sex_age"],
            "parse_status": status,
            "missing_fields": ",".join(missing),
            "raw_line": line
        })

    if not results:
        return [], "no_horse_data"

    return results, "success"


# =====================================
# CSV保存
# =====================================

def save_csv(results):
    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    fields = [
        "page",
        "side",
        "race_number",
        "finish",
        "frame",
        "horse_number",
        "horse_name",
        "sex",
        "age",
        "sex_age",
        "parse_status",
        "missing_fields",
        "raw_line"
    ]

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:

        writer = csv.DictWriter(
            file,
            fieldnames=fields
        )

        writer.writeheader()
        writer.writerows(results)


# =====================================
# メイン処理
# =====================================

def main():
    print("================================")
    print("JRA馬別結果データ抽出")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"OCRファイルがありません: {INPUT_FILE}"
        )

    text = INPUT_FILE.read_text(
        encoding="utf-8"
    )

    blocks = split_race_blocks(text)

    all_results = []

    success_races = 0
    obstacle_races = 0
    failed_races = 0

    for block in blocks:
        race_number = block["race_number"]

        results, status = parse_race(block)

        if status == "obstacle":
            obstacle_races += 1
            print(f"{race_number}R: 障害・分析対象外")
            continue

        if status == "no_horse_data":
            failed_races += 1
            print(f"{race_number}R: 馬データ取得失敗")
            continue

        success_races += 1
        all_results.extend(results)

        print(
            f"{race_number}R: "
            f"抽出馬データ {len(results)}件"
        )

    save_csv(all_results)

    parsed_count = sum(
        1 for row in all_results
        if row["parse_status"] == "parsed"
    )

    check_count = sum(
        1 for row in all_results
        if row["parse_status"] == "check_required"
    )

    print("--------------------------------")
    print(f"対象ページ: 1～{MAX_PAGE}ページ")
    print(f"全レース数: {len(blocks)}")
    print(f"抽出成功レース数: {success_races}")
    print(f"障害レース除外数: {obstacle_races}")
    print(f"抽出失敗レース数: {failed_races}")
    print(f"抽出馬データ数: {len(all_results)}")
    print(f"解析完了データ: {parsed_count}")
    print(f"要確認データ: {check_count}")
    print(f"保存先: {OUTPUT_FILE}")
    print("--------------------------------")
    print("※ 7ページ以降は処理対象外")
    print("※ 13R・14Rは処理対象外")
    print("※ 元のOCR行をraw_lineに保存")
    print("※ 学習データにはまだ追加しません")
    print("================================")


if __name__ == "__main__":
    main()
