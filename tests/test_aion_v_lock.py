"""An Aion V reports its front locks only; a centrally locked car must not read Unknown."""
import pytest

from custom_components.gac_connect import capabilities, car_alerts, command_tracking, lock_state
from custom_components.gac_connect.api import decode_status


def _status(locks, *, alarm=1, open_door=None):
    return decode_status({
        "doorAccessors": [{"door": n, "lock": code, "openMode": 1 if n == open_door else 0}
                          for n, code in enumerate(locks, start=1)],
        "antiTheftAccessors": [{"enable": alarm}],
        "hatchAccessors": [{"hatch": 3, "openMode": 0, "openModeFlag": 0}],
    })


@pytest.mark.parametrize("model, locks, options, expected", [
    ("AION V", [0, 0, -1, -1], {}, True),
    ("Aion V Premium", [0, 0, -1, -1], {}, True),
    ("AION V", [0, 0, 0, 0], {"alarm": 0}, True),
    ("AION V", [1, 1, -1, -1], {"alarm": 0}, False),
    ("AION V", [0, 0, -1, 1], {}, False),
    ("AION V", [0, 0, -1, -1], {"alarm": 0}, None),
    ("AION V", [0, 0, -1, -1], {"open_door": 4}, None),
    ("AION V", [0, -1, -1, -1], {}, None),
    ("AION VX", [0, 0, -1, -1], {}, None),
    (None, [0, 0, -1, -1], {}, None),
])
def test_aion_v_lock(model, locks, options, expected):
    status = _status(locks, **options)
    assert lock_state.doors_locked(status, model) is expected
    assert lock_state.car_locked(status, model) is expected


def test_no_status_is_unknown():
    assert lock_state.doors_locked(None, "AION V") is None


@pytest.mark.parametrize("module", [capabilities, car_alerts, command_tracking])
def test_everything_reads_the_lock_the_same_way(module):
    assert module.doors_locked is lock_state.doors_locked
