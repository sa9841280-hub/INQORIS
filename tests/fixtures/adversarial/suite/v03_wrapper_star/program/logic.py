def target(value):
    return value + 1


def wrapper(*args, **kwargs):
    return target(*args, **kwargs)


def run():
    return wrapper(1)
