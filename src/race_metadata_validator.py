from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")


def main():
    print("================================")
    print("JRAレース情報・品質検証")
    print("VERSION: 2026-12-01-01")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"入力ファイルがありません: {INPUT_FILE}"
        )

    with INPUT_FILE.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:
        rows = list(csv.DictReader(f))

    errors = []
    warnings = []

    for row in rows:
        race = row["race_number"]
        distance = row["distance"]
        course = row["course_type"]
        turf = row["turf_going"]
        dirt = row["dirt_going"]

        if not distance:
            errors.append(f"{race}R: 距離が未取得")

        if course not in ["芝", "ダート", "障害"]:
            errors.append(f"{race}R: コース種別が不正")

        if course == "芝" and not turf:
            errors.append(f"{race}R: 芝馬場状態が未取得")

        if course == "ダート" and not dirt:
            errors.append(f"{race}R: ダート馬場状態が未取得")

        if course == "芝" and dirt:
            warnings.append(f"{race}R: 芝レースにダート馬場情報あり")

        if course == "ダート" and turf:
            warnings.append(f"{race}R: ダートレースに芝馬場情報あり")

        if course == "障害" and (not turf or not dirt):
            warnings.append(f"{race}R: 障害レースの馬場情報を要確認")

        if distance:
            try:
                value = int(distance)
                if value < 800 or value > 5000:
                    errors.append(f"{race}R: 距離が範囲外")
            except ValueError:
                errors.append(f"{race}R: 距離が数値ではない")

        if turf and turf not in ["良", "稍重", "重", "不良"]:
            errors.append(f"{race}R: 芝馬場状態が不正")

        if dirt and dirt not in ["良", "稍重", "重", "不良"]:
            errors.append(f"{race}R: ダート馬場状態が不正")

    print(f"検査レース数: {len(rows)}")
    print(f"エラー数: {len(errors)}")
    print(f"警告数: {len(warnings)}")

    for message in errors:
        print("ERROR:", message)

    for message in warnings:
        print("WARNING:", message)

    print("--------------------------------")

    if errors:
        print("判定: 要修正")
    else:
        print("判定: 基本項目の形式チェック合格")

    print("※ 公式PDFとの照合は別途必要")


if __name__ == "__main__":
    main()
