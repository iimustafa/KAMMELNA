from django.contrib.auth.backends import ModelBackend

from .models import User, normalize_phone


class PhoneOrEmailBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        identifier = username.strip()
        if "@" in identifier:
            users = User.objects.filter(email__iexact=identifier)
        else:
            users = User.objects.filter(phone=normalize_phone(identifier)) | User.objects.filter(username=identifier)
        user = users.first()
        if user is None:
            User().set_password(password)
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
