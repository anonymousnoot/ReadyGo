from collections import Counter
from datetime import date, datetime, time

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Prefetch, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CUSTOM_ITEM_VALUE, ForgottenReportForm
from .models import (
    ChecklistItem,
    ChecklistSession,
    ChecklistSessionItem,
    ForgottenReport,
    Location,
    ScheduledActivity,
)

THAI_MONTHS_SHORT = [
    "", "ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.",
]
THAI_MONTHS_FULL = [
    "", "มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
    "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม",
]
THAI_WEEKDAYS = ["จ.", "อ.", "พ.", "พฤ.", "ศ.", "ส.", "อา."]


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    new_year, zero_month = divmod(total, 12)
    return new_year, zero_month + 1


def _local_day_start(d: date) -> datetime:
    return timezone.make_aware(datetime.combine(d, time.min))


@login_required
def checklist_index(request):
    if request.method == "POST":
        action = request.POST.get("action")

        if action == "add_location":
            location_name = (request.POST.get("location_name") or "").strip()
            if location_name:
                location, created = Location.objects.get_or_create(name=location_name)
                if created:
                    messages.success(request, f"เพิ่มกิจกรรม “{location.name}” เรียบร้อยแล้ว")
                else:
                    messages.info(request, f"มีกิจกรรม “{location.name}” อยู่ในระบบแล้ว")
                return redirect(f"{reverse('checklist_index')}?open={location.id}")

        elif action == "add_item":
            name = (request.POST.get("name") or "").strip()
            location_id = request.POST.get("location_id")
            if name and location_id:
                location = get_object_or_404(Location, id=location_id)
                if ChecklistItem.objects.filter(location=location, name__iexact=name).exists():
                    messages.warning(request, f"มี “{name}” ในกิจกรรม “{location.name}” อยู่แล้ว")
                else:
                    ChecklistItem.objects.create(name=name, location=location)
                    messages.success(request, f"เพิ่ม “{name}” ใน “{location.name}” เรียบร้อยแล้ว")
                return redirect(f"{reverse('checklist_index')}?open={location.id}")

        return redirect("checklist_index")

    locations = list(
        Location.objects.prefetch_related(
            Prefetch("checklistitem_set", queryset=ChecklistItem.objects.order_by("name"))
        ).order_by("name")
    )
    unassigned_items = list(ChecklistItem.objects.filter(location__isnull=True).order_by("name"))
    total_items_count = sum(len(loc.checklistitem_set.all()) for loc in locations) + len(unassigned_items)

    open_param = request.GET.get("open", "")
    open_location_id = int(open_param) if open_param.isdigit() else None

    context = {
        "locations": locations,
        "unassigned_items": unassigned_items,
        "total_items_count": total_items_count,
        "open_location_id": open_location_id,
    }
    return render(request, "core/index.html", context)


@login_required
def edit_item(request, pk):
    item = get_object_or_404(ChecklistItem, pk=pk)

    if request.method == "POST":
        name = (request.POST.get("name") or "").strip()
        location_id = request.POST.get("location_id")

        if name and location_id:
            location = get_object_or_404(Location, id=location_id)
            item.name = name
            item.location = location
            item.save()
            messages.success(request, f"แก้ไข “{item.name}” เรียบร้อยแล้ว")
            return redirect(f"{reverse('checklist_index')}?open={location.id}")

    locations = Location.objects.all().order_by("name")
    context = {
        "item": item,
        "locations": locations,
    }
    return render(request, "core/edit_item.html", context)


@login_required
@require_POST
def delete_item(request, pk):
    item = get_object_or_404(ChecklistItem, pk=pk)
    location_id = item.location_id
    name = item.name
    item.delete()
    messages.success(request, f"ลบ “{name}” เรียบร้อยแล้ว")
    if location_id:
        return redirect(f"{reverse('checklist_index')}?open={location_id}")
    return redirect("checklist_index")


