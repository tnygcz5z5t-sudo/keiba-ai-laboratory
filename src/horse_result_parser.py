
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")
REVIEW_FILE = Path("data/race_results/horse_result_review.csv")

VERSION = "2026-12-07-09"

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

REVIEW_FIELDNAMES = [
    "page",
    "side",
    "race_number",
    "line_number",
    "review_reason",
    "raw_line",
]

# 馬別結果ではない可能性が高い行に含まれる語句
NON_HORSE_KEYWORDS = [
    "レコード",
    "ハロン",
    "通過順位",
    "通過タイム",
    "ペース",
    "ラップ",
    "本賞金",
    "発走時刻",
    "発走時間",
    "天候",
    "馬場状態",
    "負担重量は",
    "売得金",
]


def read_text(path):
    return path.read_text(
        encoding="utf-8-sig",
        errors="replace"
    )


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
        "ｏ": "0",
        "Ｉ": "1",
        "ｌ": "1",
    }

    for old, new in replacements.items():
        text = text.replace(old, new)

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

    # PDF抽出時に混入するフォント参照文字列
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


def normalize_leading_prefix(line):
    """
    行頭の数字部分に限って、よくあるOCR誤認を補正する。
    馬名など行の途中にある文字は変更しない。
    """

    line = normalize_all(line).strip()

    # 行頭の I / l は数字の1として扱う候補にする
    line = re.sub(r"^[Il]", "1", line)

    return line


def parse_prefix(line):
    """
    枠番・馬番を抽出する。

    1. 区切りありの数字を優先
    2. 連結数字は成立する分割が1通りの場合のみ採用
    3. 判断できない場合は番号を空欄にする
    """

    line = normalize_leading_prefix(line)

    # 区切りがある場合
    separated_patterns = [
        r"^([1-8])\s+(1[0-8]|[1-9])(?=\s|[|])",
        r"^([1-8])\|(1[0-8]|[1-9])(?=\s|[|])",
        r"^([1-8])\s*\|\s*(1[0-8]|[1-9])(?=\s|[|])",
    ]

    for pattern in separated_patterns:
        match = re.match(pattern, line)

        if match:
            return (
                int(match.group(1)),
                int(match.group(2)),
                match.end(),
                "confirmed"
            )

    # 行頭の数字列を取得
    match = re.match(r"^(\d+)", line)

    if not match:
        return "", "", 0, "unresolved"

    number_text = match.group(1)

    candidates = []

    for split_position in range(1, len(number_text)):
        frame_text = number_text[:split_position]
        horse_text = number_text[split_position:]

        frame = int(frame_text)
        horse_number = int(horse_text)

        if 1 <= frame <= 8 and 1 <= horse_number <= 18:
            candidates.append((frame, horse_number))

    candidates = list(dict.fromkeys(candidates))

    if len(candidates) == 1:
        frame, horse_number = candidates[0]

        return (
            frame,
            horse_number,
            match.end(),
            "confirmed"
        )

    return "", "", match.end(), "unresolved"


def extract_finish_time(line):
    """
    走破タイムを抽出する。

    先頭に余計な数字が混ざった場合も、
    0～5分台かつ秒が60未満の候補だけを採用する。
    """

    line = normalize_all(line)

    pattern = re.compile(r"(\d{1,2}):(\d{2}\.\d)")
    candidates = []

    for match in pattern.finditer(line):
        minutes = int(match.group(1))
        seconds = float(match.group(2))

        if not 0 <= minutes <= 5:
            continue

        if not 0 <= seconds < 60:
            continue

        # 直前が数字であっても、先頭数字混入の可能性があるため
        # 妥当な時間候補として記録する
        candidates.append({
            "value": f"{minutes}:{match.group(2)}",
            "position": match.start(),
        })

    if not candidates:
        return ""

    # 複数候補がある場合は、最初の妥当な候補を採用
    return candidates[0]["value"]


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


