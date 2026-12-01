
from pathlib import Path
import re
import csv

INPUT_FILE = Path(
    "data/official_extracted_text/2026-4tokyo2_race_ocr.txt"
)
OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "race_level_data.csv"

VERSION = "2026-12-01-12"


def normalize_text(text):
    # OCRによる小数点周辺の空白を補正
    text = re.sub(
        r"(\d)\s*\.\s*(\d)",
        r"\1.\2",
        text
    )
    return text


def time_to_seconds(value):
    value = normalize_text(value)

    match = re.fullmatch(
        r"(\d):(\d{2})\.(\d)",
        value
    )

    if match:
        minutes, seconds, tenth = map(
            int, match.groups()
        )
        return minutes * 60 + seconds + tenth / 10

    match = re.fullmatch(r"(\d{1,2})\.(\d)", value)

    if match:
        seconds, tenth = map(int, match.groups())
        return seconds + tenth / 10

    return None


def extract_laps(line):
    line = normalize_text(line)

    values = re.findall(
        r"(\d{1,2})\.(\d)",
        line
    )

    laps = [
        float(f"{a}.{b}")
        for a, b in values
    ]

    return laps if len(laps) >= 6 else []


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
        race_number += 1 if side == "LEFT" else 2

        blocks.append({
            "race_number": race_number,
            "text": text[start:end]
        })

    return blocks


def extract_distance(header):
    match = re.search(
        r"(?<!\d)([1-3])[.,]\s*(\d{3})",
        header
    )

    if not match:
        return None

    return (
        int(match.group(1)) * 1000
        + int(match.group(2))
    )


def extract_going(header):
    pair_match = re.search(
        r"(不良|稍重|重|良)\s*[・/]\s*"
        r"(不良|稍重|重|良)",
        header
    )

    if pair_match:
        return pair_match.group(1), pair_match.group(2)

    code_match = re.search(
        r"コード.{0,30}?(不良|稍重|重|良)",
        header
    )

    if code_match:
        return code_match.group(1), ""

    return "", ""


def extract_race_info(lines):
    header = "\n".join(lines[:12])

    distance = extract_distance(header)

    if "障害" in header:
        course_type = "障害"
    elif "ダート" in header:
        course_type = "ダート"
    elif "芝" in header:
        course_type = "芝"
    else:
        course_type = ""

    turf_going, dirt_going = extract_going(header)

    if course_type == "ダート":
        dirt_going = turf_going
        turf_going = ""

    return distance, course_type, turf_going, dirt_going


def extract_winner_time(lines):
    for line in lines:
        if any(
            word in line
            for word in ["レコード", "本賞", "発走"]
        ):
            continue

        if "|" not in line:
            continue

        matches = re.findall(
            r"\d:\d{2}\.\d",
            normalize_text(line)
        )

        if matches:
            return matches[-1]

    return None


def extract_passage_laps(lines, distance, winner_seconds):
    """
    200mごとの累積通過タイムからラップを計算する。
    """

    if (
        not distance
        or distance % 200 != 0
        or winner_seconds is None
    ):
        return []

    passage_line = next(
        (
            line for line in lines
            if "通過タイム" in line
        ),
        None
    )

    if passage_line is None:
        return []

    passage_text = passage_line.split(
        "通過タイム", 1
    )[1]

    passage_text = normalize_text(passage_text)

    values = re.findall(
        r"(?<!\d)(\d:\d{2}\.\d|\d{1,2}\.\d)(?!\d)",
        passage_text
    )

    times = [
        time_to_seconds(value)
        for value in values
    ]

    expected_count = distance // 200 - 1

    if len(times) != expected_count:
        return []

    if any(value is None for value in times):
        return []

    if any(
        times[i] >= times[i + 1]
        for i in range(len(times) - 1)
    ):
        return []

    if times[-1] >= winner_seconds:
        return []

    cumulative = [0.0] + times + [winner_seconds]

    laps = [
        round(
            cumulative[i + 1] - cumulative[i],
            1
        )
        for i in range(len(cumulative) - 1)
    ]

    if any(lap <= 0 for lap in laps):
        return []

    return laps


def compare_laps(first, second):
    if not first or not second:
        return "判定不可"

    if len(first) != len(second):
        return "不一致"

    if all(
        abs(a - b) <= 0.1
        for a, b in zip(first, second)
    ):
        return "一致"

    return "不一致"