@login_required
@require_POST
def edit_location(request, pk):
    location = get_object_or_404(Location, pk=pk)
    new_name = (request.POST.get("name") or "").strip()

    if not new_name:
        messages.warning(request, "กรุณาระบุชื่อกิจกรรม")
    elif Location.objects.filter(name__iexact=new_name).exclude(pk=location.pk).exists():
        messages.warning(request, f"มีกิจกรรม “{new_name}” อยู่ในระบบแล้ว")
    else:
        location.name = new_name
        location.save()
        messages.success(request, f"เปลี่ยนชื่อกิจกรรมเป็น “{new_name}” เรียบร้อยแล้ว")

    return redirect(f"{reverse('checklist_index')}?open={location.id}")


@login_required
@require_POST
def delete_location(request, pk):
    location = get_object_or_404(Location, pk=pk)
    name = location.name
    location.delete()
    messages.success(request, f"ลบกิจกรรม “{name}” และสิ่งของในกลุ่มเรียบร้อยแล้ว")
    return redirect("checklist_index")


# ---------------------------------------------------------------------------
# ฟีเจอร์ที่ 1: เช็คลิสต์ก่อนออกจากบ้าน (Active Checklist Session)
# ---------------------------------------------------------------------------
@login_required
def checklist_session(request, location_id):
    location = get_object_or_404(Location, pk=location_id)
    items = list(location.checklistitem_set.order_by("name"))

    # เชื่อมกับกิจกรรมล่วงหน้า (ถ้าเข้ามาจากหน้า Schedule / Home)
    activity = None
    activity_id = request.POST.get("activity") or request.GET.get("activity") or ""
    if activity_id.isdigit():
        activity = ScheduledActivity.objects.filter(
            pk=int(activity_id), user=request.user, location=location
        ).first()

    if request.method == "POST":
        if not items:
            messages.warning(request, "กิจกรรมนี้ยังไม่มีสิ่งของในรายการ")
            return redirect("checklist_session", location_id=location.id)

        # รับเฉพาะ id ที่เป็นของสถานที่นี้จริง ๆ (กันการส่งค่าปลอม)
        valid_ids = {item.id for item in items}
        checked_ids = set()
        for raw in request.POST.getlist("items"):
            try:
                item_id = int(raw)
            except (TypeError, ValueError):
                continue
            if item_id in valid_ids:
                checked_ids.add(item_id)

        with transaction.atomic():
            session = ChecklistSession.objects.create(
                user=request.user,
                location=location,
                total_items=len(items),
                checked_items=len(checked_ids),
                is_completed=len(checked_ids) == len(items),
            )
            ChecklistSessionItem.objects.bulk_create(
                [
                    ChecklistSessionItem(
                        session=session,
                        item=item,
                        item_name=item.name,
                        is_checked=item.id in checked_ids,
                    )
                    for item in items
                ]
            )
            if activity:
                activity.session = session
                activity.save(update_fields=["session"])

        if session.is_completed:
            messages.success(
                request,
                f"พร้อมออกจากบ้านแล้ว! ตรวจสอบสิ่งของสำหรับ “{location.name}” ครบทั้ง {session.total_items} รายการ 🎉",
            )
        else:
            missing = session.total_items - session.checked_items
            messages.warning(
                request,
                f"บันทึกแล้ว — “{location.name}” ตรวจสอบไป {session.checked_items}/{session.total_items} รายการ "
                f"(ยังขาดอีก {missing} รายการ) เดินทางปลอดภัยนะ!",
            )
        return redirect("home")

    last_session = (
        ChecklistSession.objects.filter(user=request.user, location=location)
        .only("created_at", "checked_items", "total_items")
        .first()
    )
    context = {
        "location": location,
        "items": items,
        "last_session": last_session,
        "activity": activity,
    }
    return render(request, "core/checklist_session.html", context)


# ---------------------------------------------------------------------------
# ฟีเจอร์ที่ 2: รายงานการลืมของย้อนหลัง (Retroactive Forgotten Report)
# ---------------------------------------------------------------------------
@login_required
def report_forgotten(request):
    if request.method == "POST":
        form = ForgottenReportForm(request.POST)
        if form.is_valid():
            report = form.save(commit=False)
            report.user = request.user
            report.save()
            messages.success(
                request,
                f"บันทึกการลืม “{report.display_name}” ({report.location.name}) เรียบร้อยแล้ว "
                f"ครั้งหน้าอย่าลืมนะ! 💪",
            )
            return redirect("dashboard")
    else:
        initial = {}
        location_id = request.GET.get("location")
        if location_id and location_id.isdigit():
            initial["location"] = location_id
        form = ForgottenReportForm(initial=initial)

    context = {
        "form": form,
        "items": ChecklistItem.objects.filter(location__isnull=False)
        .select_related("location")
        .order_by("name"),
        "custom_value": CUSTOM_ITEM_VALUE,
        "selected_item": form["item_choice"].value() or "",
        "selected_location": str(form["location"].value() or ""),
    }
    return render(request, "core/report_forgotten.html", context)


