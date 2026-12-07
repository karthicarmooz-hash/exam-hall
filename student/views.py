# Python stdlib
import math
import random
import string
import csv
import json
from collections import deque, defaultdict

# Django
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User, Group
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.hashers import make_password
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic.base import TemplateView
from django.db import transaction
from django.db.models import Q, Max
from django.contrib import messages
from django.core.serializers.json import DjangoJSONEncoder

# ReportLab (PDF)
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Table,
    TableStyle,
    Spacer,
    PageBreak,
)
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib import colors
from reportlab.lib.units import cm
from reportlab.pdfgen import canvas

# App imports
from student.matrix import fill_matrix
from .utils import generate_seating, format_for_pdf
from .forms import csvForm, HallEditForm, StudentForm, StudentSignupForm
from .models import (
    Hall,
    Student,
    Teacher,
    SeatingSnapshot,
    Exam,
    ExamSubject,
    Subject,
    ExamStudent,
)


# ==================================================
# HELPER FUNCTIONS
# ==================================================

DEPT_COLORS = {
    "Computer Science": colors.lightblue,
    "Electrical": colors.lightgreen,
    "Mechanical": colors.lightpink,
    "Civil": colors.lightyellow,
}


def prepare_students_by_department(student_data):
    dept_map = defaultdict(list)

    for s in student_data:
        dept_map[s["department"]].append(s)

    for dept in dept_map:
        random.shuffle(dept_map[dept])

    mixed = []
    while any(dept_map.values()):
        for dept in list(dept_map.keys()):
            if dept_map[dept]:
                mixed.append(dept_map[dept].pop())

    return mixed


def is_valid(matrix, r, c, dept, rows, cols):
    directions = [(-1, 0), (1, 0), (0, -1), (0, 1)]
    for dr, dc in directions:
        nr, nc = r + dr, c + dc
        if 0 <= nr < rows and 0 <= nc < cols:
            if matrix[nr][nc] and matrix[nr][nc]["department"] == dept:
                return False
    return True


def student_signup(request):
    if request.method == "POST":
        name = request.POST.get("name")
        reg_number = request.POST.get("reg_number")
        department = request.POST.get("department")
        password = request.POST.get("password") or "student123"

        if User.objects.filter(username=reg_number).exists():
            messages.error(request, "A student with this registration number already exists.")
            return redirect('signup')

        with transaction.atomic():
            user = User.objects.create_user(username=reg_number, password=password, first_name=name)
            student_group, _ = Group.objects.get_or_create(name="Student")
            user.groups.add(student_group)
            Student.objects.create(user=user, name=name, reg_number=reg_number, department=department)

        messages.success(request, f"Signup successful! Your default password is: {password}")
        return redirect('login')

    return render(request, "signup.html")


def is_teacher(user):
    return user.is_superuser or user.groups.filter(name="Teacher").exists()


def is_student(user):
    return user.groups.filter(name="Student").exists()


def create_benches(department_sorted):
    """
    Creates benches with 2 students each.
    - Mixes departments fairly
    - No same department on a bench
    - DOES NOT modify seat numbers (uses existing ones)
    """
    dept_queues = {
        dept: deque(info["students"])
        for dept, info in department_sorted.items()
        if info["students"]
    }

    benches = []

    while len([d for d in dept_queues if dept_queues[d]]) >= 2:
        active = [d for d in dept_queues if dept_queues[d]]
        d1, d2 = active[0], active[1]

        s1 = dept_queues[d1].popleft()
        s2 = dept_queues[d2].popleft()
        benches.append((s1, s2))

    remaining = []
    for dept, queue in dept_queues.items():
        while queue:
            remaining.append(queue.popleft())

    for i in range(0, len(remaining), 2):
        s1 = remaining[i]
        s2 = remaining[i + 1] if i + 1 < len(remaining) else None
        benches.append((s1, s2))

    return benches


