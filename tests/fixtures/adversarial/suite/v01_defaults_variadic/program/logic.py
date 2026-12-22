def collect(first, second=2, *rest, flag=False, **extra):
    return first + second


def run():
    return collect(1, 2, 3, flag=True, tag="x")
