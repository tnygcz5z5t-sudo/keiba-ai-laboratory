
from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")
AUDIT_FILE = Path("data/manual_audit.csv")

VERSION = "2026-12-01-02"


def read_csv(path):
    with path.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:
        return list(csv.DictReader(f))


def main():
    print("================================")
    print("JRAレース情報・品質検証")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"入力ファイルがありません: {INPUT_FILE}"
        )

    rows = read_csv(INPUT_FILE)

    errors = []
    warnings = []

    race_numbers = set()

    for row in rows:
        race = row["race_number"]
        distance = row["distance"]
        course = row["course_type"]
        turf = row["turf_going"]
        dirt = row["dirt_going"]

        race_numbers.add(race)

        if not distance:
            errors.append(f"{race}R: 距離が未取得")

        if course not in ["芝", "ダート", "障害"]:
            errors.append(f"{race}R: コース種別が不正")

        if course == "芝" and not turf:
            errors.append(f"{race}R: 芝馬場状態が未取得")

        if course == "ダート" and not dirt:
            errors.append(f"{race}R: ダート馬場状態が未取得")

        if course == "芝" and dirt:
            warnings.append(
                f"{race}R: 芝レースにダート馬場情報あり"
            )

        if course == "ダート" and turf:
            warnings.append(
                f"{race}R: ダートレースに芝馬場情報あり"
            )

        if course == "障害" and (not turf or not dirt):
            warnings.append(
                f"{race}R: 障害レースの馬場情報を要確認"
            )

        if distance:
            try:
                value = int(distance)
                if value < 800 or value > 5000:
                    errors.append(
                        f"{race}R: 距離が範囲外"
                    )
            except ValueError:
                errors.append(
                    f"{race}R: 距離が数値ではない"
                )

        if turf and turf not in ["良", "稍重", "重", "不良"]:
            errors.append(
                f"{race}R: 芝馬場状態が不正"
            )

        if dirt and dirt not in ["良", "稍重", "重", "不良"]:
            errors.append(
                f"{race}R: ダート馬場状態が不正"
            )

    # 手動照合記録の確認
    audit_rows = []

    if AUDIT_FILE.exists():
        audit_rows = read_csv(AUDIT_FILE)

        audited = set()
        duplicate_races = set()

        for row in audit_rows:
            race = row.get("race_number", "")
            status = row.get("manual_audit_status", "")

            if race in audited:
                duplicate_races.add(race)

            audited.add(race)

            if race not in race_numbers:
                warnings.append(
                    f"手動照合記録: {race}Rはレースデータに存在しない"
                )

            if status != "verified":
                warnings.append(
                    f"手動照合記録: {race}Rは未確認状態"
                )

        for race in sorted(duplicate_races):
            warnings.append(
                f"手動照合記録: {race}Rが重複登録"
            )

        verified = {
            row.get("race_number", "")
            for row in audit_rows
            if row.get("manual_audit_status") == "verified"
            and row.get("race_number", "") in race_numbers
        }

        unaudited = race_numbers - verified

    else:
        warnings.append(
            "手動照合ファイルがありません"
        )
        verified = set()
        unaudited = race_numbers

    print(f"検査レース数: {len(rows)}")
    print(f"エラー数: {len(errors)}")
    print(f"警告数: {len(warnings)}")

    print("--------------------------------")
    print("【手動照合状況】")
    print(f"照合済み: {len(verified)} / {len(rows)}")

    if unaudited:
        print(
            "未照合レース:",
            ", ".join(
                f"{race}R"
                for race in sorted(
                    unaudited,
                    key=lambda x: int(x)
                )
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
    else:
        print("判定: 基本項目の形式チェック合格")

    print("※ 手動照合状況と形式チェックは別々に評価")
    print("※ 学習データへの追加はまだ行っていません")


if __name__ == "__main__":
    main()
