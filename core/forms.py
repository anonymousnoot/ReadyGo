from datetime import datetime

from django import forms
from django.utils import timezone

from .models import ChecklistItem, ForgottenReport, Location, ScheduledActivity

CUSTOM_ITEM_VALUE = "__custom__"


class ForgottenReportForm(forms.ModelForm):
    """ฟอร์มรายงานลืมของย้อนหลัง

    `item_choice` = id ของ ChecklistItem หรือ "__custom__" (พิมพ์ระบุเอง)
    """

    item_choice = forms.CharField(required=False)

    class Meta:
        model = ForgottenReport
        fields = ["location", "custom_item_name", "forgotten_date", "reason_or_note"]
        widgets = {
            "forgotten_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = Location.objects.order_by("name")
        self.fields["location"].empty_label = "-- เลือกสถานที่/กิจกรรม --"
        if not self.is_bound and not self.initial.get("forgotten_date"):
            self.initial["forgotten_date"] = timezone.localdate()

    def clean_forgotten_date(self):
        date = self.cleaned_data["forgotten_date"]
        if date > timezone.localdate():
            raise forms.ValidationError("ไม่สามารถเลือกวันที่ในอนาคตได้")
        return date

    def clean(self):
        cleaned = super().clean()
        location = cleaned.get("location")
        choice = (cleaned.get("item_choice") or "").strip()
        custom_name = (cleaned.get("custom_item_name") or "").strip()

        self.instance.item = None
        if choice == CUSTOM_ITEM_VALUE or not choice:
            if not custom_name:
                self.add_error(
                    "custom_item_name" if choice == CUSTOM_ITEM_VALUE else "item_choice",
                    "กรุณาพิมพ์ชื่อสิ่งของที่ลืม" if choice == CUSTOM_ITEM_VALUE
                    else "กรุณาเลือกสิ่งของ หรือเลือก “พิมพ์ระบุเอง”",
                )
            cleaned["custom_item_name"] = custom_name
        else:
            try:
                item = ChecklistItem.objects.get(pk=int(choice))
            except (ValueError, ChecklistItem.DoesNotExist):
                self.add_error("item_choice", "ไม่พบสิ่งของที่เลือก")
                return cleaned
            if location and item.location_id != location.id:
                self.add_error("item_choice", "สิ่งของนี้ไม่ได้อยู่ในกิจกรรม/สถานที่ที่เลือก")
                return cleaned
            self.instance.item = item
            cleaned["custom_item_name"] = ""
        return cleaned


class ScheduledActivityForm(forms.ModelForm):
    """ฟอร์มสร้าง/แก้ไขกิจกรรมล่วงหน้า (แยกวันที่ + เวลาเพื่อให้กรอกง่ายบนมือถือ)"""

    date = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"))
    start_time = forms.TimeField(widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M"))
    end_time = forms.TimeField(
        required=False, widget=forms.TimeInput(attrs={"type": "time"}, format="%H:%M")
    )

    class Meta:
        model = ScheduledActivity
        fields = ["location", "title", "note"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = Location.objects.order_by("name")
        self.fields["location"].empty_label = "-- เลือกสถานที่/กิจกรรม --"

        if self.instance.pk and not self.is_bound:
            start_local = timezone.localtime(self.instance.start_at)
            self.initial.setdefault("date", start_local.date())
            self.initial.setdefault("start_time", start_local.time().replace(second=0, microsecond=0))
            if self.instance.end_at:
                end_local = timezone.localtime(self.instance.end_at)
                self.initial.setdefault("end_time", end_local.time().replace(second=0, microsecond=0))

    def clean(self):
        cleaned = super().clean()
        day = cleaned.get("date")
        start_time = cleaned.get("start_time")
        end_time = cleaned.get("end_time")
        if not day or not start_time:
            return cleaned

        start_at = timezone.make_aware(datetime.combine(day, start_time))
        end_at = None
        if end_time:
            end_at = timezone.make_aware(datetime.combine(day, end_time))
            if end_at <= start_at:
                self.add_error("end_time", "เวลาสิ้นสุดต้องหลังเวลาเริ่ม")
                return cleaned

        # สร้างใหม่ต้องเป็นเวลาในอนาคต (แก้ไขกิจกรรมเดิมไม่บังคับ)
        if not self.instance.pk and start_at < timezone.now():
            self.add_error("date", "กิจกรรมล่วงหน้าต้องเป็นวันเวลาในอนาคต")
            return cleaned

        self.instance.start_at = start_at
        self.instance.end_at = end_at
        return cleaned
