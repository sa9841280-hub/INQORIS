def configure(host, port=80, *, mode, retries=3):
    return host + str(port) + mode + str(retries)


def run():
    return configure("h", mode="fast")
