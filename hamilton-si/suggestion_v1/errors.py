class SuggestionV1Error(Exception):
    """Base error for suggestion_v1."""


class NotFoundError(SuggestionV1Error):
    pass


class ConflictError(SuggestionV1Error):
    pass
