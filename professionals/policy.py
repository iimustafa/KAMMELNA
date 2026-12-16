"""Who may see or do what. Views and media endpoints call these; templates never decide access on their own.

- Any playing account (player, organizer, provider) can add professional profiles. Scouts and stadium owners can't:
  their accounts are for scouting and managing stadiums.
- A profile is public only when its owner published it and is 18 or older by their date of birth. Minors can still
  train in the academies privately: guardian consent isn't built, so nothing of theirs is published or hireable.
- Portfolio photos, recordings and assessment results are private unless their owner published each one.
"""
from scouting.policy import is_adult


def can_have_profile(user):
    """Players and service providers can be crew. Scouts, stadium owners and tournament organizers have their own areas."""
    return user.is_authenticated and not user.is_scout and not user.is_stadium_owner and not user.is_organizer


def can_book_crew(user):
    """Anyone with a playing or organizing account can ask crew for a match or a tournament."""
    return user.is_authenticated and not user.is_scout and not user.is_stadium_owner


def can_train(user):
    return can_have_profile(user)


def is_public(profile):
    return profile.is_published and profile.user.is_active and is_adult(profile.user)


def can_publish(user):
    return is_adult(user)


def owns(user, obj_user_id):
    return user.is_authenticated and user.pk == obj_user_id


def can_see_profile(user, profile):
    return is_public(profile) or owns(user, profile.user_id) or (user.is_authenticated and user.is_staff)


def photo_visible(item):
    if item.is_archived or item.is_hidden_by_staff or not item.is_public:
        return False
    if item.album_id and (item.album.is_archived or not item.album.is_public):
        return False
    return is_public(item.profile)


def can_see_photo(user, item, size):
    if owns(user, item.profile.user_id) or (user.is_authenticated and user.is_staff):
        return True
    return size != "original" and photo_visible(item)


def recording_visible(recording):
    if not recording.is_published:
        return False
    profile = recording.user.pro_profiles.filter(kind="commentator").first()
    return bool(profile and is_public(profile))


def can_hear(user, recording):
    return owns(user, recording.user_id) or (user.is_authenticated and user.is_staff) or recording_visible(recording)


def can_hire(user, profile):
    return can_book_crew(user) and user.pk != profile.user_id and is_public(profile)


def can_view_request(user, item):
    return user.is_authenticated and (user.pk in (item.requester_id, item.profile.user_id) or user.is_staff)
