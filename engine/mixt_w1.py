def wilder_average(values, weeks):
    seeded = values.copy()
    if len(seeded) < weeks:
        return seeded * float("nan")
    seeded.iloc[weeks - 1] = seeded.iloc[:weeks].mean()
    seeded.iloc[:weeks - 1] = float("nan")
    return seeded.ewm(alpha=1 / weeks, adjust=False).mean()
