from datetime import datetime
from util.abdatetime import get_ab_year, calculate_datetime_of_ab_year


class AbDatetime:

    def __init__(self, real_date: datetime):
        self.real_datetime = real_date
        self.year = get_ab_year(real_date)
        calculated = calculate_datetime_of_ab_year(real_date)
        self.month = calculated.month
        self.day = calculated.day
        self.hour = calculated.hour
        self.minute = calculated.minute
        self.second = calculated.second

    def __str__(self):
        return f"AbDatetime(year='{self.year}', month='{self.month}', day='{self.day}', hour='{self.hour}')"
