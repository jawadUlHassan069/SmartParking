"""
SmartPark - Numerical Analysis engine (Module 4)

Pure Python, no web or database code. Time is in minutes, occupancy in spaces.
Each function maps to a lab in the NA manual:
  interpolate        -> Lab 7  (Lagrange, first order)
  rate_of_change     -> Lab 8  (first difference)
  find_peaks         -> Lab 8  (sign change of the rate)
  trapezoidal        -> Lab 10 (trapezoidal rule, unequal segments)
  bisection          -> Lab 4  (bisection method)
  time_to_capacity   -> Lab 4  (bisection applied to forecast(t) - capacity)
"""


def interpolate(t0, y0, t1, y1, t):
    """Estimate occupancy at time t between two readings (Lagrange, n = 1)."""
    if t0 == t1:
        raise ValueError("t0 and t1 must be different times")
    if t0 > t1:  # allow readings in either order
        t0, y0, t1, y1 = t1, y1, t0, y0
    if not (t0 <= t <= t1):
        raise ValueError("t is outside [t0, t1]: that would be extrapolation")
    return y0 * (t - t1) / (t0 - t1) + y1 * (t - t0) / (t1 - t0)


def rate_of_change(t0, y0, t1, y1):
    """Spaces per minute. Positive = filling, negative = emptying."""
    if t0 == t1:
        raise ValueError("t0 and t1 must be different times")
    return (y1 - y0) / (t1 - t0)


def rates(times, values):
    """Rate for every consecutive pair of readings."""
    return [
        rate_of_change(times[i], values[i], times[i + 1], values[i + 1])
        for i in range(len(times) - 1)
    ]


def find_peaks(times, values):
    """
    Times where occupancy stops rising and starts falling
    (rate goes from positive to negative). A negative -> positive change is a
    low point, not a peak.
    """
    r = rates(times, values)
    peaks = []
    for i in range(len(r) - 1):
        if r[i] > 0 and r[i + 1] < 0:
            peaks.append(times[i + 1])  # reading between the two rates
    return peaks


def trapezoidal(times, values, max_gap=None):
    """
    Area under the occupancy curve = accumulated utilization (space-minutes).
    Works with unequal spacing. If max_gap is given (minutes), any gap larger
    than that (e.g. overnight) is skipped instead of integrated.
    """
    if len(times) != len(values):
        raise ValueError("times and values must be the same length")
    total = 0.0
    for i in range(len(times) - 1):
        h = times[i + 1] - times[i]
        if h < 0:
            raise ValueError("times must be in increasing order")
        if max_gap is not None and h > max_gap:
            continue
        total += h * (values[i] + values[i + 1]) / 2
    return total


def bisection(f, a, b, tol=1e-4, max_iter=100):
    """
    Root of f in [a, b]. Needs f(a) and f(b) to have opposite signs (IVT).
    Raises ValueError if they don't.
    """
    fa, fb = f(a), f(b)
    if fa == 0:
        return a
    if fb == 0:
        return b
    if fa * fb > 0:
        raise ValueError("f(a) and f(b) have the same sign: no root guaranteed")
    for _ in range(max_iter):
        c = (a + b) / 2
        fc = f(c)
        if fc == 0 or (b - a) / 2 < tol:
            return c
        if fa * fc < 0:
            b, fb = c, fc
        else:
            a, fa = c, fc
    return (a + b) / 2


def time_to_capacity(forecast, capacity, t_start, t_end, tol=1e-4):
    """
    Time when forecast(t) reaches capacity, found by solving
    forecast(t) - capacity = 0. Returns None if it never reaches capacity in
    [t_start, t_end] (no sign change).
    """
    g = lambda t: forecast(t) - capacity
    if g(t_start) * g(t_end) > 0:
        return None
    return bisection(g, t_start, t_end, tol)