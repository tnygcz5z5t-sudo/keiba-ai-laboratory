
from pathlib import Path
import re
import csv

INPUT_DIR = Path("data/official_extracted_text")
OUTPUT_DIR = Path("data/race_results")
OUTPUT_FILE = OUTPUT_DIR / "race_level_data.csv"


def extract_time(text):
    match = re.search(r"(\d+):(\d{2})\.(\d)", text)
    if match:
        return (
            int(match.group(1)) * 60
            + int(match.group(2))
            + int(match.group(3)) / 10
        )
    return None


def extract_laps(text):
    patterns = [
        r"(?<!\d)(\d{2}\.\d)(?:\s*[-－ー]\s*(\d{2}\.\d)){5,}",
    ]

    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            values = re.findall(r"\d{2}\.\d", match.group(0))
            if len(values) >= 6:
                return [float(value) for value in values]

    return []


def main():
    print("================================")
    print("レース単位データ抽出・第1段階")
    print("================================")

    files = list(INPUT_DIR.glob("*_ocr.txt"))

    if not files:
        raise FileNotFoundError(
            "OCRテキストがありません。先に公式PDF OCRを実行してください。"
        )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    results = []

    for file in files:
        text = file.read_text(encoding="utf-8")

        pages = re.split(r"--- PAGE (\d+) ---", text)

        for i in range(1, len(pages), 2):
            page_number = pages[i]
            page_text = pages[i + 1]

            laps = extract_laps(page_text)

            if not laps:
                continue

            results.append({
                "source_file": file.name,
                "page": page_number,
                "lap_count": len(laps),
                "laps": "-".join(map(str, laps)),
                "lap_total": round(sum(laps), 2),
                "validation": "要確認"
            })

    with OUTPUT_FILE.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=[
                "source_file",
                "page",
                "lap_count",
                "laps",
                "lap_total",
                "validation"
            ]
        )
        writer.writeheader()
        writer.writerows(results)

    print(f"抽出候補数: {len(results)}")
    print(f"保存先: {OUTPUT_FILE}")
    print("※ この段階では自動抽出候補。学習データにはまだ使用しません。")


if __name__ == "__main__":
    main()
