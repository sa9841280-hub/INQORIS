from ops import blend as mix


def apply(value):
    left = value
    right = value + 1
    return mix(right, left)
