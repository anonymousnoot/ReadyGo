from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from core.models import (
    ChecklistItem,
    ChecklistSession,
    ChecklistSessionItem,
    ForgottenReport,
    Location,
    ScheduledActivity,
)

User = get_user_model()


class ReadyGoCoreTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="alice", password="secret")
        Profile.objects.create(user=self.user)
        self.other = User.objects.create_user(username="bob", password="secret")
        Profile.objects.create(user=self.other)

        self.uni = Location.objects.create(name="มหาวิทยาลัย")
        self.gym = Location.objects.create(name="ฟิตเนส")
        self.key = ChecklistItem.objects.create(name="กุญแจบ้าน", location=self.uni)
        self.card = ChecklistItem.objects.create(name="บัตรนักศึกษา", location=self.uni)
        self.towel = ChecklistItem.objects.create(name="ผ้าขนหนู", location=self.gym)

        self.client.login(username="alice", password="secret")

    def test_checklist_session_flow(self):
        url = reverse("checklist_session", args=[self.uni.id])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "กุญแจบ้าน")

        # ส่งของที่ไม่ใช่ของสถานที่นี้ปนมาด้วย ระบบต้องกรองออก
        resp = self.client.post(url, {"items": [self.key.id, self.towel.id, "bad"]}, follow=True)
        self.assertEqual(resp.status_code, 200)
        session = ChecklistSession.objects.get()
        self.assertEqual((session.checked_items, session.total_items, session.is_completed), (1, 2, False))
        self.assertEqual(session.missing_items, 1)
        self.assertEqual(ChecklistSessionItem.objects.filter(session=session, is_checked=False).count(), 1)

    def test_report_forgotten_and_dashboard(self):
        today = timezone.localdate()
        last_month_day = (today.replace(day=1) - timedelta(days=2))

        # Dashboard ตอนยังไม่มีข้อมูลต้องเปิดได้ปกติ
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["this_month_forgotten"], 0)
        self.assertIsNone(resp.context["days_since_forgotten"])

        # รายงานลืมของจากลิสต์ -> redirect ไป dashboard
        resp = self.client.post(
            reverse("report_forgotten"),
            {
                "location": self.uni.id,
                "item_choice": str(self.card.id),
                "forgotten_date": today.isoformat(),
                "reason_or_note": "รีบออกจากบ้าน",
            },
            follow=True,
        )
        self.assertRedirects(resp, reverse("dashboard"))
        self.assertEqual(ForgottenReport.objects.count(), 1)

        # รายงานของนอกลิสต์เดือนนี้ + รายงานเดือนก่อน 2 รายการ
        custom_report = ForgottenReport.objects.create(
            user=self.user,
            location=self.uni,
            custom_item_name="ร่มพับ",
            forgotten_date=today,
            reason_or_note="รีบออกจากบ้าน",
        )
        ForgottenReport.objects.create(
            user=self.user,
            location=self.gym,
            item=self.towel,
            forgotten_date=last_month_day,
            reason_or_note="ตากไว้หลังบ้าน",
        )
        ForgottenReport.objects.create(
            user=self.user,
            location=self.gym,
            item=self.towel,
            forgotten_date=last_month_day,
            reason_or_note="ตากไว้หลังบ้าน",
        )
        # บันทึกเช็คของ 1 รอบ (ข้าม บัตรนักศึกษา)
        self.client.post(reverse("checklist_session", args=[self.uni.id]), {"items": [self.key.id]})

        # ตรวจ Dashboard (range=month)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["this_month_forgotten"], 2)
        self.assertEqual(resp.context["prev_month_forgotten"], 2)
        self.assertEqual(resp.context["month_diff"], 0)
        self.assertEqual(resp.context["sessions_count"], 1)
        self.assertEqual(resp.context["avg_readiness"], 50)
        self.assertEqual(resp.context["days_since_forgotten"], 0)
        self.assertContains(resp, "รีบออกจากบ้าน")
        self.assertContains(resp, "ร่มพับ")
        self.assertEqual(len(resp.context["chart_data"]["labels"]), 6)
        self.assertEqual(resp.context["top_skipped_items"][0]["item_name"], "บัตรนักศึกษา")

        # ตรวจตัวกรอง range=all และ location
        resp_all = self.client.get(reverse("dashboard") + f"?range=all&location={self.gym.id}")
        self.assertEqual(resp_all.status_code, 200)
        self.assertEqual(resp_all.context["period_forgotten_count"], 2)
        self.assertContains(resp_all, "ตากไว้หลังบ้าน")

        # ตรวจปุ่มเพิ่มของนอกลิสต์เข้าเช็คลิสต์ทันที
        resp_add = self.client.post(
            reverse("add_forgotten_to_checklist", args=[custom_report.id]), follow=True
        )
        self.assertRedirects(resp_add, reverse("dashboard"))
        self.assertTrue(ChecklistItem.objects.filter(location=self.uni, name="ร่มพับ").exists())
        custom_report.refresh_from_db()
        self.assertIsNotNone(custom_report.item)

        # ผู้ใช้อื่นต้องลบหรือแก้ไขรายงานของ alice ไม่ได้
        self.client.login(username="bob", password="secret")
        self.assertEqual(
            self.client.post(reverse("delete_forgotten_report", args=[custom_report.id])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("add_forgotten_to_checklist", args=[custom_report.id])).status_code,
            404,
        )

        # เจ้าของลบได้
        self.client.login(username="alice", password="secret")
        resp_del = self.client.post(
            reverse("delete_forgotten_report", args=[custom_report.id]), follow=True
        )
        self.assertRedirects(resp_del, reverse("dashboard"))
        self.assertFalse(ForgottenReport.objects.filter(pk=custom_report.id).exists())


class ScheduleTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="carol", password="secret")
        Profile.objects.create(user=self.user)
        self.other = User.objects.create_user(username="dave", password="secret")
        Profile.objects.create(user=self.other)
        self.uni = Location.objects.create(name="มหาวิทยาลัย")
        self.key = ChecklistItem.objects.create(name="กุญแจบ้าน", location=self.uni)
        self.client.login(username="carol", password="secret")

    def _create(self, days_ahead=2, **extra):
        day = timezone.localdate() + timedelta(days=days_ahead)
        data = {
            "location": self.uni.id,
            "title": "สอบกลางภาค",
            "date": day.isoformat(),
            "start_time": "08:30",
            "end_time": "11:30",
            "note": "เอาเครื่องคิดเลข, ปากกา",
        }
        data.update(extra)
        return self.client.post(reverse("schedule_create"), data)

    def test_create_list_and_calendar_links(self):
        resp = self._create()
        self.assertEqual(resp.status_code, 302)
        act = ScheduledActivity.objects.get()
        self.assertEqual(act.user, self.user)
        local = timezone.localtime(act.start_at)
        self.assertEqual((local.hour, local.minute), (8, 30))

        resp = self.client.get(reverse("schedule") + f"?month={local:%Y-%m}")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "สอบกลางภาค")
        self.assertContains(resp, "calendar.google.com/calendar/render?action=TEMPLATE")

    def test_validation(self):
        # ห้ามสร้างย้อนหลัง
        resp = self._create(days_ahead=-1)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(ScheduledActivity.objects.count(), 0)
        # เวลาสิ้นสุดต้องหลังเวลาเริ่ม
        resp = self._create(end_time="07:00")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(ScheduledActivity.objects.count(), 0)

    def test_checklist_links_activity_and_home(self):
        self._create(days_ahead=0, start_time="23:59", end_time="")
        act = ScheduledActivity.objects.get()

        home = self.client.get(reverse("home"))
        self.assertContains(home, f"?activity={act.id}")

        url = reverse("checklist_session", args=[self.uni.id])
        self.client.post(url, {"items": [self.key.id], "activity": act.id})
        act.refresh_from_db()
        self.assertTrue(act.is_checked)
        self.assertContains(self.client.get(reverse("home")), "ตรวจสอบแล้ว")

    def test_copy_and_permissions(self):
        self._create()
        act = ScheduledActivity.objects.get()
        resp = self.client.get(reverse("schedule_create") + f"?copy={act.id}")
        expected = (timezone.localtime(act.start_at).date() + timedelta(days=7)).isoformat()
        self.assertContains(resp, expected)

        self.client.login(username="dave", password="secret")
        self.assertEqual(self.client.get(reverse("schedule_edit", args=[act.id])).status_code, 404)
        self.assertEqual(self.client.post(reverse("schedule_delete", args=[act.id])).status_code, 404)

        self.client.login(username="carol", password="secret")
        self.client.post(reverse("schedule_delete", args=[act.id]))
        self.assertFalse(ScheduledActivity.objects.exists())


class ChecklistIndexGroupedTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="eve", password="secret")
        Profile.objects.create(user=self.user)
        self.mountain = Location.objects.create(name="ภูเขา")
        self.sea = Location.objects.create(name="ทะเล")
        ChecklistItem.objects.create(name="ไฟฉาย", location=self.mountain)
        ChecklistItem.objects.create(name="ผ้าเช็ดตัว", location=self.sea)
        self.client.login(username="eve", password="secret")

    def test_grouped_view_and_duplicate_guard(self):
        resp = self.client.get(reverse("checklist_index"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "ภูเขา")
        self.assertContains(resp, "ทะเล")
        self.assertContains(resp, "ไฟฉาย")
        self.assertContains(resp, "ผ้าเช็ดตัว")

        # เพิ่มสิ่งของซ้ำในสถานที่เดียวกันต้องไม่สร้างซ้ำ
        resp_dup = self.client.post(
            reverse("checklist_index"),
            {"action": "add_item", "name": "ไฟฉาย", "location_id": self.mountain.id},
            follow=True,
        )
        self.assertEqual(resp_dup.status_code, 200)
        self.assertEqual(ChecklistItem.objects.filter(location=self.mountain, name="ไฟฉาย").count(), 1)

        # เพิ่มสิ่งของใหม่ในสถานที่เดิมต้องสำเร็จและเปิดการ์ดนั้นค้างไว้
        resp_new = self.client.post(
            reverse("checklist_index"),
            {"action": "add_item", "name": "เต็นท์", "location_id": self.mountain.id},
        )
        self.assertRedirects(resp_new, f"{reverse('checklist_index')}?open={self.mountain.id}")
        self.assertTrue(ChecklistItem.objects.filter(location=self.mountain, name="เต็นท์").exists())

    def test_delete_location(self):
        resp = self.client.post(reverse("delete_location", args=[self.sea.id]), follow=True)
        self.assertRedirects(resp, reverse("checklist_index"))
        self.assertFalse(Location.objects.filter(pk=self.sea.id).exists())
        self.assertFalse(ChecklistItem.objects.filter(name="ผ้าเช็ดตัว").exists())

    def test_edit_location(self):
        # แก้ไขชื่อสำเร็จ
        resp = self.client.post(reverse("edit_location", args=[self.mountain.id]), {"name": "ภูเขาและแคมป์"})
        self.assertRedirects(resp, f"{reverse('checklist_index')}?open={self.mountain.id}")
        self.mountain.refresh_from_db()
        self.assertEqual(self.mountain.name, "ภูเขาและแคมป์")

        # ห้ามตั้งชื่อซ้ำกับกิจกรรมอื่นที่มีอยู่แล้ว
        resp_dup = self.client.post(
            reverse("edit_location", args=[self.mountain.id]), {"name": "ทะเล"}, follow=True
        )
        self.assertEqual(resp_dup.status_code, 200)
        self.mountain.refresh_from_db()
        self.assertEqual(self.mountain.name, "ภูเขาและแคมป์")
