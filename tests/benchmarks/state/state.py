class Counter:
    def __init__(self):
        self.n=0
    def inc(self):
        self.n+=1
        return self.n
    def reset(self):
        self.n=0
