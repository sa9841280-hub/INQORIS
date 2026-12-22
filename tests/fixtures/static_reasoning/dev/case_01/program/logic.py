def blend(left, right):
    return left + right


def apply(value):
    left = value
    right = value + 1
    return blend(right, left)