def clean_horse_name(name):
    name = name.strip()

    name = re.sub(r"^[\]\[|:;,.・\-]+", "", name)
    name = re.sub(r"[|:;,.・\-]+$", "", name)

    name = re.sub(r"/c\d{3}", "", name)

    # 馬名の前後に混入した余分な数字・記号を除く
    name = re.sub(r"^[0O〇]+(?=[ァ-ヶ一-龥])", "", name)
    name = re.sub(r"^[Il1]+(?=[ァ-ヶ一-龥])", "", name)

    return name.strip()


def extract_horse_name(line, prefix_end):
    if prefix_end <= 0:
        return ""

    rest = line[prefix_end:].strip()

    if not rest:
        return ""

    rest = re.sub(r"^[|｜\s]+", "", rest)

    # 馬名の終端候補を探す
    boundaries = []

    sex_match = re.search(
        r"(牡|牝|セ|騸)\s*[0-9]",
        rest
    )

    if sex_match:
        boundaries.append(sex_match.start())

    time_match = re.search(
        r"\d{1,2}:\d{2}\.\d",
        rest
    )

    if time_match:
        boundaries.append(time_match.start())

    if boundaries:
        rest = rest[:min(boundaries)]

    # 余分な列情報を除去する
    rest = rest.strip()

    if not rest:
        return ""

    tokens = rest.split()

    if not tokens:
        return ""

    # OCR上の列区切りより前の文字列を馬名候補とする
    name = clean_horse_name(tokens[0])

    if not name:
        return ""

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


def is_non_horse_line(line):
    return any(
        keyword in line
        for keyword in NON_HORSE_KEYWORDS
    )


def is_result_row(line):
    normalized = normalize_leading_prefix(line)

    if not normalized:
        return False

    if is_non_horse_line(normalized):
        return False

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

    return bool(
        sex_age
        or finish_time
        or is_excluded(normalized)
    )


def parse_horse_row(line, page, side, race_number):
    line = normalize_leading_prefix(line)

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

    if not sex:
        missing.append("sex")

    if not age:
        missing.append("age")

    if not finish_time and not excluded:
        missing.append("finish_time")

    if prefix_status != "confirmed":
        missing.append("prefix_unresolved")

    # OCRで短すぎる馬名になった場合は要確認
    if len(horse_name) <= 1:
        missing.append("horse_name_suspicious")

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
        if row["horse_number"] not in duplicated:
            continue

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
    着順は以下をすべて満たす場合だけ確定する。

    ・馬番が重複していない
    ・全出走馬の走破タイムが取得できている
    ・公式掲載順とタイム順が一致している

    条件を満たさない場合、着順は空欄のままにする。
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

    for i in range(1, len(times)):
        if times[i] < times[i - 1]:
            return False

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


def write_csv(path, fieldnames, rows):
    path.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with path.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames
        )

        writer.writeheader()
        writer.writerows(rows)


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
            "OCRファイルの見出しを確認してください。"
        )

    all_rows = []
    review_rows = []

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

        for line_number, original_line in enumerate(
            block["text"].splitlines(),
            start=1
        ):
            line = original_line.strip()

            if not line:
                continue

            if is_non_horse_line(line):
                continue

            if not is_result_row(line):
                # 数字で始まる行は、抽出漏れの可能性があるため
                # 別ファイルに保存して後から確認できるようにする
                normalized = normalize_leading_prefix(line)

                if re.match(r"^[0-9Il]", normalized):
                    review_rows.append({
                        "page": page,
                        "side": side,
                        "race_number": race_number,
                        "line_number": line_number,
                        "review_reason": "馬行として判定できなかった数字始まりの行",
                        "raw_line": normalized,
                    })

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

    write_csv(
        OUTPUT_FILE,
        FIELDNAMES,
        all_rows
    )

    write_csv(
        REVIEW_FILE,
        REVIEW_FIELDNAMES,
        review_rows
    )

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
    print(f"抽出漏れ確認候補: {len(review_rows)}")
    print("--------------------------------")
    print(f"馬別データ: {OUTPUT_FILE}")
    print(f"確認候補データ: {REVIEW_FILE}")


if __name__ == "__main__":
    main()
