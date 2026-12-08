class RenderError(Exception):
    """The map and the template do not fit. `code` says why. `detail` is a block id and a fixed tag
    such as `b12: placeholder_not_found`. Neither ever contains document text."""

    def __init__(self, code: str, detail: str | None = None) -> None:
        super().__init__(f"{code} [{detail}]" if detail else code)
        self.code = code
        self.detail = detail
