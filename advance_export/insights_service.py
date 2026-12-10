import sqlite3
from datetime import datetime, timedelta


PERIOD_DAYS = {
    "1 Week": 7,
    "2 Weeks": 14,
    "1 Month": 30,
    "2 Months": 60,
    "3 Months": 90,
}

GROUP_DAYS = {
    "1 Week": 1,   # Raw measurements; no averaging
    "2 Weeks": 2,
    "1 Month": 5,
    "2 Months": 10,
    "3 Months": 15,
}


def fetch_blood_pressure_records(db_path, period, now=None):
    """Fetch records in the selected rolling calendar-day period."""

    if period not in PERIOD_DAYS:
        raise ValueError(f"Unsupported report period: {period}")

    now = now or datetime.now()
    start = (now - timedelta(days=PERIOD_DAYS[period] - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    end = now

    query = """
        SELECT timestamp, systolic, diastolic
        FROM health_records
        WHERE timestamp >= ? AND timestamp <= ?
        ORDER BY timestamp ASC
    """

    with sqlite3.connect(db_path) as connection:
        rows = connection.execute(
            query,
            (
                start.strftime("%Y-%m-%d %H:%M:%S"),
                end.strftime("%Y-%m-%d %H:%M:%S"),
            ),
        ).fetchall()

    records = []

    for timestamp, systolic, diastolic in rows:
        try:
            measured_at = datetime.strptime(
                timestamp, "%Y-%m-%d %H:%M:%S"
            )
            systolic = float(systolic)
            diastolic = float(diastolic)
        except (TypeError, ValueError):
            # Skip malformed records rather than breaking the report.
            continue

        records.append({
            "timestamp": measured_at,
            "systolic": systolic,
            "diastolic": diastolic,
        })

    return records, start, end



def aggregate_blood_pressure(records, period, start):
    """
    Keep raw readings for one week.

    For other periods:
    Stage 1: Calculate daily systolic and diastolic averages.
    Stage 2: Calculate averages of consecutive daily averages.

    Empty groups are omitted.
    """

    if period not in GROUP_DAYS:
        raise ValueError(f"Unsupported report period: {period}")

    # 1 Week: Keep individual raw measurements.
    if period == "1 Week":
        return [
            {
                "timestamp": row["timestamp"],
                "systolic": row["systolic"],
                "diastolic": row["diastolic"],
                "count": 1,
            }
            for row in records
        ]

    group_days = GROUP_DAYS[period]

    # ------------------------------------------------
    # STAGE 1: Calculate daily averages
    # ------------------------------------------------

    daily_data = {}

    for row in records:
        day = row["timestamp"].date()

        if day not in daily_data:
            daily_data[day] = {
                "systolic": [],
                "diastolic": [],
                "count": 0,
            }

        daily_data[day]["systolic"].append(row["systolic"])
        daily_data[day]["diastolic"].append(row["diastolic"])
        daily_data[day]["count"] += 1

    daily_averages = {}

    for day, data in daily_data.items():

        daily_averages[day] = {
            "systolic": (
                sum(data["systolic"]) / len(data["systolic"])
                if data["systolic"] else None
            ),
            "diastolic": (
                sum(data["diastolic"]) / len(data["diastolic"])
                if data["diastolic"] else None
            ),
            "count": data["count"],
        }

    # ------------------------------------------------
    # STAGE 2: Average consecutive daily averages
    # ------------------------------------------------

    results = []

    total_days = PERIOD_DAYS[period]

    for group_offset in range(0, total_days, group_days):

        group_start = start + timedelta(days=group_offset)

        group_dates = [
            group_start.date() + timedelta(days=offset)
            for offset in range(group_days)
        ]

        group_data = [
            daily_averages[day]
            for day in group_dates
            if day in daily_averages
        ]

        if not group_data:
            continue

        systolic_values = [
            day["systolic"]
            for day in group_data
            if day["systolic"] is not None
        ]

        diastolic_values = [
            day["diastolic"]
            for day in group_data
            if day["diastolic"] is not None
        ]

        if not systolic_values or not diastolic_values:
            continue

        avg_sys = sum(systolic_values) / len(systolic_values)
        avg_dia = sum(diastolic_values) / len(diastolic_values)

        # Position the point at the group midpoint.
        group_midpoint = group_start + timedelta(
            days=group_days / 2
        )

        results.append({
            "timestamp": group_midpoint,
            "systolic": avg_sys,
            "diastolic": avg_dia,
            "count": sum(day["count"] for day in group_data),
        })

    return results
