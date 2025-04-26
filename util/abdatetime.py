from datetime import datetime, timedelta

base_real_year = 2020
base_ab_year = 1082


def calculate_datetime_of_ab_year(real_date) -> datetime:
    start_of_year = datetime(real_date.year, 1, 1)
    end_of_year = datetime(real_date.year, 12, 31, 23, 59, 59)
    # beginning of this AB year in real date (either start of January or Start of July)
    relevant_start = datetime(real_date.year, 1, 1) if real_date.month <= 6 else datetime(real_date.year, 7, 1)
    # end of this AB year in real date (either end of June or end of December)
    relevant_end = datetime(real_date.year, 6, 30, 23, 59, 59) if real_date.month <= 6 else \
        datetime(real_date.year, 12, 31, 23, 59, 59)

    relevant_elapsed = (real_date - relevant_start).total_seconds()
    relevant_total = (relevant_end - relevant_start).total_seconds()
    percentage_elapsed = relevant_elapsed / relevant_total
    elapsed_at_end_of_year = (end_of_year - start_of_year).total_seconds()
    ab_year_elapsed = percentage_elapsed * elapsed_at_end_of_year

    return start_of_year + timedelta(seconds=ab_year_elapsed)


def get_ab_year(real_date: datetime) -> int:
    if not is_real_year_in_ab_range(real_date.year):
        raise ValueError('Real year is too early for AB year calculation.')
    time_multiplier = 2
    return (real_date.year - base_real_year) * time_multiplier + base_ab_year + (1 if real_date.month > 6 else 0)


def is_real_year_in_ab_range(real_year: int) -> bool:
    return real_year > (base_real_year - base_ab_year)
