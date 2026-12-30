"""Small helpers shared by every route."""
import html


class HttpError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def esc(value):
    return html.escape(str(value), quote=True)


def need_int(data, key, low=1, high=1_000_000):
    value = data.get(key)
    if type(value) is not int or not low <= value <= high:
        raise HttpError(400, f"{key} must be a whole number from {low} to {high}")
    return value
