"""ตารางกิจกรรมล่วงหน้า (Schedule) + ปุ่มเพิ่มลง Google Calendar / ไฟล์ .ics"""
import calendar
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import ScheduledActivityForm
from .models import ScheduledActivity

THAI_MONTHS_FULL = [
    "", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
]
THAI_WEEKDAYS = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."]
MAX_CHIPS_PER_DAY = 2


# ---------------------------------------------------------------------------
# Helpers: Google Calendar URL + iCalendar (.ics)
# ---------------------------------------------------------------------------
def _utc_stamp(dt: datetime) -> str:
    return dt.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _event_description(activity: ScheduledActivity, request) -> str:
    lines = []
    items = list(activity.location.checklistitem_set.order_by("name").values_list("name", flat=True))
    if items:
        lines.append("ของที่ต้องเตรียม:")
        lines.extend(f"- {name}" for name in items)
    if activity.note.strip():
        lines.append("")
        lines.append(f"หมายเหตุ: {activity.note.strip()}")
    checklist_url = request.build_absolute_uri(
        reverse("checklist_session", args=[activity.location_id]) + f"?activity={activity.id}"
    )
    lines.append("")
    lines.append(f"เช็คของก่อนออกจากบ้านใน ReadyGo: {checklist_url}")
    return "\n".join(lines)


def google_calendar_url(activity: ScheduledActivity, request) -> str:
    """ลิงก์ Template ของ Google Calendar — ฟรี ไม่ต้องใช้ API Key / OAuth"""
    params = {
        "action": "TEMPLATE",
        "text": f"ReadyGo: {activity.display_title}",
        "dates": f"{_utc_stamp(activity.start_at)}/{_utc_stamp(activity.effective_end_at)}",
        "details": _event_description(activity, request),
        "location": activity.location.name,
    }
    return "https://calendar.google.com/calendar/render?" + urlencode(params)


def _ics_escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _ics_fold(line: str) -> str:
    """พับบรรทัดให้ไม่เกิน 75 octets ตาม RFC 5545 (ปลอดภัยกับภาษาไทย/UTF-8)"""
    parts, current, size = [], "", 0
    for char in line:
        char_size = len(char.encode("utf-8"))
        limit = 75 if not parts else 74  # บรรทัดต่อมาเริ่มด้วยช่องว่าง 1 ตัว
        if size + char_size > limit:
            parts.append(current)
            current, size = char, char_size
        else:
            current += char
            size += char_size
    parts.append(current)
    return "\r\n ".join(parts)


def build_ics(activity: ScheduledActivity, request) -> str:
    host = request.get_host().split(":")[0] or "readygo.local"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ReadyGo//Schedule//TH",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:readygo-activity-{activity.id}@{host}",
        f"DTSTAMP:{_utc_stamp(timezone.now())}",
        f"DTSTART:{_utc_stamp(activity.start_at)}",
        f"DTEND:{_utc_stamp(activity.effective_end_at)}",
        f"SUMMARY:{_ics_escape('ReadyGo: ' + activity.display_title)}",
        f"LOCATION:{_ics_escape(activity.location.name)}",
        f"DESCRIPTION:{_ics_escape(_event_description(activity, request))}",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "TRIGGER:-PT30M",
        f"DESCRIPTION:{_ics_escape('อย่าลืมเช็คของก่อนออกจากบ้าน!')}",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_ics_fold(line) for line in lines) + "\r\n"


def _decorate(activities, request):
    """เติมค่าที่ template ต้องใช้ (ลิงก์ปฏิทิน, เวลา local) ให้แต่ละกิจกรรม"""
    now = timezone.now()
    for act in activities:
        act.local_start = timezone.localtime(act.start_at)
        act.local_end = timezone.localtime(act.end_at) if act.end_at else None
        act.gcal_url = google_calendar_url(act, request)
        act.is_past = act.effective_end_at < now
        act.checklist_url = (
            reverse("checklist_session", args=[act.location_id]) + f"?activity={act.id}"
        )
    return activities