def draw_bench(canvas, x, y, w, h, s1, s2):
    bg_color = DEPT_COLORS.get(
        s1["department"] if s1 else None, colors.whitesmoke
    )

    canvas.setFillColor(bg_color)
    canvas.roundRect(x, y, w, h, 8, fill=1)

    canvas.setFillColor(colors.black)
    canvas.setLineWidth(1)
    canvas.roundRect(x, y, w, h, 8)

    canvas.setFont("Helvetica-Bold", 10)

    def safe_text(cx, seat):
        center_y = y + (h / 2) - 4
        if not seat:
            canvas.drawCentredString(cx, center_y, "Empty")
            return
        canvas.drawCentredString(cx, center_y, seat["seat_number"])

    safe_text(x + w * 0.25, s1)
    safe_text(x + w * 0.75, s2)


def draw_teacher_desk(canvas, page_width, y):
    desk_width = 8 * cm
    desk_height = 1.2 * cm
    x = (page_width - desk_width) / 2

    canvas.setFillColor(colors.lightgrey)
    canvas.roundRect(x, y, desk_width, desk_height, 10, fill=1)
    canvas.setFillColor(colors.black)
    canvas.setFont("Helvetica-Bold", 9)
    canvas.drawCentredString(x + desk_width / 2, y + 4, "TEACHER DESK")

    return y - desk_height - 30


def arrange_classroom(benches, benches_per_row=2):
    rows = []
    for i in range(0, len(benches), benches_per_row):
        rows.append(benches[i:i + benches_per_row])
    return rows


# ==================================================
# VIEWS START HERE
# ==================================================

@login_required(login_url='/login/')
def student_bulk_delete(request):
    if request.method == "POST":
        student_ids = request.POST.getlist("selected_students")
        if student_ids:
            user_ids = list(
                Student.objects.filter(id__in=student_ids, user__isnull=False)
                .values_list("user_id", flat=True)
            )
            # Deleting users cascades to Student in a single query
            User.objects.filter(id__in=user_ids).delete()
            # Clean up any students that had no linked user
            Student.objects.filter(id__in=student_ids).delete()

    return redirect("student_list")


@login_required(login_url='/login/')
def hall_bulk_delete(request):
    if request.method == "POST":
        hall_ids = request.POST.getlist('selected_halls')
        if hall_ids:
            Hall.objects.filter(id__in=hall_ids).delete()

    return redirect('hall_list')


class HomeView(TemplateView):
    template_name = 'home.html'


@login_required
def dashboard_menu(request):
    return render(request, 'dashboard_menu.html')


class ReportView(TemplateView):
    template_name = 'report.html'


class HallView(View):
    template_name = 'form.html'

    def get(self, request, *args, **kwargs):
        return render(request, self.template_name, {
            'page_title': "Upload Exam Hall Details",
            'label': "Upload Exam Hall Details",
            'form': csvForm(),
            'hall_upload': True
        })

    def post(self, request, *args, **kwargs):
        form = csvForm(request.POST, request.FILES)
        if form.is_valid():
            csv_file = request.FILES['csv_file']
            decoded_file = csv_file.read().decode("utf-8").splitlines()
            reader = csv.reader(decoded_file)

            try:
                next(reader)
                halls = []
                for row in reader:
                    if len(row) < 6:
                        continue

                    row_num, col_num, hall_num, dept, max_row, max_col = row[:6]
                    halls.append(Hall(
                        row=row_num,
                        column=col_num,
                        hall_number=hall_num,
                        department=dept,
                        max_row=max_row,
                        max_column=max_col
                    ))

                Hall.objects.bulk_create(halls, ignore_conflicts=True)
            except Exception as e:
                form.add_error(None, f"Error processing file: {e}")
                return render(request, self.template_name, {'form': form})

            return redirect('hall_list')

        return render(request, self.template_name, {'form': form})


class HallListView(View):
    def get(self, request, *args, **kwargs):
        halls = Hall.objects.all().order_by('-pk')
        return render(request, 'hall_list.html', {'hall_list': halls})


def LoginView(request):
    if request.user.is_authenticated:
        if request.user.is_superuser or request.user.groups.filter(name="Teacher").exists():
            return redirect('home')
        elif request.user.groups.filter(name="Student").exists():
            return redirect('student_dashboard')

    username = ""

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)

        if user:
            login(request, user)

            if user.is_superuser or user.groups.filter(name="Teacher").exists():
                return redirect('home')
            elif user.groups.filter(name="Student").exists():
                return redirect('student_dashboard')
            else:
