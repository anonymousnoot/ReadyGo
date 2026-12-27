    <!-- Quick Actions -->
    <div class="grid grid-cols-2 gap-4">
        <a href="{% url 'checklist_index' %}"
            class="bg-white rounded-xl shadow-sm border border-gray-100 p-5 hover:border-emerald-300 hover:shadow-md transition no-underline group">
            <p class="font-semibold text-gray-700 text-sm mb-1"> Checklist</p>
            <p class="text-gray-400 text-xs">จัดการรายการสิ่งของ</p>
        </a>
        <a href="{% url 'report_forgotten' %}"
            class="bg-white rounded-xl shadow-sm border border-gray-100 p-5 hover:border-amber-300 hover:shadow-md transition no-underline group">
            <p class="flex items-center gap-1.5 font-semibold text-gray-700 text-sm mb-1">
                <svg xmlns="http://www.w3.org/2000/svg" class="w-4 h-4 text-amber-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"/></svg>
                รายงานลืมของ
            </p>
            <p class="text-gray-400 text-xs">บันทึกของที่ลืมย้อนหลัง</p>
        </a>
        <a href="{% url 'dashboard' %}"
            class="bg-white rounded-xl shadow-sm border border-gray-100 p-5 hover:border-emerald-300 hover:shadow-md transition no-underline group">
            <p class="flex items-center gap-1.5 font-semibold text-gray-700 text-sm mb-1">
                <svg xmlns="http://www.w3.org/2000/svg" class="w-4 h-4 text-emerald-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" stroke-width="2"><path stroke-linecap="round" stroke-linejoin="round" d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z"/></svg>
                Dashboard
            </p>
            <p class="text-gray-400 text-xs">สถิติการลืมและประวัติการตรวจสอบ</p>
        </a>
        <a href="{% url 'profile_edit' %}"
            class="bg-white rounded-xl shadow-sm border border-gray-100 p-5 hover:border-blue-300 hover:shadow-md transition no-underline group">
            <p class="font-semibold text-gray-700 text-sm mb-1"> โปรไฟล์</p>
            <p class="text-gray-400 text-xs">แก้ไขข้อมูลส่วนตัว</p>
        </a>
    </div>