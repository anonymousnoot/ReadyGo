from django.shortcuts import render, redirect
from django.views.generic import CreateView
from django.views.generic.edit import UpdateView
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView, LogoutView
from django.contrib.auth.mixins import LoginRequiredMixin
from django.views.decorators.http import require_POST
from .forms import RegisterForm, ProfileForm
from django.urls import reverse_lazy

from .models import Profile
from core.models import Location, ScheduledActivity
from django.utils import timezone
from datetime import datetime, time, timedelta

# FBV
def home_view(request):
    context = {}
    if request.user.is_authenticated:
        locations = Location.objects.prefetch_related('checklistitem_set').order_by('name')
        context['locations'] = locations

        # กิจกรรมล่วงหน้าของวันนี้ (จากหน้า Schedule)
        today = timezone.localdate()
        day_start = timezone.make_aware(datetime.combine(today, time.min))
        today_activities = list(
            ScheduledActivity.objects.filter(
                user=request.user,
                start_at__gte=day_start,
                start_at__lt=day_start + timedelta(days=1),
            ).select_related('location')
        )
        for act in today_activities:
            act.local_start = timezone.localtime(act.start_at)
        context['today_activities'] = today_activities
    return render(request, "accounts/home.html", context)

#CBV
class RegisterView(CreateView):
    form_class = RegisterForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("login")

    def form_valid(self, form):
        response = super().form_valid(form)
        Profile.objects.create(user=self.object)
        return response

class ProfileUpdateView(LoginRequiredMixin, UpdateView):
    model = Profile
    form_class = ProfileForm
    template_name = "accounts/profile_edit.html"
    success_url = reverse_lazy("profile_edit")

    def get_object(self):
        return self.request.user.profile

class MyLoginView(LoginView):
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

class MyLogoutView(LogoutView):
    next_page = 'home'


@login_required
@require_POST
def profile_avatar_delete(request):
    """ลบรูปโปรไฟล์ของผู้ใช้ (คงบัญชีและข้อมูลอื่นไว้)"""
    profile = getattr(request.user, "profile", None)
    if profile and profile.avatar:
        profile.avatar.delete(save=True)
        messages.success(request, "ลบรูปโปรไฟล์เรียบร้อยแล้ว")
    return redirect("profile_edit")
