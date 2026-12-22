try:
    import absent_optional as optional
except ImportError:
    optional = None


def load(name):
    return __import__(name)
