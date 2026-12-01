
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
        if page < 1 or page > 6:
            continue

        start = match.end()

        # 次のページ区切りまでを現在の欄とする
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


def extract_winner_time(lines):
    for line in lines:
        if any(word in line for word in ["レコード", "本賞", "発走"]):
            continue

        if "|" not in line:
            continue

        matches = re.findall(r"(\d:\d{2}\.\d)", line)

        if matches:
            return matches[-1]

    return None


def main():
    print("================================")
    print("JRA公式レース結果・ラップ監査")
    print("VERSION: 2026-12-01-05")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"対象OCRファイルがありません: {INPUT_FILE}"
        )

    text = INPUT_FILE.read_text(encoding="utf-8")
    blocks = split_race_blocks(text)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results = []

    for block in blocks:
        lines = block["text"].splitlines()

        winner_time = extract_winner_time(lines)
        winner_seconds = (
            time_to_seconds(winner_time)
            if winner_time else None
        )

        lap_line = next(
            (line for line in lines if "ハロンタイム" in line),
            None
        )

        if lap_line is None:
            laps = []
            reason = "ハロンタイム記載なし"
        else:
            lap_text = lap_line.split("ハロンタイム", 1)[1]
            laps = extract_laps(lap_text)
            reason = (
                "取得成功" if laps
                else "OCR数字読み取り失敗"
            )

        lap_total = round(sum(laps), 1) if laps else ""

        if not laps:
            validation = "ラップ未取得"
            difference = ""
        elif winner_seconds is None:
            validation = "勝ちタイム未取得"
            difference = ""
        else:
            difference = round(
                abs(winner_seconds - lap_total), 1
            )
            validation = (
                "一致" if difference <= 0.1
                else "要確認"
            )

        results.append({
            "source_file": INPUT_FILE.name,
            "race_number": block["race_number"],
            "lap_count": len(laps),
            "laps": "-".join(f"{v:.1f}" for v in laps),
            "lap_total": lap_total,
            "winner_time": winner_time or "",
            "time_difference": difference,
            "lap_status": reason,
            "validation": validation
        })

        print(
            f"{block['race_number']}R "
            f"ラップ:{reason} "
            f"勝ちタイム:{winner_time or '未取得'} "
            f"判定:{validation}"
        )

    fields = [
        "source_file",
        "race_number",
        "lap_count",
        "laps",
        "lap_total",
        "winner_time",
        "time_difference",
        "lap_status",
        "validation"
    ]

    with OUTPUT_FILE.open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)

    print("--------------------------------")
    print(f"対象ファイル: {INPUT_FILE.name}")
    print(f"レース欄数: {len(results)}")
    print(f"保存先: {OUTPUT_FILE}")
    print("※ 学習データにはまだ使用しません")


if __name__ == "__main__":
    main()
