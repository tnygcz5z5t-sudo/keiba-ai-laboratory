
from pathlib import Path
import csv
import re

INPUT_FILE = Path(
    "data/official_extracted_text/2026-4tokyo2_race_ocr.txt"
)

OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "horse_result_data.csv"

VERSION = "2026-12-07-01"

SEX_AGE_PATTERN = re.compile(
    r"(牡|牝|セ|騙)\s*\d+"
)

TIME_PATTERN = re.compile(
    r"(?<!\d)(\d:\d{2}\.\d)(?!\d)"
)

CIRCLED_NUMBERS = {
    "①": 1, "②": 2, "③": 3, "④": 4, "⑤": 5,
    "⑥": 6, "⑦": 7, "⑧": 8, "⑨": 9, "⑩": 10,
    "⑪": 11, "⑫": 12, "⑬": 13, "⑭": 14, "⑮": 15,
    "⑯": 16, "⑰": 17, "⑱": 18, "⑲": 19, "⑳": 20
}


def normalize_text(text):
    text = re.sub(
        r"(\d)\s*\.\s*(\d)",
        r"\1.\2",
        text
    )

    text = text.replace("｜", "|")
    return text.strip()


def split_race_blocks(text):
    pattern = r"--- PAGE (\d+) (LEFT|RIGHT) ---"
    matches = list(re.finditer(pattern, text))

    blocks = []

    for i, match in enumerate(matches):
        page = int(match.group(1))
        side = match.group(2)

        if not 1 <= page <= 6:
            continue

        start = match.end()

        end = (
            matches[i + 1].start()
            if i + 1 < len(matches)
            else len(text)
        )

        race_number = (page - 1) * 2

        if side == "LEFT":
            race_number += 1
        else:
            race_number += 2

        blocks.append({
            "page": page,
            "side": side,
            "race_number": race_number,
            "text": text[start:end]
        })

    return blocks


def extract_result_lines(lines):
    result_lines = []
    started = False

    for line in lines:
        stripped = line.strip()

        if not started:
            if "本賞" in stripped or "本 賞" in stripped:
                started = True
            continue

        if any(
            marker in stripped
            for marker in [
                "ハロンタイム",
                "通過タイム",
                "通過順位",
                "通過コーナー順"
            ]
        ):
            break

        if SEX_AGE_PATTERN.search(stripped):
            result_lines.append(normalize_text(stripped))

    return result_lines


def extract_horse_identity(line):
    sex_match = SEX_AGE_PATTERN.search(line)

    if not sex_match:
        return None

    prefix = line[:sex_match.start()]

    # 枠番・馬番を抽出
    frame = ""
    horse_number = ""

    two_numbers = re.match(
        r"^\s*(\d{1,2})\s*(?:[|]\s*|\s+)(\d{1,2})\s*",
        prefix
    )

    if two_numbers:
        frame = two_numbers.group(1)
        horse_number = two_numbers.group(2)
        name_start = two_numbers.end()

    else:
        one_number = re.match(
            r"^\s*(\d{1,2})\s*",
            prefix
        )

        if one_number:
            horse_number = one_number.group(1)
            name_start = one_number.end()
        else:
            name_start = 0

    horse_name = prefix[name_start:]

    # OCRで付加された丸数字や記号を除去
    horse_name = re.sub(
        r"[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳@]",
        "",
        horse_name
    )

    horse_name = horse_name.replace("|", " ")
    horse_name = re.sub(r"\s+", "", horse_name)
    horse_name = horse_name.strip("・:：")

    if not horse_name:
        return None

    sex_age = sex_match.group(0)

    # 斤量は性齢の後ろから取得できた場合のみ保存
    after_sex = line[sex_match.end():]

    weight_match = re.search(
        r"(?<!\d)(\d{2}(?:\.\d)?)(?!\d)",
        after_sex
    )

    carried_weight = (
        weight_match.group(1)
        if weight_match
        else ""
    )

    return {
        "frame": frame,
        "horse_number": horse_number,
        "horse_name": horse_name,
        "sex_age": sex_age,
        "carried_weight": carried_weight
    }


