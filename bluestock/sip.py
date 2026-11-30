def monthly_rate(annual: float) -> float:
    return (1 + annual) ** (1 / 12) - 1

def future_value(c, annual, years, step_up=0.0, v0=0.0):
    """Monthly SIP c at the start of each month; raised by `step_up` each year."""
    i, total = monthly_rate(annual), v0 * (1 + monthly_rate(annual)) ** (12 * years)
    for y in range(years):
        total += c * (1 + step_up) ** y * ((1 + i) ** 12 - 1) / i * (1 + i) * (1 + i) ** (12 * (years - 1 - y))
    return total

def required_sip(goal, annual, years, step_up=0.0, v0=0.0):
    """FV is linear in c, so the answer is exact."""
    rest = goal - v0 * (1 + monthly_rate(annual)) ** (12 * years)
    return max(rest, 0.0) / future_value(1.0, annual, years, step_up)
