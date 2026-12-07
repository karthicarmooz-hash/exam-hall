from django.urls import path
from . import views

from .views import (
    HomeView,
    LoginView,
    user_logout,
    StudentDashboardView,

    HallView,
    HallListView,
    HallAddView,
    HallEditView,
    HallDeleteView,

    StudentUploadView,
    StudentListView,
    StudentEditView,
    StudentDeleteView,

    SeatingArrangementView,
    DownloadClassPDFView,
    DownloadNoticeBoardPDFView,

    AttendanceListView,
    DownloadAttendancePDFView,

    ReportView
)

urlpatterns = [

    # ---------------- HOME ----------------
    path('', HomeView.as_view(), name='home'),
    path('dashboard/', views.dashboard_menu, name='dashboard_menu'),

    # ---------------- AUTH ----------------
    path('login/', LoginView, name='login'),
    path('signup/', views.student_signup, name='signup'),
    path('logout/', user_logout, name='logout'),

    # ---------------- STUDENT DASHBOARD ----------------
    path('student/dashboard/', StudentDashboardView.as_view(), name='student_dashboard'),

    # ---------------- EXAMS ----------------
    path('exams/', views.exam_list, name='exam_list'),
path('approve-exam/<int:exam_id>/', views.approve_exam, name='approve_exam'),



        path('create-exam/', views.create_exam, name='create_exam'),
        path("exam/<int:pk>/delete/", views.exam_delete, name="exam_delete"),

        path("exams/bulk-delete/", views.exam_bulk_delete, name="exam_bulk_delete"),




    # ---------------- HALL MANAGEMENT ----------------
    path('hall/upload-csv/', HallView.as_view(), name='upload_exam_hall'),
    path('hall/list/', HallListView.as_view(), name='hall_list'),
    path('hall/add/', HallAddView.as_view(), name='hall_add'),
    path('hall/<int:pk>/edit/', HallEditView.as_view(), name='hall_edit'),
    path('hall/<int:pk>/delete/', HallDeleteView.as_view(), name='hall_delete'),
    path('hall/bulk-delete/', views.hall_bulk_delete, name='hall_bulk_delete'),

    # ---------------- STUDENT MANAGEMENT ----------------
    path('student/upload-csv/', StudentUploadView.as_view(), name='student_upload'),
    path('student/list/', StudentListView.as_view(), name='student_list'),
    path('student/<int:pk>/edit/', StudentEditView.as_view(), name='student_edit'),
    path('student/<int:pk>/delete/', StudentDeleteView.as_view(), name='student_delete'),
    path('students/bulk-delete/', views.student_bulk_delete, name='student_bulk_delete'),


    path(
    'student/<int:pk>/reset-password/',
    views.reset_student_password,
    name='reset_student_password'
),

    # ---------------- SEATING ARRANGEMENT ----------------
    path(
    'seating-arrangement/<int:exam_id>/',
    views.SeatingArrangementView.as_view(),
    name='seating_arrangement'
),
    path('seating-pdf/', SeatingArrangementView.as_view(), name='seating_pdf'),

    path('download-seating-class-pdf/', DownloadClassPDFView.as_view(), name='download_seating_class_pdf'),
    path('download-seating-nb-pdf/<int:exam_id>/', DownloadNoticeBoardPDFView.as_view(), name='download_nb_pdf'),

    # ---------------- ATTENDANCE ----------------
    path('attendance-list/', AttendanceListView.as_view(), name='attendance_list'),
path(
    'download-attendance-pdf/<int:exam_id>/<str:hall_number>/',
    views.DownloadAttendancePDFView.as_view(),
    name='download_attendance_pdf'
),
    # ---------------- REPORT ----------------
    path('report/', ReportView.as_view(), name='report'),
]