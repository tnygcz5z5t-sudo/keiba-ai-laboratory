
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")

VERSION = "2026-12-07-05"

# 対象はPDFの1～6ページ、1～12R
MIN_PAGE = 1
MAX_PAGE = 6
MAX_RACE = 12

FIELDS = [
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
    "finish_time",
    "parse_status",
    "missing_fields",
    "raw_line",
]


def read_text(path):
    return path.read_text(encoding="utf-8-sig", errors="replace")


def detect_page_side(line):
    match = re.search(
        r"PAGE\s+(\d+)\s+(LEFT|RIGHT)",
        line,
        re.IGNORECASE
    )
    if match:
        return int(match.group(1)), match.group(2).upper()
    return None, None


def detect_race_number(line):
    # 競走番号の表記を優先して取得
    patterns = [
        r"第\s*(\d{1,2})\s*競走",
        r"(\d{1,2})\s*R\b",
    ]

    for pattern in patterns:
        match = re.search(pattern, line)
        if match:
            number = int(match.group(1))
            if 1 <= number <= MAX_RACE:
                return number

    return None


def split_race_blocks(text):
    blocks = []
    page = None
    side = None
    race_number = None
    lines = []

    def save_block():
        if (
            page is not None
            and MIN_PAGE <= page <= MAX_PAGE
            and race_number is not None
            and 1 <= race_number <= MAX_RACE
        ):
            blocks.append({
                "page": page,
                "side": side,
                "race_number": race_number,
                "lines": lines[:],
            })

    for line in text.splitlines():
        detected_page, detected_side = detect_page_side(line)

        if detected_page is not None:
            save_block()
            page = detected_page
            side = detected_side
            race_number = None
            lines = []
            continue

        detected_race = detect_race_number(line)

        if detected_race is not None:
            save_block()
            race_number = detected_race
            lines = [line]
            continue

        if race_number is not None:
            lines.append(line)

    save_block()
    return blocks


def normalize_time(line):
    """
    OCRで I1:47.5 のようになった場合も
    1:47.5 として取得する。
    """
    match = re.search(r"(?<!\d)(\d{1,2}:\d{2}\.\d)", line)

    if not match:
        return ""

    return match.group(1)


def extract_sex_age(line):
    match = re.search(r"(牡|牝|セ)\s*(\d{1,2})", line)

    if not match:
        return "", "", ""

    sex = match.group(1)
    age = match.group(2)

    return sex, age, f"{sex}{age}"


def clean_horse_name(value):
    value = re.sub(r"[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]", "", value)
    value = value.replace("|", " ")
    value = re.sub(r"\s+", " ", value)
    return value.strip(" 　|")


def extract_number_prefix(line):
    """
    行頭の枠番・馬番を安全に取得する。

    例:
      3|3 馬名       -> 枠3、馬番3
      8|12| 馬名     -> 枠8、馬番12
      8 11| 馬名     -> 枠8、馬番11
      7110 馬名      -> 枠7、馬番10
      8 馬名         -> 馬番8のみ
      7| 馬名        -> 枠7のみ

    判定が曖昧な場合は無理に補完しない。
    """
    text = line.strip()

    # 枠番|馬番
    match = re.match(
        r"^\s*([1-8])\s*\|\s*(\d{1,2})\s*\|?\s*",
        text
    )
    if match:
        frame = match.group(1)
        horse_number = match.group(2)

        if 1 <= int(horse_number) <= 18:
            return frame, horse_number, text[match.end():]

    # 枠番 馬番（区切りが空白）
    match = re.match(
        r"^\s*([1-8])\s+(\d{1,2})\s*\|?\s*",
        text
    )
    if match:
        frame = match.group(1)
        horse_number = match.group(2)

        if 1 <= int(horse_number) <= 18:
            return frame, horse_number, text[match.end():]

    # OCRで枠番と馬番が連結したケース
    # 例: 7110 -> 枠7、馬番10
    match = re.match(r"^\s*([1-8])(\d{1,2})\s+", text)
    if match:
        frame = match.group(1)
        horse_number = match.group(2)

        if 1 <= int(horse_number) <= 18:
            return frame, horse_number, text[match.end():]

    # 馬番のみ
    match = re.match(r"^\s*(\d{1,2})\s*\|?\s*", text)
    if match:
        horse_number = match.group(1)

        if 1 <= int(horse_number) <= 18:
            return "", horse_number, text[match.end():]

    return "", "", text


