from django.contrib.auth.backends import ModelBackend


class FirebaseSessionBackend(ModelBackend):
    """The verified Google endpoint establishes sessions; passwords cannot."""

    def authenticate(self, request, **credentials):
        return None
