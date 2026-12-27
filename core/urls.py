from django.urls import path

from . import schedule_views, views

urlpatterns = [
    path('', views.checklist_index, name='checklist_index'),
    path('location/<int:pk>/edit/', views.edit_location, name='edit_location'),
    path('location/<int:pk>/delete/', views.delete_location, name='delete_location'),
    path('item/<int:pk>/edit/', views.edit_item, name='edit_item'),
    path('item/<int:pk>/delete/', views.delete_item, name='delete_item'),

    # ฟีเจอร์ที่ 1: เช็คลิสต์ก่อนออกจากบ้าน
    path('checklist/session/<int:location_id>/', views.checklist_session, name='checklist_session'),

    # ฟีเจอร์ที่ 2: รายงานลืมของย้อนหลัง
    path('forgotten/report/', views.report_forgotten, name='report_forgotten'),
    path('forgotten/<int:pk>/delete/', views.delete_forgotten_report, name='delete_forgotten_report'),
    path(
        'forgotten/<int:pk>/add-to-checklist/',
        views.add_forgotten_to_checklist,
        name='add_forgotten_to_checklist',
    ),

    # Dashboard สถิติและประวัติย้อนหลัง
    path('dashboard/', views.dashboard, name='dashboard'),

    # ฟีเจอร์ที่ 3: ตารางกิจกรรมล่วงหน้า (Schedule)
    path('schedule/', schedule_views.schedule, name='schedule'),
    path('schedule/new/', schedule_views.schedule_create, name='schedule_create'),
    path('schedule/<int:pk>/edit/', schedule_views.schedule_edit, name='schedule_edit'),
    path('schedule/<int:pk>/delete/', schedule_views.schedule_delete, name='schedule_delete'),
]
