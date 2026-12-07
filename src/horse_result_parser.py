
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")

VERSION = "2026-12-07-08"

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

OBSTACLE_RACES = {4}

FIELDNAMES = [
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


def read_text(path):
    return path.read_text(encoding="utf-8-sig", errors="replace")


def normalize_text(text):
    replacements = {
        "｜": "|",
        "┃": "|",
        "│": "|",
        "－": "-",
        "―": "-",
        "：": ":",
        "．": ".",
        "　": " ",
        "Ｏ": "0",
        "Ｉ": "1",
        "ｌ": "1",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

    # JRA PDFの特殊フォントで数字に化けている文字を補正
    special_digits = str.maketrans({
        "⚐": "0",
        "⚑": "1",
        "⚒": "2",
        "⚓": "3",
        "⚔": "4",
        "⚕": "5",
        "⚖": "6",
        "⚗": "7",
        "⚘": "8",
        "⚙": "9",
    })

    text = text.translate(special_digits)

    # PDF抽出時に混入するフォント参照文字列を除去
    text = re.sub(r"/c\d{3}", "", text)

    return text


def normalize_digits(text):
    table = str.maketrans(
        "０１２３４５６７８９",
        "0123456789"
    )
    return text.translate(table)


def normalize_all(text):
    return normalize_digits(normalize_text(text))


def split_page_blocks(text):
    pattern = re.compile(
        r"---\s*PAGE\s+(\d+)\s+(LEFT|RIGHT)\s*---",
        re.IGNORECASE
    )

    matches = list(pattern.finditer(text))
    blocks = []

    for i, match in enumerate(matches):
        start = match.end()

        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(text)

        page = int(match.group(1))
        side = match.group(2).upper()

        if (page, side) not in RACE_MAP:
            continue

        blocks.append({
            "page": page,
            "side": side,
            "race_number": RACE_MAP[(page, side)],
            "text": text[start:end],
        })

    return blocks


def extract_finish_time(line):
    line = normalize_all(line)

    match = re.search(r"(?<!\d)(\d{1,2}):(\d{2}\.\d)", line)

    if not match:
        return ""

    minutes = match.group(1)
    seconds = match.group(2)

    # 余分な数字が先頭に混入した可能性がある場合は採用しない
    if len(minutes) == 2 and int(minutes) > 5:
        return ""

    if int(minutes) > 5:
        return ""

    if float(seconds) >= 60:
        return ""

    return f"{int(minutes)}:{seconds}"


def time_to_seconds(value):
    if not value:
        return None

    match = re.fullmatch(r"(\d+):(\d{2}\.\d)", value)

    if not match:
        return None

    return int(match.group(1)) * 60 + float(match.group(2))


def extract_sex_age(line):
    line = normalize_all(line)

    match = re.search(
        r"(牡|牝|セ|騸)\s*([0-9])",
        line
    )

    if not match:
        return "", "", ""

    sex = match.group(1)
    age = match.group(2)

    return sex, age, f"{sex}{age}"


def parse_prefix(line):
    """
    枠番・馬番を抽出する。

    明確な区切りがある場合はそれを優先する。
    数字が連結している場合は、成立する分割が
    1通りの場合だけ採用する。

    判断できない場合は馬番・枠番を空欄にする。
    """

    line = normalize_all(line).strip()

    # 空白または | で区切られている場合
    match = re.match(
        r"^([1-8])(?:\s+|\|)(1[0-8]|[1-9])(?=\s|[|])",
        line
    )

    if match:
        return (
            int(match.group(1)),
            int(match.group(2)),
            match.end(),
            "confirmed"
        )

    # 数字が連結している場合
    match = re.match(r"^(\d+)", line)

    if not match:
        return "", "", 0, "unresolved"

    number_text = match.group(1)

    candidates = []

    for split_position in range(1, len(number_text)):
        frame_text = number_text[:split_position]
        horse_text = number_text[split_position:]

        if not frame_text.isdigit() or not horse_text.isdigit():
            continue

        frame = int(frame_text)
        horse_number = int(horse_text)

        if 1 <= frame <= 8 and 1 <= horse_number <= 18:
            candidates.append((frame, horse_number))

    # 一意に決まる場合だけ採用
    if len(candidates) == 1:
        frame, horse_number = candidates[0]

        return (
            frame,
            horse_number,
            match.end(),
            "confirmed"
        )

    # 馬名の抽出は続けられるよう数字部分の位置だけ返す
    return "", "", match.end(), "unresolved"


def clean_horse_name(name):
    name = name.strip()

    name = re.sub(r"^[\]\[|:;,.・\-]+", "", name)
    name = re.sub(r"^[0O０〇]+(?=[ァ-ヶ一-龥])", "", name)
    name = re.sub(r"^[IＩl1]+(?=[ァ-ヶ一-龥])", "", name)

    name = re.sub(r"/c\d{3}", "", name)

    return name.strip()


def extract_horse_name(line, prefix_end):
    if prefix_end <= 0:
        return ""

    rest = line[prefix_end:].strip()

    if not rest:
        return ""

    rest = re.sub(r"^[|｜\s]+", "", rest)

    # 性齢より前を馬名候補とする
    sex_match = re.search(
        r"(牡|牝|セ|騸)\s*[0-9０-９]",
        rest
    )

    if sex_match:
        rest = rest[:sex_match.start()]
    else:
        time_match = re.search(
            r"\d{1,2}:\d{2}[.．]\d",
            rest
        )

        if time_match:
            rest = rest[:time_match.start()]

    tokens = rest.split()

    if not tokens:
        return ""

    name = clean_horse_name(tokens[0])

    if not re.search(r"[ァ-ヶ一-龥A-Za-z]", name):
        return ""

    return name


def extract_margin(line):
    patterns = [
        r"(\d+(?:\.\d+)?馬身)",
        r"(クビ)",
        r"(ハナ)",
        r"(アタマ)",
        r"(大差)",
    ]

    for pattern in patterns:
        match = re.search(pattern, line)

        if match:
            return match.group(1)

    return ""


def is_excluded(line):
    return any(
        word in line
        for word in [
            "競走除外",
            "競走除",
            "除外",
            "出走取消",
            "取消",
        ]
    )


def is_result_row(line):
    normalized = normalize_all(line)

    frame, horse_number, prefix_end, prefix_status = parse_prefix(
        normalized
    )

    if prefix_end <= 0:
        return False

    name = extract_horse_name(normalized, prefix_end)

    if not name:
        return False

    sex, age, sex_age = extract_sex_age(normalized)
    finish_time = extract_finish_time(normalized)

    # 馬別結果らしい情報がある行だけ採用
    return bool(
        sex_age
        or finish_time
        or is_excluded(normalized)
    )


def parse_horse_row(line, page, side, race_number):
    line = normalize_all(line).strip()

    frame, horse_number, prefix_end, prefix_status = parse_prefix(line)

    if prefix_end <= 0:
        return None

    horse_name = extract_horse_name(line, prefix_end)

    if not horse_name:
        return None

    excluded = is_excluded(line)

    sex, age, sex_age = extract_sex_age(line)
    finish_time = extract_finish_time(line)
    finish_margin = extract_margin(line)

    missing = []

    if not frame:
        missing.append("frame")

    if not horse_number:
        missing.append("horse_number")

    if not horse_name:
        missing.append("horse_name")

    if not sex:
        missing.append("sex")

    if not age:
        missing.append("age")

    if not finish_time and not excluded:
        missing.append("finish_time")

    if prefix_status != "confirmed":
        missing.append("prefix_unresolved")

    if excluded:
        result_status = "excluded"
        parse_status = "excluded"
        finish = ""
    elif finish_time:
        result_status = "finished"
        parse_status = "check_required"
        finish = ""
    else:
        result_status = "unknown"
        parse_status = "check_required"
        finish = ""

    return {
        "page": page,
        "side": side,
        "race_number": race_number,
        "finish": finish,
        "frame": frame,
        "horse_number": horse_number,
        "horse_name": horse_name,
        "sex": sex,
        "age": age,
        "sex_age": sex_age,
        "finish_time": finish_time,
        "finish_margin": finish_margin,
        "result_status": result_status,
        "parse_status": parse_status,
        "missing_fields": ";".join(missing),
        "raw_line": line,
    }


def validate_duplicate_horse_numbers(rows):
    """
    同じレース内で馬番が重複していたら、
    該当行を要確認にする。
    """

    number_counts = {}

    for row in rows:
        if row["result_status"] == "excluded":
            continue

        number = row["horse_number"]

        if not number:
            continue

        number_counts[number] = number_counts.get(number, 0) + 1

    duplicated = {
        number
        for number, count in number_counts.items()
        if count > 1
    }

    for row in rows:
        if row["horse_number"] in duplicated:
            row["parse_status"] = "check_required"
            row["finish"] = ""

            missing = row["missing_fields"].split(";")
            if "duplicate_horse_number" not in missing:
                missing.append("duplicate_horse_number")

            row["missing_fields"] = ";".join(
                item for item in missing if item
            )

    return len(duplicated) == 0


def assign_finish_order(rows):
    """
    公式結果表の掲載順を着順候補とする。

    ただし、
    ・馬番が重複していない
    ・全出走馬のタイムが取得できている
    ・掲載順とタイム順が一致している

    以上を満たす場合だけ着順を確定する。
    """

    active_rows = [
        row for row in rows
        if row["result_status"] != "excluded"
    ]

    if not active_rows:
        return False

    if not validate_duplicate_horse_numbers(rows):
        return False

    times = [
        time_to_seconds(row["finish_time"])
        for row in active_rows
    ]

    if any(value is None for value in times):
        return False

    # 公式掲載順とタイム順が一致しているか確認
    for i in range(1, len(times)):
        if times[i] < times[i - 1]:
            return False

    # 同タイムの場合は同着として同じ着順を付ける
    previous_time = None
    current_rank = 0

    for index, row in enumerate(active_rows, start=1):
        current_time = times[index - 1]

        if previous_time is None or current_time != previous_time:
            current_rank = index

        row["finish"] = current_rank
        row["parse_status"] = "parsed"

        previous_time = current_time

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
    blocks = split_page_blocks(text)

    if not blocks:
        raise ValueError(
            "ページ・左右の区切りが見つかりません。"
            "OCRファイルに PAGE 1 LEFT などの見出しがあるか確認してください。"
        )

    all_rows = []

    total_races = 0
    excluded_races = 0
    finish_confirmed_races = 0

    for block in blocks:
        page = block["page"]
        side = block["side"]
        race_number = block["race_number"]

        if race_number in OBSTACLE_RACES:
            print(
                f"{race_number}R "
                "馬別データ: 障害レースのため対象外"
            )
            excluded_races += 1
            continue

        total_races += 1

        race_rows = []

        for line in block["text"].splitlines():
            line = line.strip()

            if not line:
                continue

            if not is_result_row(line):
                continue

            row = parse_horse_row(
                line,
                page,
                side,
                race_number
            )

            if row:
                race_rows.append(row)

        finish_ok = assign_finish_order(race_rows)

        if finish_ok:
            finish_confirmed_races += 1

        all_rows.extend(race_rows)

        parsed_count = sum(
            row["parse_status"] == "parsed"
            for row in race_rows
        )

        excluded_count = sum(
            row["result_status"] == "excluded"
            for row in race_rows
        )

        check_count = sum(
            row["parse_status"] == "check_required"
            for row in race_rows
        )

        print(
            f"{race_number}R "
            f"馬行:{len(race_rows)} "
            f"着順確定:{parsed_count} "
            f"除外:{excluded_count} "
            f"要確認:{check_count}"
        )

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=FIELDNAMES
        )

        writer.writeheader()
        writer.writerows(all_rows)

    parsed_total = sum(
        row["parse_status"] == "parsed"
        for row in all_rows
    )

    check_total = sum(
        row["parse_status"] == "check_required"
        for row in all_rows
    )

    excluded_total = sum(
        row["result_status"] == "excluded"
        for row in all_rows
    )

    unknown_total = sum(
        row["result_status"] == "unknown"
        for row in all_rows
    )

    print("--------------------------------")
    print(f"対象レース数: {total_races}")
    print(f"障害レース除外: {excluded_races}")
    print(f"着順確定レース数: {finish_confirmed_races}")
    print(f"抽出馬行数: {len(all_rows)}")
    print(f"着順確定馬行数: {parsed_total}")
    print(f"競走除外馬: {excluded_total}")
    print(f"結果状態不明: {unknown_total}")
    print(f"要確認: {check_total}")
    print("--------------------------------")
    print(f"保存先: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