def extract_horse_name(line):
    # 性齢の直前までを馬名候補とする
    match = re.search(r"(牡|牝|セ)\s*\d{1,2}", line)

    if not match:
        return ""

    name_part = line[:match.start()]
    _, _, remaining = extract_number_prefix(name_part)

    return clean_horse_name(remaining)


def is_horse_result_line(line):
    # ゴールタイムがない行は結果行として採用しない
    if not normalize_time(line):
        return False

    # 性齢が確認できること
    sex, age, _ = extract_sex_age(line)
    if not sex or not age:
        return False

    # 馬名紹介・血統紹介などを除外
    if "紹介" in line:
        return False

    return True


def parse_horse_line(block, line):
    if not is_horse_result_line(line):
        return None

    frame, horse_number, remaining = extract_number_prefix(line)

    sex, age, sex_age = extract_sex_age(line)
    horse_name = extract_horse_name(line)
    finish_time = normalize_time(line)

    missing = []

    if not horse_number:
        missing.append("horse_number")

    if not horse_name:
        missing.append("horse_name")

    if not finish_time:
        missing.append("finish_time")

    return {
        "page": block["page"],
        "side": block["side"],
        "race_number": block["race_number"],
        "finish": "",
        "frame": frame,
        "horse_number": horse_number,
        "horse_name": horse_name,
        "sex": sex,
        "age": age,
        "sex_age": sex_age,
        "finish_time": finish_time,
        "parse_status": "check_required" if missing else "candidate",
        "missing_fields": ",".join(missing),
        "raw_line": line.strip(),
    }


def time_to_seconds(value):
    match = re.fullmatch(r"(\d{1,2}):(\d{2})\.(\d)", value)

    if not match:
        return None

    minutes = int(match.group(1))
    seconds = int(match.group(2))
    tenth = int(match.group(3))

    return minutes * 60 + seconds + tenth / 10


def assign_finish_order(rows):
    """
    PDFの掲載順とゴールタイムが一致している場合のみ
    着順候補を付与する。

    タイムが欠けている、または順序が逆転している場合は
    着順を付与しない。
    """
    if not rows:
        return False

    times = [time_to_seconds(row["finish_time"]) for row in rows]

    if any(value is None for value in times):
        return False

    for index in range(1, len(times)):
        if times[index] < times[index - 1]:
            return False

    for index, row in enumerate(rows, start=1):
        row["finish"] = str(index)

        if row["missing_fields"]:
            row["parse_status"] = "check_required"
        else:
            row["parse_status"] = "parsed"

    return True


def main():
    print("================================")
    print("JRA馬別レース結果パーサー")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"OCRファイルが見つかりません: {INPUT_FILE}"
        )

    text = read_text(INPUT_FILE)
    blocks = split_race_blocks(text)

    all_rows = []
    race_counts = {}
    excluded_lines = 0
    finish_assigned = 0

    for block in blocks:
        race_rows = []

        for line in block["lines"]:
            row = parse_horse_line(block, line)

            if row is None:
                excluded_lines += 1
                continue

            race_rows.append(row)

        if not race_rows:
            continue

        assigned = assign_finish_order(race_rows)

        if assigned:
            finish_assigned += 1

        race_key = (
            block["page"],
            block["side"],
            block["race_number"]
        )

        race_counts[race_key] = len(race_rows)
        all_rows.extend(race_rows)

        status = "着順候補付与" if assigned else "着順判定保留"

        print(
            f"{block['race_number']}R "
            f"馬行:{len(race_rows)} "
            f"{status}"
        )

    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(all_rows)

    parsed_count = sum(
        1 for row in all_rows
        if row["parse_status"] == "parsed"
    )

    check_count = sum(
        1 for row in all_rows
        if row["parse_status"] == "check_required"
    )

    print("--------------------------------")
    print(f"対象レース数: {len(race_counts)}")
    print(f"馬行数: {len(all_rows)}")
    print(f"着順候補を付与したレース数: {finish_assigned}")
    print(f"parsed: {parsed_count}")
    print(f"check_required: {check_count}")
    print(f"除外した行数: {excluded_lines}")
    print(f"出力先: {OUTPUT_FILE}")
    print("================================")


if __name__ == "__main__":
    main()