@login_required
@require_POST
def delete_forgotten_report(request, pk):
    report = get_object_or_404(ForgottenReport, pk=pk, user=request.user)
    name = report.display_name
    report.delete()
    messages.success(request, f"ลบรายการลืม “{name}” เรียบร้อยแล้ว")
    return redirect("dashboard")


@login_required
@require_POST
def add_forgotten_to_checklist(request, pk):
    """เพิ่มสิ่งของที่ลืม (นอกลิสต์) เข้าเช็คลิสต์ของสถานที่นั้นทันที"""
    report = get_object_or_404(
        ForgottenReport.objects.select_related("location", "item"),
        pk=pk,
        user=request.user,
    )
    item_name = report.display_name.strip()
    if not item_name or item_name == "-":
        messages.warning(request, "ไม่พบชื่อสิ่งของที่จะเพิ่มเข้าเช็คลิสต์")
        return redirect("dashboard")

    item = (
        ChecklistItem.objects.filter(location=report.location, name__iexact=item_name).first()
    )
    created = False
    if not item:
        item = ChecklistItem.objects.create(location=report.location, name=item_name)
        created = True

    if report.item_id is None:
        ForgottenReport.objects.filter(
            user=request.user,
            location=report.location,
            item__isnull=True,
            custom_item_name__iexact=item_name,
        ).update(item=item, custom_item_name="")

    if created:
        messages.success(
            request,
            f"เพิ่ม “{item.name}” เข้าเช็คลิสต์ของ “{report.location.name}” แล้ว — ครั้งหน้าจะขึ้นให้ติ๊กก่อนออก!",
        )
    else:
        messages.info(
            request,
            f"“{item.name}” มีอยู่ในเช็คลิสต์ของ “{report.location.name}” แล้ว และเชื่อมประวัติให้เรียบร้อย",
        )
    return redirect("dashboard")


