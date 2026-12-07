
from pathlib import Path
import csv
import re

INPUT_FILE = Path("data/official_extracted_text/2026-4tokyo2_race_ocr.txt")
OUTPUT_FILE = Path("data/race_results/horse_result_data.csv")

VERSION = "2026-12-07-07"

# PDFのページ・左右とレース番号の対応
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

    return text


def normalize_digits(text):
    table = str.maketrans(
        "０１２３４５６７８９",
        "0123456789"
    )
    return text.translate(table)


def split_page_blocks(text):
    """
    --- PAGE 1 LEFT ---
    の形式でOCRテキストを分割する。
    """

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
        body = text[start:end]

        if (page, side) in RACE_MAP:
            blocks.append({
                "page": page,
                "side": side,
                "race_number": RACE_MAP[(page, side)],
                "text": body,
            })

    return blocks


def extract_finish_time(line):
    """
    走破タイムを抽出する。

    例:
    1:46.7
    2:01.3

    OCRで 61:46.7 のようになった場合は
    1:46.7 に補正する。
    """

    line = normalize_text(normalize_digits(line))

    match = re.search(r"(\d{1,2}):(\d{2}\.\d)", line)

    if not match:
        return ""

    minutes = match.group(1)
    seconds = match.group(2)

    # OCRによる先頭数字の余分な混入を補正
    if len(minutes) == 2 and int(minutes) > 5:
        minutes = minutes[-1]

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
    """
    性齢を抽出する。
    牡・牝・セ と年齢を対象にする。
    """

    match = re.search(
        r"(牡|牝|セ|騸)\s*([２-９0-9１-９])",
        normalize_digits(line)
    )

    if not match:
        return "", "", ""

    sex = match.group(1)
    age = match.group(2)

    return sex, age, f"{sex}{age}"


def parse_prefix(line):
    """
    行頭から枠番と馬番を抽出する。

    対応例:
    3|3 ダノンダックス
    8|12 イニシャルポイント
    7110 ミスティビーコン
    812 馬名

    枠番・馬番を確定できない場合は空欄にする。
    """

    line = normalize_digits(normalize_text(line)).strip()

    # 区切り記号あり
    match = re.match(
        r"^\s*([1-8])\s*[|]\s*(1[0-8]|[1-9])(?=\s|[|])",
        line
    )

    if match:
        return int(match.group(1)), int(match.group(2)), match.end()

    # 空白区切り
    match = re.match(
        r"^\s*([1-8])\s+(1[0-8]|[1-9])(?=\s)",
        line
    )

    if match:
        return int(match.group(1)), int(match.group(2)), match.end()

    # OCRで区切りが消えた連結数字
    match = re.match(
        r"^\s*([1-8])(1[0-8]|[1-9])(?=[^\d])",
        line
    )

    if match:
        return int(match.group(1)), int(match.group(2)), match.end()

    return "", "", 0


def clean_horse_name(name):
    name = name.strip()

    # OCRで馬名の前に混入した記号などを除去
    name = re.sub(r"^[\]\[|:;,.・\-]+", "", name)
    name = re.sub(r"^[0O０〇]+(?=[ァ-ヶ一-龥])", "", name)
    name = re.sub(r"^[IＩl1]+(?=[ァ-ヶ一-龥])", "", name)

    return name.strip()


def extract_horse_name(line, prefix_end):
    """
    馬番の後から性齢・タイムなどの前までの馬名を抽出。
    """

    if prefix_end <= 0:
        return ""

    rest = line[prefix_end:].strip()

    if not rest:
        return ""

    # 先頭の区切り記号を除去
    rest = re.sub(r"^[|｜\s]+", "", rest)

    # 性齢が出現した位置より前を優先
    sex_match = re.search(r"(牡|牝|セ|騸)\s*[0-9０-９]", rest)

    if sex_match:
        rest = rest[:sex_match.start()]

    # タイムが出現した位置より前を優先
    time_match = re.search(r"\d{1,2}:\d{2}[.．]\d", rest)

    if time_match:
        rest = rest[:time_match.start()]

    # 馬名の後ろにある数値・記号を切り落とす
    tokens = rest.split()

    if not tokens:
        return ""

    name = tokens[0]

    # 馬名先頭のOCRノイズを除去
    name = clean_horse_name(name)

    # 馬名として不自然な数字だけの文字列は除外
    if not re.search(r"[ァ-ヶ一-龥A-Za-z]", name):
        return ""

    return name


def extract_margin(line):
    """
    着差らしき文字列を抽出する。
    判定できない場合は空欄。
    """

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
    """
    馬別結果らしい行かどうかを判定する。
    """

    frame, horse_number, prefix_end = parse_prefix(line)

    if not prefix_end:
        return False

    name = extract_horse_name(line, prefix_end)

    return bool(name)


def parse_horse_row(line, page, side, race_number):
    line = normalize_digits(normalize_text(line)).strip()

    frame, horse_number, prefix_end = parse_prefix(line)

    if not prefix_end:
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

    if excluded:
        result_status = "excluded"
        parse_status = "excluded"
        finish = ""
    else:
        result_status = "finished"
        parse_status = "check_required"
        finish = ""

    if missing and not excluded:
        parse_status = "check_required"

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


def assign_finish_order(rows):
    """
    タイムが全頭分あり、タイム順とOCR行順が一致する場合だけ
    着順を付ける。

    競走除外馬は着順の対象外。
    """

    active_rows = [
        row for row in rows
        if row["result_status"] != "excluded"
    ]

    if not active_rows:
        return

    times = [
        time_to_seconds(row["finish_time"])
        for row in active_rows
    ]

    if any(value is None for value in times):
        return

    sorted_times = sorted(times)

    # 同タイムやOCR順の不一致がある場合は着順を付けない
    if times != sorted_times:
        return

    for index, row in enumerate(active_rows, start=1):
        row["finish"] = index

        if row["parse_status"] == "check_required":
            continue

        row["parse_status"] = "parsed"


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

    all_rows = []

    total_races = 0
    excluded_races = 0

    for block in blocks:
        page = block["page"]
        side = block["side"]
        race_number = block["race_number"]

        if race_number in OBSTACLE_RACES:
            print(f"{race_number}R 馬別データ: 障害レースのため対象外")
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

        assign_finish_order(race_rows)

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

    print("--------------------------------")
    print(f"対象レース数: {total_races}")
    print(f"障害レース除外: {excluded_races}")
    print(f"抽出馬行数: {len(all_rows)}")
    print(f"着順確定: {parsed_total}")
    print(f"競走除外: {excluded_total}")
    print(f"要確認: {check_total}")
    print("--------------------------------")
    print(f"保存先: {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
