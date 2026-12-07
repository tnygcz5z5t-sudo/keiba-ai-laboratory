
from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")
OUTPUT_FILE = Path("data/race_results/race_lap_features.csv")

VERSION = "2026-12-07-02"


def parse_laps(value):
    if not value:
        return []

    try:
        laps = [float(x.strip()) for x in value.split("-")]
    except (ValueError, TypeError):
        return []

    if any(lap <= 0 for lap in laps):
        return []

    return laps


def format_value(value):
    if value is None:
        return ""

    return f"{value:.1f}"


def calculate_features(row):
    result = {
        "first_3f": "",
        "last_3f": "",
        "first_4f": "",
        "last_4f": "",
        "early_late_diff": "",
        "fastest_200m": "",
        "slowest_200m": "",
        "fastest_600m": "",
        "fastest_600m_start_lap": "",
        "fastest_600m_start_distance": "",
        "first_600m": "",
        "final_600m": "",
        "final_600m_vs_fastest_600m": "",
        "faster_transition_count": "",
        "lap_changes": "",
        "feature_status": ""
    }

    # 障害レースは対象外
    if row.get("course_type") == "障害":
        result["feature_status"] = "分析対象外"
        return result

    laps = parse_laps(row.get("laps", ""))

    if not laps:
        result["feature_status"] = "ラップ未取得"
        return result

    # 距離・ラップ数の確認
    try:
        distance = int(row.get("distance", ""))
        expected_laps = int(row.get("expected_laps", ""))
    except (ValueError, TypeError):
        result["feature_status"] = "距離情報不足"
        return result

    if distance <= 0 or distance % 200 != 0:
        result["feature_status"] = "距離不正"
        return result

    if len(laps) != expected_laps:
        result["feature_status"] = "ラップ数不一致"
        return result

    if distance != len(laps) * 200:
        result["feature_status"] = "距離とラップ数不一致"
        return result

    # 元データの品質検査結果を確認
    if row.get("lap_count_check") != "一致":
        result["feature_status"] = "ラップ数検証未合格"
        return result

    if row.get("time_check") != "一致":
        result["feature_status"] = "勝ちタイム検証未合格"
        return result

    if row.get("quality") != "確認済み候補":
        result["feature_status"] = "品質確認待ち"
        return result

    n = len(laps)

    # 前半3F・後半3F
    if n >= 6:
        first_3f = sum(laps[:3])
        last_3f = sum(laps[-3:])

        result["first_3f"] = format_value(first_3f)
        result["last_3f"] = format_value(last_3f)

        # 正の値なら後半の方が遅い
        result["early_late_diff"] = format_value(
            last_3f - first_3f
        )

    # 前半4F・後半4F
    if n >= 8:
        result["first_4f"] = format_value(
            sum(laps[:4])
        )

        result["last_4f"] = format_value(
            sum(laps[-4:])
        )

    # 200m区間の最速・最低速
    result["fastest_200m"] = format_value(min(laps))
    result["slowest_200m"] = format_value(max(laps))

    # 連続600m区間
    if n >= 3:
        rolling_600 = []

        for i in range(n - 2):
            total = sum(laps[i:i + 3])
            rolling_600.append(total)

        fastest_600 = min(rolling_600)
        fastest_index = rolling_600.index(fastest_600)

        result["fastest_600m"] = format_value(
            fastest_600
        )

        # ラップ番号は1始まり
        result["fastest_600m_start_lap"] = (
            fastest_index + 1
        )

        # スタートからの距離
        result["fastest_600m_start_distance"] = (
            fastest_index * 200
        )

        first_600 = sum(laps[:3])
        final_600 = sum(laps[-3:])

        result["first_600m"] = format_value(
            first_600
        )

        result["final_600m"] = format_value(
            final_600
        )

        result["final_600m_vs_fastest_600m"] = (
            format_value(final_600 - fastest_600)
        )

    # 隣り合う200mラップの変化
    changes = []

    for i in range(len(laps) - 1):
        changes.append(
            round(laps[i + 1] - laps[i], 1)
        )

    result["lap_changes"] = ";".join(
        f"{change:+.1f}" for change in changes
    )

    # 次の区間が速くなった回数
    result["faster_transition_count"] = sum(
        1 for change in changes if change < 0
    )

    result["feature_status"] = "作成成功"

    return result


def main():
    print("================================")
    print("JRAレースラップ特徴量作成")
    print(f"VERSION: {VERSION}")
    print("================================")

    if not INPUT_FILE.exists():
        raise FileNotFoundError(
            f"入力ファイルがありません: {INPUT_FILE}"
        )

    with INPUT_FILE.open(
        encoding="utf-8-sig",
        newline=""
    ) as f:
        reader = csv.DictReader(f)

        if not reader.fieldnames:
            raise ValueError(
                "入力CSVにヘッダーがありません"
            )

        required_columns = [
            "race_number",
            "distance",
            "course_type",
            "expected_laps",
            "laps",
            "lap_count_check",
            "time_check",
            "quality"
        ]

        missing = [
            column for column in required_columns
            if column not in reader.fieldnames
        ]

        if missing:
            raise ValueError(
                f"必要な列がありません: {missing}"
            )

        rows = list(reader)

    output_rows = []

    success_count = 0
    excluded_count = 0
    error_count = 0

    for row in rows:
        features = calculate_features(row)

        output = {
            "source_file": row.get("source_file", ""),
            "race_number": row.get("race_number", ""),
            "distance": row.get("distance", ""),
            "course_type": row.get("course_type", ""),
            "turf_going": row.get("turf_going", ""),
            "dirt_going": row.get("dirt_going", ""),
            "winner_time": row.get("winner_time", ""),
            "lap_count": row.get("lap_count", ""),
            "laps": row.get("laps", ""),
            **features
        }

        output_rows.append(output)

        status = features["feature_status"]

        if status == "作成成功":
            success_count += 1
        elif status == "分析対象外":
            excluded_count += 1
        else:
            error_count += 1

        print(
            f"{row.get('race_number')}R "
            f"特徴量作成: {status}"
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
        "laps",
        "first_3f",
        "last_3f",
        "first_4f",
        "last_4f",
        "early_late_diff",
        "fastest_200m",
        "slowest_200m",
        "fastest_600m",
        "fastest_600m_start_lap",
        "fastest_600m_start_distance",
        "first_600m",
        "final_600m",
        "final_600m_vs_fastest_600m",
        "faster_transition_count",
        "lap_changes",
        "feature_status"
    ]

    OUTPUT_FILE.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_FILE.open(
        "w",
        encoding="utf-8-sig",
        newline=""
    ) as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fields
        )

        writer.writeheader()
        writer.writerows(output_rows)

    print("--------------------------------")
    print(f"全レース数: {len(rows)}")
    print(f"特徴量作成成功: {success_count}")
    print(f"分析対象外: {excluded_count}")
    print(f"要確認・エラー: {error_count}")
    print(f"保存先: {OUTPUT_FILE}")
    print("================================")


if __name__ == "__main__":
    main()
