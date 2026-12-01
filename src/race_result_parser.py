
from pathlib import Path
import re
import csv

INPUT_DIR = Path("data/official_extracted_text")
OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "race_level_data.csv"


def extract_laps(line):
    # OCR特有の空白を含む小数表記に対応
    values = re.findall(r"(\d{1,2})\s*\.\s*(\d)", line)

    laps = [
        float(f"{integer}.{decimal}")
        for integer, decimal in values
    ]

    if len(laps) >= 6:
        return laps

    return []


def main():
    print("================================")
    print("レース単位ラップ抽出")
    print("VERSION: 2026-12-01-01")
    print("================================")

    files = sorted(INPUT_DIR.glob("*_ocr.txt"))

    if not files:
        raise FileNotFoundError("OCRテキストがありません")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    results = []

    for file in files:
        text = file.read_text(encoding="utf-8")
        lines = text.splitlines()

        for line_number, line in enumerate(lines, start=1):
            if "ハロンタイム" not in line:
                continue

            lap_text = line.split("ハロンタイム", 1)[1]
            laps = extract_laps(lap_text)

            if not laps:
                print(f"抽出失敗: {file.name} / 行 {line_number}")
                continue

            total = round(sum(laps), 2)

            results.append({
                "source_file": file.name,
                "line_number": line_number,
                "lap_count": len(laps),
                "laps": "-".join(f"{v:.1f}" for v in laps),
                "lap_total": total,
                "validation": "要確認"
            })

            print(f"抽出成功: {laps}")
            print(f"合計: {total}秒")

    fields = [
        "source_file",
        "line_number",
        "lap_count",
        "laps",
        "lap_total",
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
    print(f"保存先: {OUTPUT_FILE}")
    print("※ 学習データにはまだ使用しません")


if __name__ == "__main__":
    main()
