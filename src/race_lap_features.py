
from pathlib import Path
import csv

INPUT_FILE = Path("data/race_results/race_level_data.csv")
OUTPUT_FILE = Path("data/race_results/race_lap_features.csv")

VERSION = "2026-12-07-01"


def parse_laps(value):
    if not value:
        return []

    try:
        return [float(x) for x in value.split("-")]
    except ValueError:
        return []


def fmt(value):
    if value is None:
        return ""
    return f"{value:.1f}"


def calculate_features(row):
    laps = parse_laps(row.get("laps", ""))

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

    # 障害レースは分析対象外
    if row.get("course_type") == "障害":
        result["feature_status"] = "分析対象外"
        return result

    if not laps:
        result["feature_status"] = "ラップ未取得"
        return result

    try:
        distance = int(row["distance"])
        expected_laps = int(row["expected_laps"])
    except (ValueError, TypeError, KeyError):
        result["feature_status"] = "距離情報不足"
        return result

    # 基本的な品質確認
    if len(laps) != expected_laps:
        result["feature_status"] = "ラップ数不一致"
        return result

    if distance != len(laps) * 200:
        result["feature_status"] = "距離とラップ数不一致"
        return result

    if any(lap <= 0 for lap in laps):
        result["feature_status"] = "不正なラップ"
        return result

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

    # 前半・後半3F
    if n >= 6:
        first_3f = sum(laps[:3])
        last_3f = sum(laps[-3:])

        result["first_3f"] = fmt(first_3f)
        result["last_3f"] = fmt(last_3f)

        # プラスなら後半の方が遅い
        result["early_late_diff"] = fmt(
            last_3f - first_3f
        )

    # 前半・後半4F
    if n >= 8:
        result["first_4f"] = fmt(sum(laps[:4]))
        result["last_4f"] = fmt(sum(laps[-4:]))

    # 200mごとの最速・最低速
    result["fastest_200m"] = fmt(min(laps))
    result["slowest_200m"] = fmt(max(laps))

    # 連続600mの最速区間
    if n >= 3:
        rolling_600 = [
            sum(laps[i:i + 3])
            for i in range(n - 2)
        ]

        fastest_600 = min(rolling_600)
        fastest_index = rolling_600.index(fastest_600)

        result["fastest_600m"] = fmt(fastest_600)

        # 1始まりのラップ番号
        result["fastest_600m_start_lap"] = (
            fastest_index + 1
        )

        # スタートから何m地点で始まるか
        result["fastest_600m_start_distance"] = (
            fastest_index * 200
        )

        first_600 = sum(laps[:3])
        final_600 = sum(laps[-3:])

        result["first_600m"] = fmt(first_600)
        result["final_600m"] = fmt(final_600)

        result["final_600m_vs_fastest_600m"] = fmt(
            final_600 - fastest_600
        )

    # 区間変化
    changes = [
        round(laps[i + 1] - laps[i], 1)
        for i in range(n - 1)
    ]

    result["lap_changes"] = ";".join(
        f"{change:+.1f}" for change in changes
    )

    # 次の200mが速くなった回数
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
            raise ValueError("入力CSVにヘッダーがありません")

        rows = list(reader)

    output_rows = []
    success_count = 0
    excluded_count = 0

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

        if features["feature_status"] == "作成成功":
            success_count += 1
        elif features["feature_status"] == "分析対象外":
            excluded_count += 1

        print(
            f"{row.get('race_number')}R "
            f"特徴量: {features['feature_status']}"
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
    print(f"保存先: {OUTPUT_FILE}")
    print("================================")


if __name__ == "__main__":
    main()