def _parse_month(value: str | None, today: date) -> tuple[int, int]:
    if value:
        try:
            parsed = datetime.strptime(value, "%Y-%m")
            return parsed.year, parsed.month
        except ValueError:
            pass
    return today.year, today.month


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    new_year, zero_month = divmod(total, 12)
    return new_year, zero_month + 1


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------
@login_required
def schedule(request):
    today = timezone.localdate()
    year, month = _parse_month(request.GET.get("month"), today)

    cal = calendar.Calendar(firstweekday=0)  # เริ่มสัปดาห์วันจันทร์
    weeks_dates = cal.monthdatescalendar(year, month)
    grid_start = weeks_dates[0][0]
    grid_end = weeks_dates[-1][-1] + timedelta(days=1)

    month_activities = _decorate(
        list(
            ScheduledActivity.objects.filter(
                user=request.user,
                start_at__gte=timezone.make_aware(datetime.combine(grid_start, time.min)),
                start_at__lt=timezone.make_aware(datetime.combine(grid_end, time.min)),
            ).select_related("location")
        ),
        request,
    )
    by_day: dict[date, list] = {}
    for act in month_activities:
        by_day.setdefault(act.local_start.date(), []).append(act)

    weeks = []
    for week in weeks_dates:
        days = []
        for day in week:
            acts = by_day.get(day, [])
            days.append(
                {
                    "date": day,
                    "in_month": day.month == month,
                    "is_today": day == today,
                    "is_past": day < today,
                    "activities": acts[:MAX_CHIPS_PER_DAY],
                    "more": max(len(acts) - MAX_CHIPS_PER_DAY, 0),
                }
            )
        weeks.append(days)

    upcoming = _decorate(
        list(
            ScheduledActivity.objects.filter(
                user=request.user,
                start_at__gte=timezone.make_aware(datetime.combine(today, time.min)),
            ).select_related("location")[:10]
        ),
        request,
    )

    prev_y, prev_m = _shift_month(year, month, -1)
    next_y, next_m = _shift_month(year, month, 1)
    context = {
        "weeks": weeks,
        "weekday_labels": THAI_WEEKDAYS,
        "month_label": f"{THAI_MONTHS_FULL[month]} {year + 543}",
        "prev_month": f"{prev_y}-{prev_m:02d}",
        "next_month": f"{next_y}-{next_m:02d}",
        "this_month": f"{today.year}-{today.month:02d}",
        "is_current_month": (year, month) == (today.year, today.month),
        "upcoming": upcoming,
        "today": today,
        "month_count": sum(1 for a in month_activities if a.local_start.month == month),
    }
    return render(request, "core/schedule.html", context)


@login_required
def schedule_create(request):
    if request.method == "POST":
        form = ScheduledActivityForm(request.POST)
        if form.is_valid():
            activity = form.save(commit=False)
            activity.user = request.user
            activity.save()
            local = timezone.localtime(activity.start_at)
            messages.success(
                request,
                f"เพิ่มกิจกรรม “{activity.display_title}” วันที่ {local:%d/%m/%Y} เวลา {local:%H:%M} น. แล้ว "
                f"— กดปุ่ม Google Calendar เพื่อให้มือถือแจ้งเตือนได้เลย",
            )
            return redirect(f"{reverse('schedule')}?month={local:%Y-%m}")
    else:
        initial = {}
        today = timezone.localdate()
        copy_id = request.GET.get("copy", "")
        if copy_id.isdigit():
            # ปุ่ม "ทำซ้ำ": คัดลอกกิจกรรมเดิม และเลื่อนไปสัปดาห์ถัดไปจนเป็นอนาคต
            source = get_object_or_404(ScheduledActivity, pk=int(copy_id), user=request.user)
            start_local = timezone.localtime(source.start_at)
            new_date = start_local.date() + timedelta(days=7)
            while new_date < today:
                new_date += timedelta(days=7)
            initial.update(
                location=source.location_id,
                title=source.title,
                note=source.note,
                date=new_date,
                start_time=start_local.strftime("%H:%M"),
                end_time=timezone.localtime(source.end_at).strftime("%H:%M") if source.end_at else "",
            )
        else:
            date_param = request.GET.get("date", "")
            try:
                initial["date"] = datetime.strptime(date_param, "%Y-%m-%d").date()
            except ValueError:
                initial["date"] = today
            if initial["date"] < today:
                initial["date"] = today
            location_param = request.GET.get("location", "")
            if location_param.isdigit():
                initial["location"] = location_param
            initial["start_time"] = "08:00"
        form = ScheduledActivityForm(initial=initial)

    return render(request, "core/schedule_form.html", {"form": form, "is_edit": False})


@login_required
def schedule_edit(request, pk):
    activity = get_object_or_404(ScheduledActivity, pk=pk, user=request.user)
    if request.method == "POST":
        form = ScheduledActivityForm(request.POST, instance=activity)
        if form.is_valid():
            activity = form.save()
            local = timezone.localtime(activity.start_at)
            messages.success(request, f"แก้ไขกิจกรรม “{activity.display_title}” เรียบร้อยแล้ว")
            return redirect(f"{reverse('schedule')}?month={local:%Y-%m}")
    else:
        form = ScheduledActivityForm(instance=activity)
    return render(
        request,
        "core/schedule_form.html",
        {"form": form, "is_edit": True, "activity": activity},
    )


@login_required
@require_POST
def schedule_delete(request, pk):
    activity = get_object_or_404(ScheduledActivity, pk=pk, user=request.user)
    title = activity.display_title
    month = timezone.localtime(activity.start_at).strftime("%Y-%m")
    activity.delete()
    messages.success(request, f"ลบกิจกรรม “{title}” แล้ว")
    return redirect(f"{reverse('schedule')}?month={month}")


@login_required
def schedule_ics(request, pk):
    activity = get_object_or_404(
        ScheduledActivity.objects.select_related("location"), pk=pk, user=request.user
    )
    response = HttpResponse(build_ics(activity, request), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="readygo-activity-{activity.id}.ics"'
    return response
