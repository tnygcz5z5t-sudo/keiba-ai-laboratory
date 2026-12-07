
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")
REVIEW_FILE = Path("data/race_results/horse_result_review.csv")

VERSION = "2026-12-07-10"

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
    "3連複票数",
    "3連単票数",
    "単勝票数",
    "複勝票数",
    "ワイド票数",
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
    line = normalize_all(line).strip()

    # 行頭にだけ現れるOCR誤認
    line = re.sub(r"^[Il]", "1", line)

    return line


def parse_prefix(line):
    """
    枠番と馬番を抽出する。

    対応例:
      8|12|⑳
      5|]5|
      4|7|⑳
      8 116
      7|144

    OCR由来の余分な記号・数字がある場合は候補として扱う。
    """

    line = normalize_leading_prefix(line)

    # 最初の数字は枠番でなければならない
    frame_match = re.match(r"^([1-8])", line)

    if not frame_match:
        return "", "", 0, "unresolved"

    frame = int(frame_match.group(1))
    position = frame_match.end()

    rest = line[position:]

    # 枠番と馬番の間には空白または縦線があることを想定
    separator = re.match(r"^\s*(?:\|\s*)?", rest)

    if not separator:
        return "", "", 0, "unresolved"

    position += separator.end()
    rest = line[position:]

    # 馬番の前に混入したOCR記号を除去
    rest = re.sub(r"^[\]\[(){}'\"`@⑳⑪⑫⑬⑭⑮⑯⑰⑱⑲\s]+", "", rest)

    number_match = re.match(r"(\d{1,3})", rest)

    if not number_match:
        return "", "", 0, "unresolved"

    number_text = number_match.group(1)
    number_position = position + number_match.end()

    horse_number = None
    status = "unresolved"

    # 通常の1桁・2桁の馬番
    if len(number_text) <= 2:
        value = int(number_text)

        if 1 <= value <= 18:
            horse_number = value
            status = "confirmed"

    # 3桁の場合はOCRで余分な数字が混入した可能性を調べる
    elif len(number_text) == 3:
        first_two = int(number_text[:2])
        last_two = int(number_text[-2:])

        if 10 <= first_two <= 18:
            horse_number = first_two
            status = "ocr_candidate"

        # 例: 116 -> 16 の可能性
        if number_text.startswith("11") and 10 <= last_two <= 18:
            horse_number = last_two
            status = "ocr_candidate"

    if horse_number is None:
        return frame, "", number_position, "unresolved"

    return frame, horse_number, number_position, status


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


def extract_finish_time(line):
    """
    走破タイムを抽出する。

    例:
      1:47.1
      21:47.1 -> 1:47.1 のOCR誤認候補
      I1:25.6 -> 1:25.6 のOCR誤認候補

    余分な先頭数字を除去した場合は、
    OCR補正として扱う。
    """

    line = normalize_all(line)

    pattern = re.compile(
        r"([0-9Il]{1,3}):([0-9]{2}\.[0-9])"
    )

    for match in pattern.finditer(line):
        minute_text = match.group(1)
        seconds_text = match.group(2)

        minute_text = minute_text.replace("I", "1")
        minute_text = minute_text.replace("l", "1")

        minutes = int(minute_text)
        seconds = float(seconds_text)

        # 通常のタイム
        if 0 <= minutes <= 5 and 0 <= seconds < 60:
            return f"{minutes}:{seconds_text}"

        # 先頭にOCR誤認の数字が付いた可能性
        if len(minute_text) >= 2:
            corrected = int(minute_text[1:])

            if 0 <= corrected <= 5 and 0 <= seconds < 60:
                return f"{corrected}:{seconds_text}"

    return ""


def time_to_seconds(value):
    if not value:
        return None

    match = re.fullmatch(
        r"(\d+):(\d{2}\.\d)",
        value
    )

    if not match:
        return None

    return (
        int(match.group(1)) * 60
        + float(match.group(2))
    )


def clean_horse_name(name):
    name = name.strip()

    name = re.sub(r"^[\]\[|:;,.・\-⑳⑪⑫⑬⑭⑮⑯⑰⑱⑲]+", "", name)
    name = re.sub(r"[|:;,.・\-]+$", "", name)

    name = re.sub(r"/c\d{3}", "", name)

    # 馬名の前後に混入した数字・記号を除去
    name = re.sub(
        r"^[0O〇Il1]+(?=[ァ-ヶ一-龥])",
        "",
        name
    )

    # 連続空白を整理
    name = re.sub(r"\s+", "", name)

    return name.strip()


