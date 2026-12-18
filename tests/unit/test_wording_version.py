"""T026: the wording version follows the policy start date (clause A2), not the date of loss."""
from datetime import date

import pytest

from lanesure.calc.wording import wording_for


@pytest.mark.parametrize(
    "start,expected",
    [
        (date(2025, 4, 1), "v3"),
        (date(2026, 9, 30), "v3"),
        (date(2026, 10, 1), "v4"),   # v4 starts on 1 October
        (date(2026, 12, 14), "v4"),
        (date(2026, 12, 15), "v5"),  # v5 starts on 15 December
        (date(2027, 3, 1), "v5"),
    ],
)
def test_start_date_decides_the_version(start, expected):
    assert wording_for(start) == expected


def test_before_the_first_wording_in_the_data_room_is_unknown():
    assert wording_for(date(2025, 3, 31)) is None  # the earlier wording is not part of LaneSure's data here


def test_loss_date_is_not_an_input():
    import inspect

    assert list(inspect.signature(wording_for).parameters) == ["policy_start_date"]
