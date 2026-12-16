"""A teacher's refusal of a profile preference in the assignment chat, applied right away (not after publication).

- "only_here": the preference stays in the profile; the chat stops offering it (graph state). A disputed
  preference is resumed.
- "stop_future": suspended with REVOKED_REASON, so no other draft gets it from now on.
- "unclear": the scope of the refusal is not clear: the preference is suspended as disputed until the teacher
  answers the clarifying question in this chat.
- "resume": a disputed preference is applied again.
"""

import contextlib
from datetime import datetime
from typing import Literal

from skillproof_agents.application.graphs.profile.store import ProfileStore
from skillproof_agents.application.interfaces.locks import ProfileLock
from skillproof_agents.domain.profile import DISPUTED_REASON, REVOKED_REASON, Preference, PreferenceState

Decision = Literal["only_here", "stop_future", "unclear", "resume"]


def _apply(preference: Preference, decision: Decision) -> bool:
    if preference.state is PreferenceState.DELETED:
        return False
    if decision == "stop_future":
        if preference.state is PreferenceState.SUSPENDED and not preference.is_disputed:
            return False
        preference.state, preference.state_reason = PreferenceState.SUSPENDED, REVOKED_REASON
        return True
    if decision == "unclear":
        if preference.state is PreferenceState.SUSPENDED:
            return False
        preference.state, preference.state_reason = PreferenceState.SUSPENDED, DISPUTED_REASON
        return True
    return preference.resume()


async def apply_chat_feedback(
    profile: ProfileStore,
    lock: ProfileLock | None,
    teacher_id: str,
    decisions: dict[str, Decision],
    now: datetime,
) -> list[Preference]:
    """Applies the decisions under the teacher lock; the version bump makes a parallel profile update re-read."""
    changed: list[Preference] = []
    async with lock.hold(teacher_id) if lock is not None else contextlib.nullcontext():
        for preference_id, decision in decisions.items():
            preference = await profile.get(teacher_id, preference_id)
            if preference is None or not _apply(preference, decision):
                continue
            preference.version += 1
            preference.updated_at = now
            changed.append(preference)
        await profile.put_many(changed)
    return changed
