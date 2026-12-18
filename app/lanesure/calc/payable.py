"""Backward-compatible import path: the calculator lives in payout.py, depreciation.py and addons.py."""
from .addons import consumables_paid, nil_dep_applies  # noqa: F401
from .depreciation import PLASTIC_LIKE, completed_months, metal_band, metal_rate, part_rate  # noqa: F401
from .payout import Line, Payable, check_wording_version, compute, rupees  # noqa: F401
