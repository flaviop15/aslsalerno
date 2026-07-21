import random

# Age bounds across which the no-show rate is interpolated.
MIN_AGE = 18
MAX_AGE = 95

# No-show is inversely proportional to age: highest for the youngest patients
# (MIN_AGE) and lowest for the oldest (MAX_AGE).
MAX_NO_SHOW = 60.0  # percentage at MIN_AGE
MIN_NO_SHOW = 5.0  # percentage at MAX_AGE

# Random spread (in percentage points) applied on top of the linear base rate.
JITTER = 8.0


def compute_no_show(age: int, seed: int | None = None) -> float:
    """Return a no-show probability (as a percentage) for a patient.

    The rate is inversely proportional to age: it peaks at ``MAX_NO_SHOW`` for
    patients aged ``MIN_AGE`` (18) and bottoms out at ``MIN_NO_SHOW`` for those
    aged ``MAX_AGE`` (95), interpolated linearly in between. A random jitter is
    added so the values are not perfectly linear.

    Passing ``seed`` (e.g. a patient id) makes the result stable across calls
    for the same patient while still varying between patients.
    """
    clamped = max(MIN_AGE, min(MAX_AGE, age))
    # 0.0 at MIN_AGE, 1.0 at MAX_AGE.
    ratio = (clamped - MIN_AGE) / (MAX_AGE - MIN_AGE)
    base = MAX_NO_SHOW - ratio * (MAX_NO_SHOW - MIN_NO_SHOW)

    rng = random.Random(seed) if seed is not None else random
    value = base + rng.uniform(-JITTER, JITTER)

    return round(max(0.0, min(100.0, value)), 1)
