from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Location(models.Model):
    """กิจกรรม/สถานที่ปลายทาง เช่น มหาวิทยาลัย, ฟิตเนส"""
    name = models.CharField(max_length=100, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class ChecklistItem(models.Model):
    """สิ่งของที่ต้องนำไปในแต่ละสถานที่"""
    name = models.CharField(max_length=200)
    location = models.ForeignKey(Location, on_delete=models.CASCADE, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


# ---------------------------------------------------------------------------
# ฟีเจอร์ที่ 1: Active Checklist Session (เช็คของก่อนออกจากบ้านจริง)
# ---------------------------------------------------------------------------
class ChecklistSession(models.Model):
    """การเช็คของ 1 ครั้งก่อนออกจากบ้าน"""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="checklist_sessions",
        db_index=True,
        verbose_name="ผู้ใช้",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="sessions",
        db_index=True,
        verbose_name="กิจกรรม/สถานที่",
    )
    total_items = models.PositiveIntegerField(default=0, verbose_name="จำนวนสิ่งของทั้งหมด")
    checked_items = models.PositiveIntegerField(default=0, verbose_name="จำนวนที่เช็คแล้ว")
    is_completed = models.BooleanField(default=False, db_index=True, verbose_name="เช็คครบทุกรายการ")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True, verbose_name="เวลาที่บันทึก")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "ประวัติการเช็คของ"
        verbose_name_plural = "ประวัติการเช็คของ"
        indexes = [
            # Dashboard: ประวัติของผู้ใช้เรียงตามเวลา / สถิติรายสถานที่
            models.Index(fields=["user", "-created_at"], name="session_user_created_idx"),
            models.Index(fields=["user", "location"], name="session_user_location_idx"),
        ]

    def __str__(self):
        return f"{self.user} → {self.location} ({self.checked_items}/{self.total_items})"

    @property
    def progress_percent(self):
        if not self.total_items:
            return 0
        return round(self.checked_items * 100 / self.total_items)

    @property
    def missing_items(self):
        return max(self.total_items - self.checked_items, 0)


class ChecklistSessionItem(models.Model):
    """สถานะของสิ่งของแต่ละชิ้นใน Session (เก็บ snapshot ชื่อไว้ เผื่อของถูกลบภายหลัง)"""
    session = models.ForeignKey(
        ChecklistSession,
        on_delete=models.CASCADE,
        related_name="items",
        verbose_name="Session",
    )
    item = models.ForeignKey(
        ChecklistItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="session_items",
        db_index=True,
        verbose_name="สิ่งของในระบบ",
    )
    item_name = models.CharField(max_length=200, verbose_name="ชื่อสิ่งของ (ณ เวลาที่เช็ค)")
    is_checked = models.BooleanField(default=False, db_index=True, verbose_name="หยิบแล้ว")

    class Meta:
        verbose_name = "รายการในประวัติการเช็คของ"
        verbose_name_plural = "รายการในประวัติการเช็คของ"
        constraints = [
            models.UniqueConstraint(fields=["session", "item"], name="unique_item_per_session"),
        ]
        indexes = [
            # Dashboard: "ของชิ้นไหนถูกข้ามบ่อยที่สุด"
            models.Index(fields=["item", "is_checked"], name="sessionitem_item_checked_idx"),
        ]

    def __str__(self):
        return f"{'✔' if self.is_checked else '✘'} {self.item_name}"


# ---------------------------------------------------------------------------
# ฟีเจอร์ที่ 2: Retroactive Forgotten Report (รายงานการลืมของย้อนหลัง)
# ---------------------------------------------------------------------------
class ForgottenReport(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="forgotten_reports",
        db_index=True,
        verbose_name="ผู้ใช้",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="forgotten_reports",
        verbose_name="กิจกรรม/สถานที่ที่ไป",
    )
    item = models.ForeignKey(
        ChecklistItem,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="forgotten_reports",
        verbose_name="สิ่งของในระบบ",
    )
    custom_item_name = models.CharField(
        max_length=200, blank=True, verbose_name="ชื่อสิ่งของ (กรณีนอกเหนือจากในลิสต์)"
    )
    forgotten_date = models.DateField(db_index=True, verbose_name="วันที่ลืม")
    reason_or_note = models.TextField(blank=True, verbose_name="สาเหตุหรือบันทึกเพิ่มเติม")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-forgotten_date", "-created_at"]
        verbose_name = "รายงานการลืมของ"
        verbose_name_plural = "รายงานการลืมของ"
        indexes = [
            # Dashboard: สถิติการลืมของผู้ใช้ตามช่วงเวลา / ตามสถานที่
            models.Index(fields=["user", "-forgotten_date"], name="forgot_user_date_idx"),
            models.Index(fields=["user", "location"], name="forgot_user_location_idx"),
        ]

    def __str__(self):
        return f"{self.user} ลืม {self.display_name} ({self.forgotten_date})"

    @property
    def display_name(self):
        if self.item_id and self.item:
            return self.item.name
        return self.custom_item_name or "-"

    def clean(self):
        if not self.item_id and not self.custom_item_name.strip():
            raise ValidationError("กรุณาเลือกสิ่งของจากรายการ หรือพิมพ์ชื่อสิ่งของเอง")
        if self.item_id and self.location_id and self.item.location_id != self.location_id:
            raise ValidationError({"item": "สิ่งของนี้ไม่ได้อยู่ในกิจกรรม/สถานที่ที่เลือก"})


# ---------------------------------------------------------------------------
# ฟีเจอร์ที่ 3: ตารางกิจกรรมล่วงหน้า (Schedule)
# ---------------------------------------------------------------------------
class ScheduledActivity(models.Model):
    DEFAULT_DURATION_MINUTES = 60

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="scheduled_activities",
        db_index=True,
        verbose_name="ผู้ใช้",
    )
    location = models.ForeignKey(
        Location,
        on_delete=models.CASCADE,
        related_name="scheduled_activities",
        verbose_name="กิจกรรม/สถานที่",
    )
    title = models.CharField(max_length=200, blank=True, verbose_name="ชื่อกิจกรรม (ไม่บังคับ)")
    start_at = models.DateTimeField(db_index=True, verbose_name="เวลาเริ่ม")
    end_at = models.DateTimeField(null=True, blank=True, verbose_name="เวลาสิ้นสุด")
    note = models.TextField(blank=True, verbose_name="หมายเหตุ")
    session = models.ForeignKey(
        ChecklistSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scheduled_activities",
        verbose_name="การเช็คของที่เชื่อมไว้",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["start_at"]
        verbose_name = "กิจกรรมล่วงหน้า"
        verbose_name_plural = "กิจกรรมล่วงหน้า"
        indexes = [
            models.Index(fields=["user", "start_at"], name="schedule_user_start_idx"),
        ]

    def __str__(self):
        return f"{self.display_title} ({self.start_at:%Y-%m-%d %H:%M})"

    @property
    def display_title(self):
        return self.title.strip() or self.location.name

    @property
    def effective_end_at(self):
        from datetime import timedelta

        return self.end_at or self.start_at + timedelta(minutes=self.DEFAULT_DURATION_MINUTES)

    @property
    def is_checked(self):
        return self.session_id is not None
