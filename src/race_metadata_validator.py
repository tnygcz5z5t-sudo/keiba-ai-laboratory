
from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")
AUDIT_FILE = Path("data/manual_audit.csv")

VERSION = "2026-12-01-04"

REQUIRED_AUDIT_COLUMNS = {
    "source_file",
    "race_number",
    "manual_audit_status",
    "note",
}


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)

        if not reader.fieldnames:
            raise ValueError(f"CSVヘッダーがありません: {path}")

        return reader.fieldnames, list(reader)


def main():
    print("================================")
    print("JRAレース情報・品質検証")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(f"入力ファイルがありません: {INPUT_FILE}")

    input_columns, rows = read_csv(INPUT_FILE)

    required_input = {
        "race_number",
        "distance",
        "course_type",
        "turf_going",
        "dirt_going",
    }

    missing_input = required_input - set(input_columns)

    if missing_input:
        raise ValueError(
            f"レースデータの必須列がありません: {sorted(missing_input)}"
        )

    # 障害レースを除外
    target_rows = [
        r for r in rows
        if r.get("course_type", "").strip() != "障害"
    ]

    excluded_rows = [
        r for r in rows
        if r.get("course_type", "").strip() == "障害"
    ]

    errors = []
    warnings = []

    race_numbers = {
        r.get("race_number", "").strip()
        for r in target_rows
        if r.get("race_number", "").strip()
    }

    # 基本項目の検査
    for row in target_rows:
        race = row.get("race_number", "").strip()
        distance = row.get("distance", "").strip()
        course = row.get("course_type", "").strip()
        turf = row.get("turf_going", "").strip()
        dirt = row.get("dirt_going", "").strip()

        if not race:
            errors.append("レース番号が未取得")
            continue

        if not distance:
            errors.append(f"{race}R: 距離が未取得")
        else:
            try:
                value = int(distance)
                if value < 800 or value > 5000:
                    errors.append(f"{race}R: 距離が範囲外")
            except ValueError:
                errors.append(f"{race}R: 距離が数値ではない")

        if course not in ["芝", "ダート"]:
            errors.append(f"{race}R: コース種別が不正")

        if course == "芝" and turf not in ["良", "稍重", "重", "不良"]:
            errors.append(f"{race}R: 芝馬場状態が未取得または不正")

        if course == "ダート" and dirt not in ["良", "稍重", "重", "不良"]:
            errors.append(f"{race}R: ダート馬場状態が未取得または不正")

    # 手動照合記録
    verified = set()

    if AUDIT_FILE.exists():
        audit_columns, audit_rows = read_csv(AUDIT_FILE)

        missing_columns = REQUIRED_AUDIT_COLUMNS - set(audit_columns)

        if missing_columns:
            errors.append(
                f"手動照合CSVの列が不足: {sorted(missing_columns)}"
            )
        else:
            for row in audit_rows:
                race = row.get("race_number", "").strip()
                status = row.get("manual_audit_status", "").strip().lower()
                source = row.get("source_file", "").strip()

                if not race:
                    warnings.append("手動照合CSVにレース番号が空の行があります")
                    continue

                if race not in race_numbers:
                    warnings.append(
                        f"手動照合CSVに対象外のレース番号があります: {race}R"
                    )
                    continue

                if status == "verified":
                    verified.add(race)

    else:
        warnings.append("手動照合ファイルがありません")

    unaudited = race_numbers - verified

    # 結果表示
    print(f"全レース数: {len(rows)}")
    print(f"分析対象レース数: {len(target_rows)}")
    print(f"障害レース除外数: {len(excluded_rows)}")
    print(f"エラー数: {len(errors)}")
    print(f"警告数: {len(warnings)}")

    print("--------------------------------")
    print("【手動照合状況・障害レース除外後】")
    print(f"照合済み: {len(verified)} / {len(race_numbers)}")

    if unaudited:
        print(
            "未照合レース:",
            ", ".join(
                f"{race}R"
                for race in sorted(unaudited, key=int)
            )
        )
    else:
        print("未照合レース: なし")

    for message in errors:
        print("ERROR:", message)

    for message in warnings:
        print("WARNING:", message)

    print("--------------------------------")

    if errors:
        print("判定: 要修正")
    elif warnings:
        print("判定: 警告あり")
    else:
        print("判定: 基本項目の形式チェック合格")

    print("※ 障害レースは分析対象外")
    print("※ 学習データへの追加はまだ行っていません")


if __name__ == "__main__":
    main()
