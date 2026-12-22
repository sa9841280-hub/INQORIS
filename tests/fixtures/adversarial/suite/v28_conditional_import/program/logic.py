def run(flag):
    if flag:
        from alpha import build
    else:
        from beta import build
    return build(1)
