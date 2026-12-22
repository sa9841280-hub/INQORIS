def clamp(value, /, limit):
    return min(value, limit)


def run(value):
    return clamp(value, limit=1)
