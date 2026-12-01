
from pathlib import Path
import re
import csv

INPUT_DIR = Path("data/official_extracted_text")
OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "race_level_data.csv"


def extract_laps(line):
    values = re.findall(r"(\d{1,2})\s*\.\s*(\d)", line)
    laps = [float(f"{a}.{b}") for a, b in values]
    return laps if len(laps) >= 6 else []


def time_to_seconds(value):
    match = re.search(r"(\d+):(\d{2})\.(\d)", value)
    if not match:
        return None
    minutes, seconds, tenth = map(int, match.groups())
    return minutes * 60 + seconds + tenth / 10


def find_nearest_time(lines, target_index, lap_total):
    candidates = []

    start = max(0, target_index - 35)
    end = min(len(lines), target_index + 10)

    for i in range(start, end):
        for match in re.finditer(r"\b\d:\d{2}\.\d\b", lines[i]):
            value = match.group()
            seconds = time_to_seconds(value)

            if seconds is not None:
                candidates.append({
                    "time": value,
                    "seconds": seconds,
                    "line": i
                })

    if not candidates:
        return None

    candidates.sort(
        key=lambda x: (
            abs(x["seconds"] - lap_total),
            abs(x["line"] - target_index)
        )
    )

    return candidates[0]


def find_race_number(lines, target_index):
    for i in range(target_index, max(-1, target_index - 60), -1):
        match = re.search(r"第\s*(\d+)\s*競走", lines[i])
        if match:
            return int(match.group(1))
    return None


def main():
    print("================================")
    print("JRAレース結果・ラップ照合")
    print("VERSION: 2026-12-01-02")
    print("================================")

    files = sorted(INPUT_DIR.glob("*_ocr.txt"))

    if not files:
        raise FileNotFoundError("OCRテキストがありません")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results = []

    for file in files:
        lines = file.read_text(
            encoding="utf-8"
        ).splitlines()

        for line_number, line in enumerate(lines):
            if "ハロンタイム" not in line:
                continue

            lap_text = line.split("ハロンタイム", 1)[1]
            laps = extract_laps(lap_text)

            if not laps:
                continue

            lap_total = round(sum(laps), 1)
            winner = find_nearest_time(
                lines, line_number, lap_total
            )

            race_number = find_race_number(
                lines, line_number
            )

            if winner is None:
                winner_time = ""
                difference = ""
                validation = "勝ちタイム未検出"
            else:
                winner_time = winner["time"]
                difference = round(
                    abs(winner["seconds"] - lap_total), 1
                )

                if difference <= 0.1:
                    validation = "一致"
                else:
                    validation = "要確認"

            results.append({
                "source_file": file.name,
                "race_number": race_number or "",
                "line_number": line_number + 1,
                "lap_count": len(laps),
                "laps": "-".join(f"{v:.1f}" for v in laps),
                "lap_total": lap_total,
                "winner_time": winner_time,
                "time_difference": difference,
                "validation": validation
            })

    fields = [
        "source_file",
        "race_number",
        "line_number",
        "lap_count",
        "laps",
        "lap_total",
        "winner_time",
        "time_difference",
        "validation"
    ]

    with OUTPUT_FILE.open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    print("--------------------------------")
    print(f"抽出候補数: {len(results)}")

    for row in results:
        print(
            f"{row['race_number']}R "
            f"ラップ合計:{row['lap_total']}秒 "
            f"勝ちタイム:{row['winner_time']} "
            f"判定:{row['validation']}"
        )

    print(f"保存先: {OUTPUT_FILE}")
    print("※ 一致判定も最終確認前の候補です")


if __name__ == "__main__":
    main()