def main():
    print("================================")
    print("JRAレース情報・整合性監査")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"OCRファイルがありません: {INPUT_FILE}"
        )

    text = INPUT_FILE.read_text(encoding="utf-8")
    blocks = split_race_blocks(text)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results = []

    for block in blocks:
        lines = block["text"].splitlines()

        (
            distance,
            course_type,
            turf_going,
            dirt_going
        ) = extract_race_info(lines)

        winner_time = extract_winner_time(lines)

        winner_seconds = (
            time_to_seconds(winner_time)
            if winner_time else None
        )

        # 公式ハロンタイム
        lap_line = next(
            (
                line for line in lines
                if "ハロンタイム" in line
            ),
            None
        )

        official_laps = []

        if lap_line is not None:
            lap_text = lap_line.split(
                "ハロンタイム", 1
            )[1]

            official_laps = extract_laps(lap_text)

        # 通過タイムから算出
        passage_laps = extract_passage_laps(
            lines,
            distance,
            winner_seconds
        )

        # 公式ラップを優先
        if official_laps:
            laps = official_laps
            lap_status = "公式ハロンタイム取得"

            if passage_laps:
                passage_check = compare_laps(
                    official_laps,
                    passage_laps
                )
            else:
                passage_check = "未照合"

        elif passage_laps:
            laps = passage_laps
            lap_status = "通過タイムから算出"
            passage_check = "算出元"

        else:
            laps = []
            lap_status = "ラップ未取得"
            passage_check = "判定不可"

        lap_total = (
            round(sum(laps), 1)
            if laps else ""
        )

        if distance and distance % 200 == 0 and laps:
            expected_laps = distance // 200

            lap_count_check = (
                "一致"
                if len(laps) == expected_laps
                else "不一致"
            )
        else:
            expected_laps = ""
            lap_count_check = "判定不可"

        if laps and winner_seconds is not None:
            difference = round(
                abs(winner_seconds - lap_total),
                1
            )

            time_check = (
                "一致"
                if difference <= 0.1
                else "不一致"
            )
        else:
            difference = ""
            time_check = "判定不可"

        # 品質判定
        if not distance or not course_type:
            quality = "情報不足"

        elif course_type == "障害":
            quality = "分析対象外"

        elif not turf_going and not dirt_going:
            quality = "馬場状態未取得"

        elif not laps:
            quality = "ラップ未取得"

        elif (
            lap_count_check != "一致"
            or time_check != "一致"
            or passage_check == "不一致"
        ):
            quality = "要確認"

        else:
            quality = "確認済み候補"

        results.append({
            "source_file": INPUT_FILE.name,
            "race_number": block["race_number"],
            "distance": distance or "",
            "course_type": course_type,
            "turf_going": turf_going,
            "dirt_going": dirt_going,
            "winner_time": winner_time or "",
            "lap_count": len(laps),
            "expected_laps": expected_laps,
            "laps": "-".join(
                f"{value:.1f}" for value in laps
            ),
            "lap_total": lap_total,
            "time_difference": difference,
            "lap_status": lap_status,
            "lap_count_check": lap_count_check,
            "time_check": time_check,
            "passage_lap_check": passage_check,
            "quality": quality
        })

        print(
            f"{block['race_number']}R "
            f"距離:{distance or '未取得'} "
            f"コース:{course_type or '未取得'} "
            f"芝馬場:{turf_going or '未取得'} "
            f"ダート馬場:{dirt_going or '未取得'}"
        )

        print(
            f"  ラップ:{lap_status} "
            f"照合:{passage_check} "
            f"品質:{quality}"
        )

        if laps:
            print(
                "  ",
                "-".join(f"{v:.1f}" for v in laps)
            )

    fields = [
        "source_file",
        "race_number",
        "distance",
        "course_type",
        "turf_going",
        "dirt_going",
        "winner_time",
        "lap_count",
        "expected_laps",
        "laps",
        "lap_total",
        "time_difference",
        "lap_status",
        "lap_count_check",
        "time_check",
        "passage_lap_check",
        "quality"
    ]

    with OUTPUT_FILE.open(
        "w",
        newline="",
        encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fields
        )
        writer.writeheader()
        writer.writerows(results)

    print("--------------------------------")
    print(f"対象レース数: {len(results)}")
    print(f"保存先: {OUTPUT_FILE}")
    print("※ 障害レースは分析対象外")
    print("※ 学習データにはまだ投入しません")
    print("================================")


if __name__ == "__main__":
    main()
