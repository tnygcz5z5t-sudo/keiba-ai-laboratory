
from pathlib import Path
import re
import csv

INPUT_FILE = Path(
    "data/official_extracted_text/2026-4tokyo2_race_ocr.txt"
)
OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "race_level_data.csv"


def extract_laps(line):
    values = re.findall(r"(\d{1,2})\s*\.\s*(\d)", line)
    laps = [float(f"{a}.{b}") for a, b in values]
    return laps if len(laps) >= 6 else []


def time_to_seconds(value):
    match = re.search(r"(\d):(\d{2})\.(\d)", value)

    if not match:
        return None

    minutes, seconds, tenth = map(int, match.groups())
    return minutes * 60 + seconds + tenth / 10


def split_race_blocks(text):
    pattern = r"--- PAGE (\d+) (LEFT|RIGHT) ---"
    matches = list(re.finditer(pattern, text))
    blocks = []

    for i, match in enumerate(matches):
        page = int(match.group(1))
        side = match.group(2)

        # 7ページ目以降は集計ページなので除外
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


def extract_race_info(lines):
    header = "\n".join(lines[:8])

    surface = ""
    if "ダート" in header:
        surface = "ダート"
    elif "芝" in header:
        surface = "芝"

    going = ""
    for condition in ["不良", "重", "稍重", "良"]:
        if condition in header:
            going = condition
            break

    distance = None

    distance_match = re.search(
        r"(?<!\d)([1-3])[.,]\s*(\d{3})",
        header
    )

    if distance_match:
        distance = (
            int(distance_match.group(1)) * 1000
            + int(distance_match.group(2))
        )

    return distance, surface, going


def extract_winner_time(lines):
    for line in lines:
        if any(
            word in line
            for word in ["レコード", "本賞", "発走"]
        ):
            continue

        if "|" not in line:
            continue

        matches = re.findall(r"(\d:\d{2}\.\d)", line)

        if matches:
            return matches[-1]

    return None


def main():
    print("================================")
    print("JRAレース情報・整合性監査")
    print("VERSION: 2026-12-01-07")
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

        distance, surface, going = extract_race_info(lines)

        winner_time = extract_winner_time(lines)
        winner_seconds = (
            time_to_seconds(winner_time)
            if winner_time else None
        )

        lap_line = next(
            (
                line for line in lines
                if "ハロンタイム" in line
            ),
            None
        )

        if lap_line is None:
            laps = []
            lap_status = "ハロンタイム記載なし"
        else:
            lap_text = lap_line.split(
                "ハロンタイム", 1
            )[1]

            laps = extract_laps(lap_text)

            lap_status = (
                "取得成功"
                if laps
                else "OCR数字読み取り失敗"
            )

        lap_total = round(sum(laps), 1) if laps else ""

        # 距離から期待ラップ数を計算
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

        # 勝ちタイムとラップ合計を比較
        if laps and winner_seconds is not None:
            difference = round(
                abs(winner_seconds - lap_total), 1
            )

            time_check = (
                "一致"
                if difference <= 0.1
                else "不一致"
            )
        else:
            difference = ""
            time_check = "判定不可"

        # データ品質判定
        if not distance or not surface or not going:
            quality = "情報不足"

        elif lap_status != "取得成功":
            quality = "ラップ未取得"

        elif (
            lap_count_check != "一致"
            or time_check != "一致"
        ):
            quality = "要確認"

        else:
            quality = "確認済み候補"

        results.append({
            "source_file": INPUT_FILE.name,
            "race_number": block["race_number"],
            "distance": distance or "",
            "surface": surface,
            "going": going,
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
            "quality": quality
        })

        print(
            f"{block['race_number']}R "
            f"距離:{distance or '未取得'} "
            f"コース:{surface or '未取得'} "
            f"馬場:{going or '未取得'} "
            f"ラップ数:{len(laps)} "
            f"判定:{quality}"
        )

    fields = [
        "source_file",
        "race_number",
        "distance",
        "surface",
        "going",
        "winner_time",
        "lap_count",
        "expected_laps",
        "laps",
        "lap_total",
        "time_difference",
        "lap_status",
        "lap_count_check",
        "time_check",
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
    print("※ まだ学習データには投入しません")
    print("================================")


if __name__ == "__main__":
    main()
