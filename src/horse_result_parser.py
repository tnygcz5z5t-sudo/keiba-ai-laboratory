
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")

VERSION = "2026-12-07-06"

# PDFのページ・左右からレース番号を確定
RACE_MAP = {
    (1, "LEFT"): 1,
    (1, "RIGHT"): 2,
    (2, "LEFT"): 3,
    (2, "RIGHT"): 4,
    (3, "LEFT"): 5,
    (3, "RIGHT"): 6,
    (4, "LEFT"): 7,
    (4, "RIGHT"): 8,
    (5, "LEFT"): 9,
    (5, "RIGHT"): 10,
    (6, "LEFT"): 11,
    (6, "RIGHT"): 12,
}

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
    "finish_margin",
    "result_status",
    "parse_status",
    "missing_fields",
    "raw_line",
]


def read_text():
    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"OCRファイルがありません: {INPUT_FILE}")

    return INPUT_FILE.read_text(
        encoding="utf-8-sig",
        errors="replace"
    )


def split_page_blocks(text):
    blocks = []
    current = None

    pattern = re.compile(
        r"---\s*PAGE\s+(\d+)\s+(LEFT|RIGHT)\s*---",
        re.IGNORECASE
    )

    for line in text.splitlines():
        match = pattern.search(line)

        if match:
            if current is not None:
                blocks.append(current)

            page = int(match.group(1))
            side = match.group(2).upper()

            current = {
                "page": page,
                "side": side,
                "race_number": RACE_MAP.get((page, side)),
                "lines": [],
            }
            continue

        if current is not None:
            current["lines"].append(line)

    if current is not None:
        blocks.append(current)

    return blocks


def normalize_digits(value):
    return (
        value.replace("Ｉ", "1")
        .replace("I", "1")
        .replace("ｌ", "1")
        .replace("Ｏ", "0")
        .replace("O", "0")
    )


def extract_finish_time(line):
    """
    61:46.7 -> 1:46.7
    I1:47.5 -> 1:47.5
    O1:36.2 -> 1:36.2
    """
    text = normalize_digits(line)

    matches = list(
        re.finditer(r"(\d):(\d{2}\.\d)", text)
    )

    if not matches:
        return ""

    match = matches[-1]
    return f"{match.group(1)}:{match.group(2)}"


def time_to_seconds(value):
    match = re.fullmatch(r"(\d):(\d{2})\.(\d)", value)

    if not match:
        return None

    minutes = int(match.group(1))
    seconds = int(match.group(2))
    tenth = int(match.group(3))

    return minutes * 60 + seconds + tenth / 10


def extract_sex_age(line):
    match = re.search(r"(牡|牝|騙|せん|セ)\s*(\d{1,2})", line)

    if not match:
        return "", "", ""

    sex = match.group(1)
    age = match.group(2)

    return sex, age, f"{sex}{age}"


def parse_prefix(line):
    """
    行頭から枠番・馬番を取得する。
    不確実な場合は空欄にする。
    """
    text = line.strip()
    normalized = normalize_digits(text)

    # 枠番|馬番
    match = re.match(
        r"^([1-8])\s*\|\s*(\d{1,2})\s*\|?\s*",
        normalized
    )

    if match:
        frame = match.group(1)
        number = match.group(2)

        if 1 <= int(number) <= 18:
            return frame, number, match.end()

    # 枠番 馬番
    match = re.match(
        r"^([1-8])\s+(\d{1,2})\s*\|?\s*",
        normalized
    )

    if match:
        frame = match.group(1)
        number = match.group(2)

        if 1 <= int(number) <= 18:
            return frame, number, match.end()

    # OCRで区切りが消えた枠番・馬番
    # 例: 7110 -> 7枠10番
    # 例: 214 -> 2枠14番
    match = re.match(r"^([1-8])(\d{1,2})\s*", normalized)

    if match:
        frame = match.group(1)
        number = match.group(2)

        if 1 <= int(number) <= 18:
            return frame, number, match.end()

    # 馬番だけ取得できる場合
    match = re.match(r"^(\d{1,2})\s*\|?\s*", normalized)

    if match:
        number = match.group(1)

        if 1 <= int(number) <= 18:
            return "", number, match.end()

    return "", "", 0


def clean_horse_name(value):
    value = re.sub(
        r"[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳]",
        "",
        value
    )

    value = re.sub(r"[|｜]", " ", value)
    value = re.sub(r"\s+", " ", value)

    return value.strip(" 　|")


def extract_horse_name(line, prefix_end):
    sex_match = re.search(
        r"(牡|牝|騙|せん|セ)\s*\d{1,2}",
        line
    )

    if not sex_match:
        return ""

    if prefix_end <= 0 or prefix_end >= sex_match.start():
        return ""

    name = line[prefix_end:sex_match.start()]
    return clean_horse_name(name)


