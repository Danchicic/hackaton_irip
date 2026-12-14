import uuid


def new_id() -> uuid.UUID:
    """UUID v7: time-ordered primary keys."""
    return uuid.uuid7()