messages.error(request, "User has no group assigned.")
else:
messages.error(request, "Invalid username or password.")
return render(request, 'login.html', {"username": username})
def user_logout(request):
logout(request)
request.session.flush()
return redirect('login')
@login_required(login_url='/login/')
def approve_exam(request, exam_id):
exam = get_object_or_404(Exam, id=exam_id)
is_approved = ExamStudent.objects.filter(
exam=exam,
approved=True
).exists()
if is_approved:
ExamStudent.objects.filter(exam=exam).update(approved=False)
messages.warning(request, "Exam unapproved!")
else:
ExamStudent.objects.filter(exam=exam).update(approved=True)
messages.success(request, "Exam approved successfully!")
return redirect("exam_list")
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentDashboardView(View):
template_name = "student_dashboard.html"
def get(self, request):
student = Student.objects.filter(user=request.user).first()
exam_details_list = []
if student:
approved_exams = list(
ExamStudent.objects.filter(student=student, approved=True)
.select_related("exam")
.order_by("exam__exam_date")
)
exam_ids = [es.exam_id for es in approved_exams]
# Fetch latest snapshot for all approved exams in a single query
latest_ids = (
SeatingSnapshot.objects.filter(exam_id__in=exam_ids)
.values("exam_id")
.annotate(latest_id=Max("id"))
.values_list("latest_id", flat=True)
)
snapshots_by_exam = {
snap.exam_id: snap
for snap in SeatingSnapshot.objects.filter(id__in=latest_ids)
}
reg_str = str(student.reg_number)
for exam_student in approved_exams:
exam = exam_student.exam
seat_info = None
subject_code = None
snapshot = snapshots_by_exam.get(exam.id)
if snapshot:
for hall in snapshot.hall_data.values():
for subject, subject_data in hall.get("subject_sorted", {}).items():
for s in subject_data.get("students", []):
if str(s.get("reg_number")) == reg_str:
seat_info = {
"hall": hall.get("name"),
"seat_number": s.get("seat_number")
}
subject_code = subject
break
if seat_info:
break
if seat_info:
break
exam_details_list.append({
"exam_date": exam.exam_date,
"exam_session": exam.session,
"subject_code": subject_code,
"seat_info": seat_info
})
return render(request, self.template_name, {
"student": student,
"exam_details_list": exam_details_list
})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class HallEditView(View):
template_name = 'form.html'
def get(self, request, *args, **kwargs):
instance = get_object_or_404(Hall, pk=kwargs['pk'])
form = HallEditForm(instance=instance)
form.action = reverse_lazy('HallEditView', kwargs={'pk': instance.pk})
return render(request, self.template_name, {
'form': form,
'page_title': "Update Exam Hall",
'label': f"Update Details of Hall {instance.hall_number}"
})
def post(self, request, *args, **kwargs):
instance = get_object_or_404(Hall, pk=kwargs['pk'])
form = HallEditForm(request.POST, instance=instance)
if form.is_valid():
form.save()
return redirect('hall_list')
form.action = reverse_lazy('HallEditView', kwargs={'pk': instance.pk})
return render(request, self.template_name, {'form': form})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class HallAddView(View):
template_name = 'form.html'
def get(self, request, *args, **kwargs):
form = HallEditForm()
form.action = reverse_lazy('hall_add')
return render(request, self.template_name, {
'form': form,
'page_title': "Add Exam Hall",
'label': "Add Exam Hall"
})
def post(self, request, *args, **kwargs):
form = HallEditForm(request.POST)
if form.is_valid():
form.save()
return redirect('hall_list')
form.action = reverse_lazy('hall_add')
return render(request, self.template_name, {
'form': form,
'page_title': "Add Exam Hall",
'label': "Add Exam Hall"
})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class HallDeleteView(View):
def get(self, request, *args, **kwargs):
instance = get_object_or_404(Hall, pk=kwargs['pk'])
instance.delete()
return redirect('hall_list')
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentUploadView(View):
template_name = 'form.html'
def get(self, request, *args, **kwargs):
return render(request, self.template_name, {
'form': csvForm(),
'page_title': "Upload Student Details",
'label': "Upload Student Details",
'student_upload': True
})
def post(self, request, *args, **kwargs):
form = csvForm(request.POST, request.FILES)
if not form.is_valid():
return render(request, self.template_name, {'form': form})
csv_file = request.FILES['csv_file']
try:
decoded_file = csv_file.read().decode("utf-8").replace(";", ",")
lines = decoded_file.splitlines()
reader = csv.DictReader(lines)
reader.fieldnames = [
field.strip().replace('"', '').replace('#', '')
for field in (reader.fieldnames or []) if field
]
students_map = {}
all_subject_codes = set()
for row in reader:
if not row:
continue
clean_row = {
(k.strip() if isinstance(k, str) else ""): (v.strip().replace('"', '') if isinstance(v, str) else "")
for k, v in row.items()
}
reg_number = clean_row.get("Register No", "").strip()
if not reg_number:
continue
if reg_number not in students_map:
students_map[reg_number] = {
"name": clean_row.get("Student Name", ""),
"department": clean_row.get("Branch", ""),
"institution": clean_row.get("Institution of Study", ""),
"semester": clean_row.get("Semester") or None,
"type": clean_row.get("Type") or "R",
"subjects": set()
}
for i in range(1, 14):
sub_code = clean_row.get(f"Sub{i}", "").strip()
if sub_code:
students_map[reg_number]["subjects"].add(sub_code)
all_subject_codes.add(sub_code)
if not students_map:
messages.error(request, "No valid student data found in CSV.")
return render(request, self.template_name, {'form': form})
# Batch save inside a single atomic transaction (eliminates slow SQLite per-row commits)
with transaction.atomic():
student_group, _ = Group.objects.get_or_create(name="Student")
reg_numbers = list(students_map.keys())
# 1. Bulk create missing Users (hash default password once instead of 500 times)
existing_users = {
u.username: u for u in User.objects.filter(username__in=reg_numbers)
}
default_hashed_pw = make_password("student123")
new_users = [
User(
username=reg_no,
password=default_hashed_pw,
first_name=data["name"]
)
for reg_no, data in students_map.items()
if reg_no not in existing_users
]
if new_users:
User.objects.bulk_create(new_users, ignore_conflicts=True)
existing_users = {
u.username: u for u in User.objects.filter(username__in=reg_numbers)
}
# Add newly created users to Student group in bulk
through_model = User.groups.through
through_model.objects.bulk_create(
[
through_model(user_id=existing_users[u.username].id, group_id=student_group.id)
for u in new_users
],
ignore_conflicts=True
)
# 2. Bulk create missing Subjects
existing_subjects = {
s.code: s for s in Subject.objects.filter(code__in=all_subject_codes)
}
new_subjects = [
Subject(code=code, departments=[])
for code in all_subject_codes
if code not in existing_subjects
]
if new_subjects:
Subject.objects.bulk_create(new_subjects, ignore_conflicts=True)
existing_subjects = {
s.code: s for s in Subject.objects.filter(code__in=all_subject_codes)
}
# 3. Create or update Students
existing_students = {
s.reg_number: s for s in Student.objects.filter(reg_number__in=reg_numbers)
}
students_to_create = []
students_to_update = []
for reg_number, data in students_map.items():
user = existing_users[reg_number]
if reg_number in existing_students:
st = existing_students[reg_number]
st.name = data["name"]
st.department = data["department"]
st.institution = data["institution"]
st.semester = data["semester"]
st.type = data["type"]
st.user = user
students_to_update.append(st)
else:
students_to_create.append(
Student(
reg_number=reg_number,
name=data["name"],
department=data["department"],
institution=data["institution"],
semester=data["semester"],
type=data["type"],
user=user
)
)
if students_to_create:
Student.objects.bulk_create(students_to_create, ignore_conflicts=True)
if students_to_update:
Student.objects.bulk_update(
students_to_update,
["name", "department", "institution", "semester", "type", "user"]
)
all_students = {
s.reg_number: s for s in Student.objects.filter(reg_number__in=reg_numbers)
}
# 4. Bulk link Student <-> Subject and update Subject departments
student_subject_through = Student.subjects.through
m2m_links = []
subjects_to_update = set()
for reg_number, data in students_map.items():
st = all_students[reg_number]
dept = data["department"]
for sub_code in data["subjects"]:
subj = existing_subjects[sub_code]
m2m_links.append(
student_subject_through(student_id=st.id, subject_id=subj.id)
)
depts = subj.departments or []
if dept and dept not in depts:
subj.departments = depts + [dept]
subjects_to_update.add(subj)
if m2m_links:
student_subject_through.objects.bulk_create(m2m_links, ignore_conflicts=True)
if subjects_to_update:
Subject.objects.bulk_update(list(subjects_to_update), ["departments"])
messages.success(request, "Students uploaded successfully!")
return redirect('student_list')
except Exception as e:
form.add_error(None, f"Error processing file: {e}")
return render(request, self.template_name, {'form': form})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentListView(View):
template_name = 'student_list.html'
def get(self, request, *args, **kwargs):
query = request.GET.get('q', '').strip()
students = (
Student.objects.select_related('user')
.prefetch_related('subjects')
.all()
.order_by('-pk')
)
if query:
students = students.filter(
Q(name__icontains=query) |
Q(reg_number__icontains=query) |
Q(department__icontains=query)
)
return render(request, self.template_name, {
'student_list': students,
'query': query,
})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentEditView(View):
template_name = 'form.html'
def get(self, request, *args, **kwargs):
student = get_object_or_404(Student, pk=kwargs['pk'])
form = StudentForm(instance=student)
form.action = reverse('student_edit', kwargs={'pk': student.pk})
return render(request, self.template_name, {
'form': form,
'page_title': "Update Student",
'label': f"Update Details of {student.name}"
})
def post(self, request, *args, **kwargs):
student = get_object_or_404(Student, pk=kwargs['pk'])
old_reg_number = student.reg_number
form = StudentForm(request.POST, instance=student)
if form.is_valid():
student = form.save(commit=False)
student.save()
form.save_m2m()
if getattr(student, "user", None):
user = student.user
if old_reg_number != student.reg_number:
user.username = student.reg_number
user.first_name = student.name
user.save()
return redirect('student_list')
form.action = reverse('student_edit', kwargs={'pk': student.pk})
return render(request, self.template_name, {'form': form})
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentDeleteView(View):
def post(self, request, *args, **kwargs):
student = get_object_or_404(Student, pk=kwargs['pk'])
if student.user:
student.user.delete()
else:
student.delete()
return redirect('student_list')
def mix_students(student_data):
"""
Mix students by subject so same subject
students don't cluster together.
"""
subjects = defaultdict(list)
for s in student_data:
subjects[s["subject_code"]].append(s)
for subject in subjects:
random.shuffle(subjects[subject])
subject_keys = list(subjects.keys())
random.shuffle(subject_keys)
mixed_students = []
while subjects:
for subject in list(subject_keys):
if subject in subjects and subjects[subject]:
mixed_students.append(subjects[subject].pop())
if not subjects[subject]:
del subjects[subject]
return mixed_students
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class SeatingArrangementView(View):
def generate_seating(self, exam):
student_data = []
seen = set()
for exam_subject in exam.subjects.all():
students = Student.objects.filter(
department__in=exam_subject.departments
).values("name", "reg_number", "department")
for s in students:
reg = s["reg_number"]
if reg not in seen:
seen.add(reg)
student_data.append({
"name": s["name"],
"reg_number": reg,
"department": s["department"],
"subject_code": exam_subject.subject_code
})
students_queue = mix_students(student_data)
hall_data = {}
for exam_hall in Hall.objects.all().order_by("hall_number"):
if not students_queue:
break
rows = exam_hall.row
cols = exam_hall.column * 2
capacity = rows * cols
students_for_this_hall = students_queue[:capacity]
students_queue = students_queue[capacity:]
matrix = fill_matrix(
rows=rows,
cols=cols,
student_data=students_for_this_hall
)
subject_sorted = {}
for row in matrix:
for seat in row:
if seat:
subject = seat["subject_code"]
subject_sorted.setdefault(
subject,
{
"subject_code": subject,
"students": []
}
)["students"].append(seat)
hall_data[exam_hall.hall_number] = {
"name": exam_hall.hall_number,
"belongs_to": exam_hall.department,
"subject_sorted": subject_sorted
}
return hall_data
def get(self, request, exam_id, *args, **kwargs):
exam = get_object_or_404(Exam, id=exam_id)
snapshot = SeatingSnapshot.objects.filter(exam=exam).last()
if snapshot:
return render(
request,
"seating_arrangement.html",
{
"hall_data": snapshot.hall_data,
"exam": exam
}
)
hall_data = self.generate_seating(exam)
SeatingSnapshot.objects.create(exam=exam, hall_data=hall_data)
return render(
request,
"seating_arrangement.html",
{
"hall_data": hall_data,
"exam": exam
}
)
def post(self, request, exam_id, *args, **kwargs):
exam = get_object_or_404(Exam, id=exam_id)
if "rearrange" in request.POST:
SeatingSnapshot.objects.filter(exam=exam).delete()
hall_data = self.generate_seating(exam)
SeatingSnapshot.objects.create(exam=exam, hall_data=hall_data)
return redirect("seating_arrangement", exam_id=exam.id)
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class DownloadNoticeBoardPDFView(View):
def get(self, request, exam_id):
exam = get_object_or_404(Exam, id=exam_id)
snapshot = SeatingSnapshot.objects.filter(exam=exam).last()
if not snapshot:
return HttpResponse("No seating arrangement found")
hall_data = snapshot.hall_data
response = HttpResponse(content_type="application/pdf")
response["Content-Disposition"] = "attachment; filename=Exam_Seating_Notice.pdf"
doc = SimpleDocTemplate(
response,
pagesize=A4,
rightMargin=25,
leftMargin=25,
topMargin=30,
bottomMargin=25
)
elements = []
elements.append(
Paragraph(
"EXAM SEATING ARRANGEMENT",
ParagraphStyle("Title", fontSize=20, alignment=1, spaceAfter=20)
)
)
elements.append(
Paragraph(
f"Date : {exam.exam_date}      Session : {exam.session}",
ParagraphStyle("info", fontSize=12, alignment=1, spaceAfter=20)
)
)
for hall in hall_data.values():
elements.append(Spacer(1, 20))
elements.append(
Paragraph(
f"Hall : {hall['name']}",
ParagraphStyle("hall", fontSize=14, spaceAfter=10)
)
)
table_data = [["Seat", "Register Number", "Student Name", "Subject"]]
student_count = 0
for subject in hall["subject_sorted"].values():
for student in subject["students"]:
table_data.append([
student["seat_number"],
student["reg_number"],
student["name"],
student["subject_code"]
])
student_count += 1
table = Table(table_data, colWidths=[70, 150, 220, 120], repeatRows=1)
table.setStyle(TableStyle([
("GRID", (0, 0), (-1, -1), 1, colors.black),
("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
("ALIGN", (0, 0), (-1, 0), "CENTER"),
("ALIGN", (0, 1), (0, -1), "CENTER"),
("FONT", (0, 0), (-1, 0), "Helvetica-Bold"),
("BOTTOMPADDING", (0, 0), (-1, 0), 10),
("FONTSIZE", (0, 0), (-1, -1), 10)
]))
elements.append(table)
elements.append(Spacer(1, 10))
elements.append(
Paragraph(
f"Total Students : {student_count}",
ParagraphStyle("count", fontSize=11)
)
)
doc.build(elements)
return response
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class DownloadClassPDFView(View):
def get(self, request, *args, **kwargs):
hall_data = request.session.get("hall_data")
if not hall_data:
seating_view = SeatingArrangementView()
exam = Exam.objects.last()
if exam:
hall_data = seating_view.generate_seating(exam)
request.session["hall_data"] = hall_data
if not hall_data:
return HttpResponse("No classroom seating data available", status=400)
# Pre-fetch all halls in a single query instead of querying inside the loop
halls_by_number = {
h.hall_number: h
for h in Hall.objects.filter(hall_number__in=hall_data.keys())
}
response = HttpResponse(content_type="application/pdf")
response["Content-Disposition"] = 'attachment; filename="Classroom_Seating_Layout.pdf"'
c = canvas.Canvas(response, pagesize=A4)
page_width, page_height = A4
for hall in hall_data.values():
c.setFont("Helvetica-Bold", 14)
c.drawCentredString(
page_width / 2,
page_height - 40,
f"Exam Classroom Seating Layout – Hall {hall['name']}"
)
y = page_height - 80
y = draw_teacher_desk(c, page_width, y)
all_students = []
for subject in hall["subject_sorted"].values():
all_students.extend(subject["students"])
for index, student in enumerate(all_students, start=1):
student["seat_number"] = f"S{index}"
department_sorted = {}
for s in all_students:
dept = s["department"]
department_sorted.setdefault(dept, {"students": []})
department_sorted[dept]["students"].append(s)
benches = create_benches(department_sorted)
hall_obj = halls_by_number.get(hall["name"])
if not hall_obj:
continue
benches_per_row = max(1, hall_obj.column // 2)
page_padding = 40
bench_gap = 15
available_width = page_width - (page_padding * 2)
bench_width = (
available_width - (bench_gap * (benches_per_row - 1))
) / benches_per_row
bench_height = 60
start_x = page_padding
x = start_x
for index, (s1, s2) in enumerate(benches):
draw_bench(c, x, y, bench_width, bench_height, s1, s2)
x += bench_width + bench_gap
if (index + 1) % benches_per_row == 0:
x = start_x
y -= bench_height + 25
if y < 100:
c.showPage()
c.setFont("Helvetica-Bold", 14)
c.drawCentredString(
page_width / 2,
page_height - 40,
f"Exam Classroom Seating Layout – Hall {hall['name']}"
)
y = page_height - 80
y = draw_teacher_desk(c, page_width, y)
c.showPage()
c.save()
return response
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class AttendanceListView(View):
"""
Show attendance list exam-wise.
Each exam has its halls and students.
"""
def get(self, request, *args, **kwargs):
exams = list(Exam.objects.all().order_by("-exam_date", "session"))
exam_ids = [e.id for e in exams]
# Fetch the latest snapshot for every exam in ONE query
latest_ids = (
SeatingSnapshot.objects.filter(exam_id__in=exam_ids)
.values("exam_id")
.annotate(latest_id=Max("id"))
.values_list("latest_id", flat=True)
)
snapshots_by_exam = {
snap.exam_id: snap
for snap in SeatingSnapshot.objects.filter(id__in=latest_ids)
}
attendance_per_exam = []
for exam in exams:
snapshot = snapshots_by_exam.get(exam.id)
if not snapshot:
continue
hall_data = snapshot.hall_data
halls_list = []
for hall_number, hall_info in hall_data.items():
students = []
si_no = 1
for subject, details in hall_info.get("subject_sorted", {}).items():
for student in details.get("students", []):
students.append({
"si_no": si_no,
"name": student.get("name", "N/A"),
"reg_number": student.get("reg_number", "N/A"),
"department": student.get("department", "N/A"),
"subject": subject
})
si_no += 1
halls_list.append({
"hall_number": hall_number,
"students": students
})
attendance_per_exam.append({
"exam": exam,
"halls": halls_list
})
return render(
request,
"attendance_list.html",
{"attendance_per_exam": attendance_per_exam}
)
class DownloadAttendancePDFView(View):
def get(self, request, exam_id, hall_number):
exam = get_object_or_404(Exam, id=exam_id)
snapshot = SeatingSnapshot.objects.filter(exam=exam).last()
if not snapshot:
return HttpResponse("No seating arrangement found", status=404)
hall_data = snapshot.hall_data.get(hall_number)
if not hall_data:
return HttpResponse("Hall not found in seating", status=404)
students = []
sl_no = 1
for subject, details in hall_data.get("subject_sorted", {}).items():
for student in details.get("students", []):
students.append({
"sl_no": sl_no,
"reg_number": student.get("reg_number", "N/A"),
"name": student.get("name", "N/A"),
"department": student.get("department", "N/A"),
})
sl_no += 1
response = HttpResponse(content_type='application/pdf')
response['Content-Disposition'] = (
f'attachment; filename="attendance_{exam.exam_date}_{hall_number}.pdf"'
)
doc = SimpleDocTemplate(response, pagesize=A4, topMargin=100)
elements = []
table_data = [["Sl No", "Register Number", "Student Name", "Department", "Signature"]]
for s in students:
table_data.append([
s["sl_no"],
s["reg_number"],
s["name"],
s["department"],
""
])
table = Table(table_data, colWidths=[50, 120, 180, 100, 100], repeatRows=1)
table.setStyle(TableStyle([
("GRID", (0, 0), (-1, -1), 1, colors.black),
("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
("ALIGN", (0, 0), (-1, 0), "CENTER"),
("ALIGN", (0, 1), (0, -1), "CENTER"),
("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
("FONTSIZE", (0, 0), (-1, -1), 10),
("BOTTOMPADDING", (0, 0), (-1, 0), 10),
]))
elements.append(table)
def add_header(canvas, doc):
canvas.saveState()
canvas.setFont("Helvetica-Bold", 14)
canvas.drawString(180, 800, f"ATTENDANCE LIST - HALL {hall_number}")
canvas.setFont("Helvetica", 10)
canvas.drawString(50, 780, f"Date: {exam.exam_date}")
canvas.drawString(400, 780, f"Session: {exam.session}")
canvas.restoreState()
doc.build(elements, onFirstPage=add_header, onLaterPages=add_header)
return response
@login_required(login_url='/login/')
def create_exam(request):
subjects = list(Subject.objects.all())
halls = list(Hall.objects.all())
# Single query to map subject_id -> departments instead of 1 query per subject
subject_dept_map = defaultdict(set)
for sub_id, dept in Student.objects.filter(subjects__isnull=False).values_list("subjects__id", "department").distinct():
if dept:
subject_dept_map[sub_id].add(dept)
subject_dept_map = {k: list(v) for k, v in subject_dept_map.items()}
hall_list = [
{
"id": hall.id,
"name": hall.hall_number,
"capacity": hall.row * hall.column * 2
}
for hall in halls
]
if request.method == "POST":
exam_date = request.POST.get("exam_date")
session = request.POST.get("session")
subject_ids = [int(sid) for sid in request.POST.getlist("subject_id[]") if sid]
selected_halls = request.POST.getlist("hall_ids[]")
# Single query to get all unique student IDs for selected subjects
unique_student_ids = set(
Student.objects.filter(subjects__id__in=subject_ids).values_list("id", flat=True)
)
total_students = len(unique_student_ids)
selected_hall_objs = list(Hall.objects.filter(id__in=selected_halls))
total_capacity = sum(hall.row * hall.column * 2 for hall in selected_hall_objs)
if total_students > total_capacity:
messages.error(
request,
f"Not enough seats! Students: {total_students}, Capacity: {total_capacity}"
)
return redirect("create_exam")
with transaction.atomic():
exam = Exam.objects.create(
exam_date=exam_date,
session=session
)
subjects_by_id = {s.id: s for s in Subject.objects.filter(id__in=subject_ids)}
exam_subjects_to_create = []
exam_student_ids = set()
for sub_id in subject_ids:
subject = subjects_by_id.get(sub_id)
if not subject:
continue
dept_list = subject_dept_map.get(sub_id, [])
exam_subjects_to_create.append(
ExamSubject(
exam=exam,
subject_code=subject.code,
departments=dept_list
)
)
matching_ids = Student.objects.filter(
subjects=subject,
department__in=dept_list
).values_list("id", flat=True)
exam_student_ids.update(matching_ids)
ExamSubject.objects.bulk_create(exam_subjects_to_create)
ExamStudent.objects.bulk_create(
[ExamStudent(exam=exam, student_id=sid) for sid in exam_student_ids],
ignore_conflicts=True
)
if hasattr(exam, "halls"):
exam.halls.set(selected_hall_objs)
messages.success(request, "Exam created successfully!")
return redirect("exam_list")
return render(request, "create_exam.html", {
"subjects": json.dumps(
[{"id": s.id, "code": s.code} for s in subjects],
cls=DjangoJSONEncoder
),
"subject_dept_map": json.dumps(subject_dept_map, cls=DjangoJSONEncoder),
"halls": json.dumps(hall_list)
})
def reset_student_password(request, pk):
student = get_object_or_404(User, pk=pk)
student.set_password("123456")
student.save()
return redirect('student_list')
@login_required(login_url='/login/')
def exam_list(request):
exams = Exam.objects.prefetch_related('subjects').all().order_by("-exam_date")
return render(request, "exam_list.html", {"exams": exams})
@login_required(login_url='/login/')
def exam_delete(request, pk):
exam = get_object_or_404(Exam, id=pk)
exam.delete()
return redirect("exam_list")
@login_required(login_url='/login/')
def exam_bulk_delete(request):
if request.method == "POST":
exam_ids = request.POST.getlist("exam_ids")
if exam_ids:
Exam.objects.filter(id__in=exam_ids).delete()
return redirect("exam_list")