def extract_time(line):
    line = normalize_text(line)

    match = TIME_PATTERN.search(line)

    if not match:
        return "", ""

    return match.group(1), line[match.end():]


def extract_odds_and_popularity(after_time):
    odds = ""
    popularity = ""

    odds_matches = re.findall(
        r"(?<!\d)(\d{1,4}\.\d)",
        after_time
    )

    if odds_matches:
        odds = odds_matches[-1]

    for character, number in CIRCLED_NUMBERS.items():
        if character in after_time:
            popularity = number

    return odds, popularity


def parse_horse_line(line, finish, block):
    identity = extract_horse_identity(line)

    if identity is None:
        return None

    finish_time, after_time = extract_time(line)

    odds, popularity = extract_odds_and_popularity(
        after_time
    )

    missing = []

    if not identity["horse_name"]:
        missing.append("horse_name")

    if not finish_time:
        missing.append("finish_time")

    if not identity["horse_number"]:
        missing.append("horse_number")

    if not identity["carried_weight"]:
        missing.append("carried_weight")

    if not odds:
        missing.append("odds")

    if not popularity:
        missing.append("popularity")

    parse_status = (
        "check_required"
        if missing
        else "parsed"
    )

    return {
        "page": block["page"],
        "side": block["side"],
        "race_number": block["race_number"],
        "finish": finish,
        "frame": identity["frame"],
        "horse_number": identity["horse_number"],
        "horse_name": identity["horse_name"],
        "sex_age": identity["sex_age"],
        "carried_weight": identity["carried_weight"],
        "finish_time": finish_time,
        "odds": odds,
        "popularity": popularity,
        "parse_status": parse_status,
        "missing_fields": ",".join(missing),
        "raw_line": line
    }


def main():
    print("================================")
    print("JRA馬別結果データ抽出")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"OCRファイルがありません: {INPUT_FILE}"
        )

    text = INPUT_FILE.read_text(encoding="utf-8")

    blocks = split_race_blocks(text)

    OUTPUT_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    results = []

    total_races = 0
    excluded_races = 0

    for block in blocks:
        lines = block["text"].splitlines()

        if "障害" in "\n".join(lines[:12]):
            excluded_races += 1

            print(
                f"{block['race_number']}R: 障害・分析対象外"
            )
            continue

        result_lines = extract_result_lines(lines)

        if not result_lines:
            print(
                f"{block['race_number']}R: 結果行を取得できません"
            )
            continue

        total_races += 1

        race_count = 0

        for finish, line in enumerate(
            result_lines,
            start=1
        ):
            result = parse_horse_line(
                line,
                finish,
                block
            )

            if result:
                results.append(result)
                race_count += 1

        print(
            f"{block['race_number']}R: "
            f"馬データ {race_count}件"
        )

    fields = [
        "page",
        "side",
        "race_number",
        "finish",
        "frame",
        "horse_number",
        "horse_name",
        "sex_age",
        "carried_weight",
        "finish_time",
        "odds",
        "popularity",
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

    parsed = sum(
        1 for row in results
        if row["parse_status"] == "parsed"
    )

    check_required = len(results) - parsed

    print("--------------------------------")
    print(f"分析対象レース数: {total_races}")
    print(f"障害除外レース数: {excluded_races}")
    print(f"抽出馬データ数: {len(results)}")
    print(f"解析完了: {parsed}")
    print(f"要確認: {check_required}")
    print(f"保存先: {OUTPUT_FILE}")
    print("※ OCRの読み取り結果をそのまま保存します")
    print("※ 着順はPDF上の掲載順を使用します")
    print("================================")


if __name__ == "__main__":
    main()