def extract_margin(line):
    """
    着差の文字列を取得する。
    タイムがない馬でも着差が記載されていれば保持する。
    """
    text = line

    patterns = [
        r"(アタマ)",
        r"(ハナ)",
        r"(クビ)",
        r"(大差)",
        r"(同着)",
        r"(\d+(?:\.\d+)?馬身)",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)

        if match:
            return match.group(1)

    return ""


def is_excluded(line):
    return bool(
        re.search(
            r"競走除外|出走取消|取消",
            line
        )
    )


def is_result_row(line):
    """
    結果表の馬行かを判定する。

    タイムがない行も、馬番・馬名・性齢が
    確認できれば候補にする。
    """
    stripped = line.strip()

    if not stripped:
        return False

    if any(word in stripped for word in [
        "紹介",
        "勝馬の",
        "通過順位",
        "通過タイム",
        "ハロンタイム",
        "本賞",
        "単勝票数",
        "複勝票数",
        "競走除外",
        "非当選馬",
        "非抽選馬",
        "出走できる馬",
    ]):
        return False

    sex, age, _ = extract_sex_age(stripped)

    if not sex or not age:
        return False

    frame, number, prefix_end = parse_prefix(stripped)

    if not number or prefix_end == 0:
        return False

    name = extract_horse_name(stripped, prefix_end)

    if not name:
        return False

    # 馬行の後半にタイムまたは着差があるか確認
    tail = stripped[prefix_end:]

    has_time = bool(extract_finish_time(tail))
    has_margin = bool(extract_margin(tail))

    # 走破タイムや着差がOCRで欠けていても、
    # 馬名・性齢・馬番がそろえば抽出する
    return has_time or has_margin or len(name) >= 2


def parse_horse_row(block, line):
    if not is_result_row(line):
        return None

    frame, horse_number, prefix_end = parse_prefix(line)

    sex, age, sex_age = extract_sex_age(line)
    horse_name = extract_horse_name(line, prefix_end)
    finish_time = extract_finish_time(line)
    finish_margin = extract_margin(line)

    excluded = is_excluded(line)

    missing = []

    if not horse_number:
        missing.append("horse_number")

    if not horse_name:
        missing.append("horse_name")

    if not finish_time:
        missing.append("finish_time")

    if excluded:
        result_status = "excluded"
    elif finish_time:
        result_status = "finished"
    else:
        result_status = "time_missing"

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
        "finish_margin": finish_margin,
        "result_status": result_status,
        "parse_status": "check_required" if missing else "candidate",
        "missing_fields": ",".join(missing),
        "raw_line": line.strip(),
    }


def assign_finish_order(rows):
    """
    OCRから取得できたタイムの順序を検査する。
    タイムが逆転している場合は着順を付けない。

    タイム欠損馬は表の掲載順を保持するが、
    除外馬は着順の対象にしない。
    """
    active_rows = [
        row for row in rows
        if row["result_status"] != "excluded"
    ]

    known_times = []

    for row in active_rows:
        seconds = time_to_seconds(row["finish_time"])

        if seconds is not None:
            known_times.append(seconds)

    if len(known_times) < 2:
        return False

    for index in range(1, len(known_times)):
        if known_times[index] < known_times[index - 1]:
            return False

    for index, row in enumerate(active_rows, start=1):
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

    text = read_text()
    blocks = split_page_blocks(text)

    all_rows = []
    race_counts = {}
    excluded_line_count = 0
    finish_assigned = 0

    for block in blocks:
        race_number = block["race_number"]

        if race_number is None:
            continue

        # 4Rは障害レースのため分析対象外
        if race_number == 4:
            print("4R 障害レースのため分析対象外")
            continue

        race_rows = []

        for line in block["lines"]:
            row = parse_horse_row(block, line)

            if row is None:
                excluded_line_count += 1
                continue

            race_rows.append(row)

        if not race_rows:
            print(f"{race_number}R 馬行なし")
            continue

        assigned = assign_finish_order(race_rows)

        if assigned:
            finish_assigned += 1
            status = "着順候補付与"
        else:
            status = "着順判定保留"

        race_counts[race_number] = len(race_rows)
        all_rows.extend(race_rows)

        print(
            f"{race_number}R "
            f"馬行:{len(race_rows)} "
            f"{status}"
        )

    all_rows.sort(
        key=lambda row: (
            row["race_number"],
            int(row["finish"]) if row["finish"].isdigit() else 99,
            int(row["horse_number"])
            if row["horse_number"].isdigit() else 99
        )
    )

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=FIELDS
        )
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

    excluded_count = sum(
        1 for row in all_rows
        if row["result_status"] == "excluded"
    )

    print("--------------------------------")
    print(f"対象レース数: {len(race_counts)}")
    print(f"馬行数: {len(all_rows)}")
    print(f"着順候補を付与したレース数: {finish_assigned}")
    print(f"parsed: {parsed_count}")
    print(f"check_required: {check_count}")
    print(f"競走除外行: {excluded_count}")
    print(f"除外したOCR行数: {excluded_line_count}")
    print(f"出力先: {OUTPUT_FILE}")
    print("================================")


if __name__ == "__main__":
    main()
