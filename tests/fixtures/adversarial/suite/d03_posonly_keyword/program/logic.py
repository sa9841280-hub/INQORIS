def clamp(value, /, limit):
    return min(value, limit)


def run(value):
    return clamp(value=value, limit=1)
