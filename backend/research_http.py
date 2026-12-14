"""Load the research HTTP transport only when a provider call needs it."""


def get(*args, **kwargs):
    import requests
    return requests.get(*args, **kwargs)


def post(*args, **kwargs):
    import requests
    return requests.post(*args, **kwargs)


def __getattr__(name):
    if name in ("HTTPError", "RequestException"):
        import requests
        return getattr(requests, name)
    raise AttributeError(name)