# ---------------------------------------------------------------------------
# Dashboard: สถิติการลืมของ สาเหตุที่ลืม และประวัติการเช็คของ
# ---------------------------------------------------------------------------
@login_required
def dashboard(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    prev_year, prev_month = _shift_month(today.year, today.month, -1)
    prev_month_start = date(prev_year, prev_month, 1)
    three_m_year, three_m_month = _shift_month(today.year, today.month, -2)
    three_months_start = date(three_m_year, three_m_month, 1)
    six_m_year, six_m_month = _shift_month(today.year, today.month, -5)
    six_months_start = date(six_m_year, six_m_month, 1)

    selected_range = request.GET.get("range", "month")
    if selected_range not in ("month", "3months", "all"):
        selected_range = "month"

    locations = list(Location.objects.order_by("name"))
    selected_location_id = request.GET.get("location", "")
    selected_location = None
    if selected_location_id.isdigit():
        loc_id = int(selected_location_id)
        selected_location = next((loc for loc in locations if loc.id == loc_id), None)

    all_forgotten = ForgottenReport.objects.filter(user=request.user)
    all_sessions = ChecklistSession.objects.filter(user=request.user)
    if selected_location:
        all_forgotten = all_forgotten.filter(location=selected_location)
        all_sessions = all_sessions.filter(location=selected_location)

    # ช่วงเวลาที่เลือก
    range_labels = {
        "month": f"เดือน{THAI_MONTHS_FULL[today.month]} {today.year + 543}",
        "3months": "3 เดือนล่าสุด",
        "all": "ทั้งหมด",
    }
    if selected_range == "month":
        period_forgotten = all_forgotten.filter(forgotten_date__gte=month_start)
        period_sessions = all_sessions.filter(created_at__gte=_local_day_start(month_start))
    elif selected_range == "3months":
        period_forgotten = all_forgotten.filter(forgotten_date__gte=three_months_start)
        period_sessions = all_sessions.filter(created_at__gte=_local_day_start(three_months_start))
    else:
        period_forgotten = all_forgotten
        period_sessions = all_sessions

    # 1) KPI: ลืมของเดือนนี้ + เทียบเดือนก่อน
    this_month_forgotten = all_forgotten.filter(forgotten_date__gte=month_start).count()
    prev_month_forgotten = all_forgotten.filter(
        forgotten_date__gte=prev_month_start,
        forgotten_date__lt=month_start,
    ).count()
    month_diff = this_month_forgotten - prev_month_forgotten
    month_diff_abs = abs(month_diff)

    # 2) KPI: เช็คของและความพร้อมเฉลี่ย
    sessions_count = period_sessions.count()
    completed_sessions_count = period_sessions.filter(is_completed=True).count()
    completion_rate = round(completed_sessions_count * 100 / sessions_count) if sessions_count else 0
    readiness_agg = period_sessions.aggregate(
        total=Sum("total_items"),
        checked=Sum("checked_items"),
    )
    avg_readiness = (
        round(readiness_agg["checked"] * 100 / readiness_agg["total"])
        if readiness_agg["total"]
        else 0
    )

    # 3) KPI: สถิติไร้การลืม (กี่วันแล้วที่ไม่ลืมของ)
    latest_forgotten = all_forgotten.order_by("-forgotten_date", "-created_at").first()
    days_since_forgotten = (
        max((today - latest_forgotten.forgotten_date).days, 0) if latest_forgotten else None
    )

    # 4) รายการประวัติการลืมของ + วิเคราะห์ "ทำไมถึงลืมสิ่งนี้?"
    reports_list = list(
        period_forgotten.select_related("location", "item").order_by("-forgotten_date", "-created_at")
    )
    period_forgotten_count = len(reports_list)

    # ตรวจว่าสิ่งของนอกลิสต์มีอยู่ใน ChecklistItem ของสถานที่นั้นหรือยัง
    existing_items = {
        (loc_id, name.strip().lower())
        for loc_id, name in ChecklistItem.objects.filter(location__isnull=False).values_list(
            "location_id", "name"
        )
    }

    item_groups: dict[str, dict] = {}
    reason_counter: Counter = Counter()
    weekday_counter: Counter = Counter()
    location_counter: Counter = Counter()
    location_names: dict[int, str] = {}

    for report in reports_list:
        display = report.display_name.strip() or "-"
        key = display.lower()
        reason = report.reason_or_note.strip()
        report.can_add_to_checklist = (
            report.item_id is None
            and display != "-"
            and (report.location_id, key) not in existing_items
        )

        if key not in item_groups:
            item_groups[key] = {
                "name": display,
                "count": 0,
                "locations": Counter(),
                "reasons": Counter(),
                "no_reason_count": 0,
                "last_date": report.forgotten_date,
                "add_report_id": None,
                "add_location_name": None,
            }

        group = item_groups[key]
        group["count"] += 1
        group["locations"][report.location.name] += 1
        if reason:
            group["reasons"][reason] += 1
            reason_counter[reason] += 1
        else:
            group["no_reason_count"] += 1
        if report.forgotten_date > group["last_date"]:
            group["last_date"] = report.forgotten_date
        if report.can_add_to_checklist and group["add_report_id"] is None:
            group["add_report_id"] = report.id
            group["add_location_name"] = report.location.name

        weekday_counter[report.forgotten_date.weekday()] += 1
        location_counter[report.location_id] += 1
        location_names[report.location_id] = report.location.name

    top_forgotten_items = []
    for group in sorted(
        item_groups.values(),
        key=lambda g: (-g["count"], -g["last_date"].toordinal(), g["name"]),
    )[:6]:
        top_forgotten_items.append(
            {
                "name": group["name"],
                "count": group["count"],
                "locations": [
                    {"name": loc_name, "count": cnt}
                    for loc_name, cnt in group["locations"].most_common(3)
                ],
                "reasons": [
                    {"text": text, "count": cnt}
                    for text, cnt in group["reasons"].most_common(4)
                ],
                "no_reason_count": group["no_reason_count"],
                "last_date": group["last_date"],
                "add_report_id": group["add_report_id"],
                "add_location_name": group["add_location_name"],
            }
        )

    top_reasons = [
        {"text": text, "count": cnt} for text, cnt in reason_counter.most_common(6)
    ]

    # สถานที่ที่ลืมของบ่อยที่สุด
    top_locations = []
    if location_counter:
        max_loc_count = location_counter.most_common(1)[0][1]
        for loc_id, cnt in location_counter.most_common(5):
            top_locations.append(
                {
                    "id": loc_id,
                    "name": location_names[loc_id],
                    "count": cnt,
                    "bar_pct": round(cnt * 100 / max_loc_count),
                }
            )

    # วันในสัปดาห์ที่มักลืมของบ่อย (จ.-อา.)
    max_wd = max(weekday_counter.values(), default=0)
    weekday_stats = [
        {
            "label": THAI_WEEKDAYS[idx],
            "count": weekday_counter[idx],
            "height_pct": round(weekday_counter[idx] * 100 / max_wd) if max_wd else 0,
            "is_peak": max_wd > 0 and weekday_counter[idx] == max_wd,
        }
        for idx in range(7)
    ]

    # ของที่มักถูกข้ามตอนเช็คของก่อนออก (PostgreSQL index: sessionitem_item_checked_idx)
    top_skipped_items = list(
        ChecklistSessionItem.objects.filter(
            session__in=period_sessions,
            is_checked=False,
        )
        .values("item_name", "session__location__name", "session__location_id")
        .annotate(skip_count=Count("id"))
        .order_by("-skip_count", "item_name")[:5]
    )

    # 5) กราฟแนวโน้ม 6 เดือนล่าสุด (TruncMonth ใน PostgreSQL)
    month_buckets = [_shift_month(six_m_year, six_m_month, offset) for offset in range(6)]
    forgotten_by_month = {
        (row["month"].year, row["month"].month): row["count"]
        for row in all_forgotten.filter(forgotten_date__gte=six_months_start)
        .annotate(month=TruncMonth("forgotten_date"))
        .values("month")
        .annotate(count=Count("id"))
        if row["month"]
    }
    sessions_by_month = {
        (row["month"].year, row["month"].month): row["count"]
        for row in all_sessions.filter(created_at__gte=_local_day_start(six_months_start))
        .annotate(month=TruncMonth("created_at"))
        .values("month")
        .annotate(count=Count("id"))
        if row["month"]
    }
    chart_data = {
        "labels": [
            f"{THAI_MONTHS_SHORT[m]} {(y + 543) % 100:02d}" for y, m in month_buckets
        ],
        "forgotten": [forgotten_by_month.get(ym, 0) for ym in month_buckets],
        "sessions": [sessions_by_month.get(ym, 0) for ym in month_buckets],
    }

    # 6) ประวัติการเช็คของล่าสุด (20 รายการ)
    recent_sessions = list(
        period_sessions.select_related("location").prefetch_related("items")[:20]
    )

    context = {
        "locations": locations,
        "selected_range": selected_range,
        "selected_location": selected_location,
        "selected_location_id": str(selected_location.id) if selected_location else "",
        "range_label": range_labels[selected_range],
        "current_month_label": range_labels["month"],
        # KPI
        "this_month_forgotten": this_month_forgotten,
        "prev_month_forgotten": prev_month_forgotten,
        "month_diff": month_diff,
        "month_diff_abs": month_diff_abs,
        "period_forgotten_count": period_forgotten_count,
        "sessions_count": sessions_count,
        "completed_sessions_count": completed_sessions_count,
        "completion_rate": completion_rate,
        "avg_readiness": avg_readiness,
        "days_since_forgotten": days_since_forgotten,
        "latest_forgotten": latest_forgotten,
        # Insights
        "top_forgotten_items": top_forgotten_items,
        "top_reasons": top_reasons,
        "top_locations": top_locations,
        "weekday_stats": weekday_stats,
        "top_skipped_items": top_skipped_items,
        "chart_data": chart_data,
        # History
        "forgotten_reports": reports_list,
        "recent_sessions": recent_sessions,
    }
    return render(request, "core/dashboard.html", context)
