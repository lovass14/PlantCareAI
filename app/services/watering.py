from datetime import date, timedelta


def next_watering(last_watered: date, interval_days: int) -> date:
    try:
        return last_watered + timedelta(days=interval_days)
    except OverflowError as error:
        raise ValueError("Дата следующего полива вне диапазона") from error