def extract_horse_name(line, prefix_end):
    if prefix_end <= 0:
        return ""

    rest = line[prefix_end:].strip()

    if not rest:
        return ""

    # 馬番直後に混入した区切り記号・丸数字を除去
    rest = re.sub(
        r"^[\s|:;,.・\-⑳⑪⑫⑬⑭⑮⑯⑰⑱⑲]+",
        "",
        rest
    )

    # 性齢が見つかれば、その直前までを馬名とする
    sex_match = re.search(
        r"(牡|牝|セ|騸)\s*[0-9]",
        rest
    )

    if sex_match:
        name_part = rest[:sex_match.start()]
    else:
        # 性齢が取れない場合はタイムの直前までを候補にする
        time_match = re.search(
            r"[0-9Il]{1,3}:[0-9]{2}\.[0-9]",
            rest
        )

        if time_match:
            name_part = rest[:time_match.start()]
        else:
            # 区切り線がある場合はその前まで
            name_part = re.split(r"[|]", rest, maxsplit=1)[0]

    name = clean_horse_name(name_part)

    if not name:
        return ""

    # 日本語・英字を含まない文字列は馬名としない
    if not re.search(r"[ァ-ヶ一-龥A-Za-z]", name):
        return ""

    # 1文字だけの馬名はOCR誤認の可能性が高い
    if len(name) == 1:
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


def parse_horse_row(line, page, side, race_number):
    line = normalize_leading_prefix(line)

    if is_non_horse_line(line):
        return None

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

    # 馬名だけでなく、性齢・タイム・除外情報も確認する
    if not (
        sex_age
        or finish_time
        or excluded
    ):
        return None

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
        missing.append("prefix_ocr_candidate")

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


def validate_horse_number_sequence(rows):
    """
    馬番が1から最大馬番までそろっているか確認する。
    除外馬も馬番の確認対象に含める。
    """

    numbers = []

    for row in rows:
        try:
            number = int(row["horse_number"])
        except (ValueError, TypeError):
            return False

        if not 1 <= number <= 18:
            return False

        numbers.append(number)

    if not numbers:
        return False

    unique_numbers = sorted(set(numbers))

    expected_numbers = list(
        range(1, max(unique_numbers) + 1)
    )

    return unique_numbers == expected_numbers


def assign_finish_order(rows):
    """
    着順確定条件:

    1. 馬番が全行で取得できている
    2. 馬番が重複していない
    3. 馬番に欠番がない
    4. 全出走馬の走破タイムが取得できている
    5. 馬名が1文字だけなどの不審なデータがない

    条件を満たさないレースは着順を確定しない。
    """

    if not rows:
        return False

    if not validate_duplicate_horse_numbers(rows):
        return False

    if not validate_horse_number_sequence(rows):
        return False

    active_rows = [
        row for row in rows
        if row["result_status"] != "excluded"
    ]

    if not active_rows:
        return False

    for row in active_rows:
        if not row["horse_name"]:
            return False

        if len(row["horse_name"]) <= 1:
            return False

        if not row["finish_time"]:
            return False

    # 走破タイムを秒に変換
    for row in active_rows:
        row["_time_seconds"] = time_to_seconds(
            row["finish_time"]
        )

        if row["_time_seconds"] is None:
            return False

    # タイム順に並べて着順を決定
    sorted_rows = sorted(
        active_rows,
        key=lambda row: row["_time_seconds"]
    )

    previous_time = None
    current_rank = 0

    for index, row in enumerate(sorted_rows, start=1):
        current_time = row["_time_seconds"]

        if (
            previous_time is None
            or current_time != previous_time
        ):
            current_rank = index

        row["finish"] = current_rank
        row["parse_status"] = "parsed"

        previous_time = current_time

    # 内部計算用の値を削除
    for row in active_rows:
        row.pop("_time_seconds", None)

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

            normalized = normalize_leading_prefix(line)

            if is_non_horse_line(normalized):
                continue

            row = parse_horse_row(
                normalized,
                page,
                side,
                race_number
            )

            if row:
                race_rows.append(row)
                continue

            # 馬行として認識できなかった数字始まりの行は
            # 捨てずに確認候補へ保存する
            if re.match(r"^[0-9Il]", normalized):
                review_rows.append({
                    "page": page,
                    "side": side,
                    "race_number": race_number,
                    "line_number": line_number,
                    "review_reason": "馬行として判定できなかった数字始まりの行",
                    "raw_line": normalized,
                })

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
