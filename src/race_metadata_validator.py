
from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")
AUDIT_FILE = Path("data/manual_audit.csv")

VERSION = "2026-12-01-03"


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def main():
    print("================================")
    print("JRAレース情報・品質検証")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"入力ファイルがありません: {INPUT_FILE}")

    rows = read_csv(INPUT_FILE)

    # 障害レースは分析対象から除外
    target_rows = [r for r in rows if r["course_type"] != "障害"]
    excluded_rows = [r for r in rows if r["course_type"] == "障害"]

    errors = []
    warnings = []
    race_numbers = set()

    for row in target_rows:
        race = row["race_number"]
        race_numbers.add(race)

        distance = row["distance"]
        course = row["course_type"]
        turf = row["turf_going"]
        dirt = row["dirt_going"]

        if not distance:
            errors.append(f"{race}R: 距離が未取得")

        if course not in ["芝", "ダート"]:
            errors.append(f"{race}R: コース種別が不正")

        if course == "芝" and not turf:
            errors.append(f"{race}R: 芝馬場状態が未取得")

        if course == "ダート" and not dirt:
            errors.append(f"{race}R: ダート馬場状態が未取得")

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

    # 手動照合記録
    if AUDIT_FILE.exists():
        audit_rows = read_csv(AUDIT_FILE)

        verified = {
            row.get("race_number", "")
            for row in audit_rows
            if row.get("manual_audit_status") == "verified"
            and row.get("race_number", "") in race_numbers
        }
    else:
        verified = set()
        warnings.append("手動照合ファイルがありません")

    unaudited = race_numbers - verified

    print(f"全レース数: {len(rows)}")
    print(f"分析対象レース数: {len(target_rows)}")
    print(f"障害レース除外数: {len(excluded_rows)}")
    print(f"エラー数: {len(errors)}")
    print(f"警告数: {len(warnings)}")

    print("--------------------------------")
    print("【手動照合状況・障害レース除外後】")
    print(f"照合済み: {len(verified)} / {len(target_rows)}")

    if unaudited:
        print("未照合レース:", ", ".join(
            f"{race}R" for race in sorted(unaudited, key=int)
        ))
    else:
        print("未照合レース: なし")

    for message in errors:
        print("ERROR:", message)

    for message in warnings:
        print("WARNING:", message)

    print("--------------------------------")

    if errors:
        print("判定: 要修正")
    else:
        print("判定: 基本項目の形式チェック合格")

    print("※ 障害レースは分析対象外")
    print("※ 学習データへの追加はまだ行っていません")


if __name__ == "__main__":
    main()
