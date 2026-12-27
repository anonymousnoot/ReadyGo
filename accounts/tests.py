from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Profile


class ProfileAvatarDeleteTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="secret")
        Profile.objects.create(user=self.user, bio="hello")

    def test_requires_login_and_post(self):
        url = reverse("profile_avatar_delete")
        self.assertEqual(self.client.post(url).status_code, 302)
        self.client.login(username="alice", password="secret")
        self.assertEqual(self.client.get(url).status_code, 405)

    def test_delete_avatar_keeps_user_and_redirects_to_profile(self):
        self.client.login(username="alice", password="secret")
        resp = self.client.post(reverse("profile_avatar_delete"))
        self.assertRedirects(resp, reverse("profile_edit"))
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
