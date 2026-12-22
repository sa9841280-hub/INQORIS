def trace(fn):
    def inner(*args, **kwargs):
        return fn(*args, **kwargs)
    return inner


@trace
def compute(value):
    return value * 2


def run():
    return compute(3)
