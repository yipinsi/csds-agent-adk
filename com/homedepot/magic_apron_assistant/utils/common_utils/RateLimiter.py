from slowapi import Limiter

limiter = Limiter(key_func=lambda: "global_limit", default_limits=["2/second"])
