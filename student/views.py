# Python stdlib
import math
import random
import string
import csv
from collections import deque, defaultdict

# Django
from django.contrib.auth.decorators import login_required, user_passes_test
from django.utils.decorators import method_decorator
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from .models import Student, Teacher
from django.contrib.auth.models import User, Group
from django.contrib.auth.mixins import LoginRequiredMixin
from .models import SeatingSnapshot, Student, Hall

from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse, reverse_lazy
from django.views import View
from django.views.generic.base import TemplateView
from django.db.models import Q
from django.contrib import messages
from .forms import StudentSignupForm
import json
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
from .forms import csvForm, HallEditForm, StudentForm
from .models import Hall, Student,Exam,ExamSubject,Subject,ExamStudent


# ==================================================
# HELPER FUNCTION (ADD EXACTLY HERE)
# ==================================================

from collections import deque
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

    # shuffle each department
    for dept in dept_map:
        random.shuffle(dept_map[dept])

    # interleave departments
    mixed = []
    while any(dept_map.values()):
        for dept in list(dept_map.keys()):
            if dept_map[dept]:
                mixed.append(dept_map[dept].pop())

    return mixed





















def is_valid(matrix, r, c, dept, rows, cols):
    directions = [(-1,0),(1,0),(0,-1),(0,1)]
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
        password = request.POST.get("password") or "student123"  # default password if empty

        # Check if user already exists
        if User.objects.filter(username=reg_number).exists():
            messages.error(request, "A student with this registration number already exists.")
            return redirect('signup')

        # Create Django user
        user = User.objects.create_user(username=reg_number, password=password, first_name=name)
        user.save()

        # Add to Student group
        student_group, _ = Group.objects.get_or_create(name="Student")
        user.groups.add(student_group)

        # Create Student object
        student = Student.objects.create(user=user, name=name, reg_number=reg_number, department=department)
        student.save()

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

    # Prepare queues
    dept_queues = {
        dept: deque(info["students"])
        for dept, info in department_sorted.items()
        if info["students"]
    }

    benches = []

    # Rotate departments fairly
    while len([d for d in dept_queues if dept_queues[d]]) >= 2:
        active = [d for d in dept_queues if dept_queues[d]]

        d1, d2 = active[0], active[1]

        s1 = dept_queues[d1].popleft()
        s2 = dept_queues[d2].popleft()

        # ✅ DO NOT change seat_number here
        benches.append((s1, s2))

    # Handle leftover students
    remaining = []
    for dept, queue in dept_queues.items():
        while queue:
            remaining.append(queue.popleft())

    # Pair leftovers
    for i in range(0, len(remaining), 2):
        s1 = remaining[i]
        s2 = remaining[i + 1] if i + 1 < len(remaining) else None
        benches.append((s1, s2))

    return benches
def draw_bench(canvas, x, y, w, h, s1, s2):
    bg_color = DEPT_COLORS.get(
        s1["department"] if s1 else None, colors.whitesmoke
    )

    # Bench background
    canvas.setFillColor(bg_color)
    canvas.roundRect(x, y, w, h, 8, fill=1)

    # Border
    canvas.setFillColor(colors.black)
    canvas.setLineWidth(1)
    canvas.roundRect(x, y, w, h, 8)

    # ✅ Better font size for visibility
    canvas.setFont("Helvetica-Bold", 10)

    def safe_text(cx, seat):
        # ✅ Perfect vertical center fix
        center_y = y + (h / 2) - 4   # 🔥 KEY FIX

        if not seat:
            canvas.drawCentredString(cx, center_y, "Empty")
            return

        seat_text = seat["seat_number"]

        # ✅ ONLY seat number (no name logic at all)
        canvas.drawCentredString(cx, center_y, seat_text)

    # ✅ Perfect left & right alignment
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
    """
    Arranges benches row-wise like classroom layout
    """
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

        students = Student.objects.filter(id__in=student_ids)

        for student in students:
            if student.user:
                student.user.delete()  # ✅ cascades to Student

    return redirect("student_list")




@login_required(login_url='/login/')
def hall_bulk_delete(request):
    if request.method == "POST":
        hall_ids = request.POST.getlist('selected_halls')

        if hall_ids:
            ExamHall.objects.filter(id__in=hall_ids).delete()

    return redirect('hall_list')  # use your hall list URL name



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
                next(reader)  # Skip header row
                halls = []
                for row in reader:
                    if len(row) < 6:
                        continue  # Skip malformed rows

                    row_num, col_num, hall_num, dept, max_row, max_col = row[:6]
                    halls.append(Hall(
                        row=row_num,
                        column=col_num,
                        hall_number=hall_num,
                        department=dept,
                        max_row=max_row,
                        max_column=max_col
                    ))

                Hall.objects.bulk_create(halls, ignore_conflicts=True)  # Efficient batch insert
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
        if request.user.is_superuser:
            return redirect('home')
        elif request.user.groups.filter(name="Teacher").exists():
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

            # ✅ Allow superuser
            if user.is_superuser:
                return redirect('home')

            elif user.groups.filter(name="Teacher").exists():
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

    # Check if already approved
    is_approved = ExamStudent.objects.filter(
        exam=exam,
        approved=True
    ).exists()

    if is_approved:
        # ❌ Unapprove
        ExamStudent.objects.filter(exam=exam).update(approved=False)
        messages.warning(request, "Exam unapproved!")
    else:
        # ✅ Approve
        ExamStudent.objects.filter(exam=exam).update(approved=True)
        messages.success(request, "Exam approved successfully!")

    return redirect("exam_list")


@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentDashboardView(View):

    template_name = "student_dashboard.html"

    def get(self, request):

        user = request.user

        try:
            student = Student.objects.get(user=user)
        except Student.DoesNotExist:
            student = None

        exam_details_list = []

        if student:

            approved_exams = ExamStudent.objects.filter(
                student=student,
                approved=True
            ).select_related("exam").order_by("exam__exam_date")

            for exam_student in approved_exams:

                exam = exam_student.exam

                seat_info = None
                subject_code = None

                snapshot = SeatingSnapshot.objects.filter(exam=exam).last()

                if snapshot:

                    hall_data = snapshot.hall_data

                    for hall in hall_data.values():
                        for subject, subject_data in hall.get("subject_sorted", {}).items():

                            for s in subject_data.get("students", []):

                                if str(s.get("reg_number")) == str(student.reg_number):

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

        context = {
            'form': form,
            'page_title': "Update Exam Hall",
            'label': f"Update Details of <b>Hall {instance.hall_number}</b>"
        }
        return render(request, self.template_name, context)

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
        form.action = reverse_lazy('hall_add')   # FIXED

        context = {
            'form': form,
            'page_title': "Add Exam Hall",
            'label': "Add Exam Hall"
        }
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        form = HallEditForm(request.POST)

        if form.is_valid():
            form.save()
            return redirect('hall_list')

        form.action = reverse_lazy('hall_add')   # FIXED
        return render(request, self.template_name, {
            'form': form,
            'page_title': "Add Exam Hall",
            'label': "Add Exam Hall"
        })
@method_decorator(login_required(login_url='/login/'), name='dispatch')
class HallDeleteView(View):
    def get(self, request, *args, **kwargs):
        instance = Hall.objects.get(pk=kwargs['pk'])
        instance.delete()
        return redirect('hall_list')

@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentUploadView(View):
    template_name = 'form.html'

    def get(self, request, *args, **kwargs):
        form = csvForm()
        return render(request, self.template_name, {
            'form': form,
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
            decoded_file = csv_file.read().decode("utf-8")

            # ✅ IMPORTANT FIX: Replace ; with , to normalize file
            decoded_file = decoded_file.replace(";", ",")

            lines = decoded_file.splitlines()

            reader = csv.DictReader(lines)

            # ✅ Clean headers
            reader.fieldnames = [
                field.strip().replace('"', '').replace('#', '')
                for field in reader.fieldnames if field
            ]

            print("HEADERS:", reader.fieldnames)

            students_map = {}

            for row in reader:
                if not row:
                    continue

                # ✅ Clean row safely
                clean_row = {}
                for k, v in row.items():
                    key = k.strip() if isinstance(k, str) else ""

                    if isinstance(v, str):
                        value = v.strip().replace('"', '')
                    else:
                        value = ""

                    clean_row[key] = value

                row = clean_row

                reg_number = row.get("Register No")

                if not reg_number:
                    continue

                reg_number = reg_number.strip()

                if reg_number not in students_map:
                    students_map[reg_number] = {
                        "name": row.get("Student Name", ""),
                        "department": row.get("Branch", ""),
                        "institution": row.get("Institution of Study", ""),
                        "semester": row.get("Semester") or None,
                        "type": row.get("Type") or "R",
                        "subjects": set()
                    }

                # ✅ Collect subjects
                for i in range(1, 14):
                    sub_code = row.get(f"Sub{i}")
                    if sub_code:
                        sub_code = sub_code.strip()
                        if sub_code:
                            students_map[reg_number]["subjects"].add(sub_code)

            print("DEBUG → Students found:", len(students_map))

            # ❗ If still 0 → file issue
            if not students_map:
                messages.error(request, "No valid student data found in CSV.")
                return render(request, self.template_name, {'form': form})

            # ✅ SAVE TO DB
            student_group, _ = Group.objects.get_or_create(name="Student")

            for reg_number, data in students_map.items():

                user, created = User.objects.get_or_create(username=reg_number)

                if created:
                    user.set_password("student123")
                    user.first_name = data["name"]
                    user.save()
                    user.groups.add(student_group)

                student, _ = Student.objects.update_or_create(
                    reg_number=reg_number,
                    defaults={
                        "name": data["name"],
                        "department": data["department"],
                        "institution": data["institution"],
                        "semester": data["semester"],
                        "type": data["type"],
                        "user": user
                    }
                )

                for sub_code in data["subjects"]:
                    subject, _ = Subject.objects.get_or_create(code=sub_code)

                    # ✅ SAFE JSON/list handling
                    if data["department"] not in (subject.departments or []):
                        subject.departments = (subject.departments or []) + [data["department"]]
                        subject.save()

                    student.subjects.add(subject)

            messages.success(request, "Students uploaded successfully!")
            return redirect('student_list')

        except Exception as e:
            print("ERROR:", e)
            form.add_error(None, f"Error processing file: {e}")

        return render(request, self.template_name, {'form': form})

@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentListView(View):
    template_name = 'student_list.html'

    def get(self, request, *args, **kwargs):
        query = request.GET.get('q', '').strip()

        students = Student.objects.all().order_by('-pk')

        if query:
            students = students.filter(
                Q(name__icontains=query) |
                Q(reg_number__icontains=query) |
                Q(department__icontains=query)
            )

        return render(request, self.template_name, {
            'student_list': students,
            'query': query,   # ✅ THIS FIXES THE ERROR
        })

@method_decorator(login_required(login_url='/login/'), name='dispatch')
class StudentEditView(View):
    template_name = 'form.html'

    def get(self, request, *args, **kwargs):
        student = get_object_or_404(Student, pk=kwargs['pk'])
        form = StudentForm(instance=student)
        form.action = reverse('student_edit', kwargs={'pk': student.pk})

        context = {
            'form': form,
            'page_title': "Update Student",
            'label': f"Update Details of <b>{student.name}</b>"
        }
        return render(request, self.template_name, context)

    def post(self, request, *args, **kwargs):
        student = get_object_or_404(Student, pk=kwargs['pk'])
        old_reg_number = student.reg_number  # 🔹 Store old reg no

        form = StudentForm(request.POST, instance=student)

        if form.is_valid():
            student = form.save(commit=False)
            student.save()
            form.save_m2m()   # ✅ REQUIRED for subjects

            if hasattr(student, "user") and student.user:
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

        # ✅ Delete USER → Student auto-deleted
        student.user.delete()

        return redirect('student_list')


def mix_students(student_data):
    """
    Mix students by subject so same subject
    students don't cluster together.
    """

    subjects = defaultdict(list)

    for s in student_data:
        subjects[s["subject_code"]].append(s)

    # Shuffle inside each subject
    for subject in subjects:
        random.shuffle(subjects[subject])

    # Shuffle subject order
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

        # Collect students based on exam subjects
        for exam_subject in exam.subjects.all():

            students = Student.objects.filter(
                department__in=exam_subject.departments
            ).values(
                "name",
                "reg_number",
                "department"
            )

            for s in students:
                student_data.append({
                    "name": s["name"],
                    "reg_number": s["reg_number"],
                    "department": s["department"],
                    "subject_code": exam_subject.subject_code
                })

        # Remove duplicate students
        seen = set()
        filtered_students = []

        for s in student_data:
            if s["reg_number"] not in seen:
                filtered_students.append(s)
                seen.add(s["reg_number"])

        student_data = filtered_students

        # 🔹 Shuffle and mix students by subject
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

        SeatingSnapshot.objects.create(
            exam=exam,
            hall_data=hall_data
        )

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

            # Delete old seating
            SeatingSnapshot.objects.filter(exam=exam).delete()

            # Generate new shuffled seating
            hall_data = self.generate_seating(exam)

            SeatingSnapshot.objects.create(
                exam=exam,
                hall_data=hall_data
            )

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

        styles = getSampleStyleSheet()

        # Title
        elements.append(
            Paragraph(
                "<b>EXAM SEATING ARRANGEMENT</b>",
                ParagraphStyle(
                    "Title",
                    fontSize=20,
                    alignment=1,
                    spaceAfter=20
                )
            )
        )

        # Exam Details
        elements.append(
            Paragraph(
                f"<b>Date :</b> {exam.exam_date} &nbsp;&nbsp;&nbsp;&nbsp; <b>Session :</b> {exam.session}",
                ParagraphStyle("info", fontSize=12, alignment=1, spaceAfter=20)
            )
        )

        for hall in hall_data.values():

            elements.append(Spacer(1,20))

            # Hall Heading
            elements.append(
                Paragraph(
                    f"<b>Hall : {hall['name']}</b>",
                    ParagraphStyle(
                        "hall",
                        fontSize=14,
                        spaceAfter=10
                    )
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

            table = Table(
                table_data,
                colWidths=[70,150,220,120],
                repeatRows=1
            )

            table.setStyle(TableStyle([
                ("GRID",(0,0),(-1,-1),1,colors.black),
                ("BACKGROUND",(0,0),(-1,0),colors.lightgrey),
                ("ALIGN",(0,0),(-1,0),"CENTER"),
                ("ALIGN",(0,1),(0,-1),"CENTER"),
                ("FONT",(0,0),(-1,0),"Helvetica-Bold"),
                ("BOTTOMPADDING",(0,0),(-1,0),10),
                ("FONTSIZE",(0,0),(-1,-1),10)
            ]))

            elements.append(table)

            # Total Students
            elements.append(Spacer(1,10))

            elements.append(
                Paragraph(
                    f"<b>Total Students : {student_count}</b>",
                    ParagraphStyle("count", fontSize=11)
                )
            )

        doc.build(elements)

        return response




@method_decorator(login_required(login_url='/login/'), name='dispatch')
class DownloadClassPDFView(View):
    def get(self, request, *args, **kwargs):

        # ✅ Ensure hall_data exists
        hall_data = request.session.get("hall_data")

        if not hall_data:
            seating_view = SeatingArrangementView()
            exam = Exam.objects.last()
            hall_data = seating_view.generate_seating(exam)
            request.session["hall_data"] = hall_data

        if not hall_data:
            return HttpResponse("No classroom seating data available", status=400)

        response = HttpResponse(content_type="application/pdf")
        response["Content-Disposition"] = (
            'attachment; filename="Classroom_Seating_Layout.pdf"'
        )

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
            # ✅ Assign S1, S2, S3...
            for index, student in enumerate(all_students, start=1):
                student["seat_number"] = f"S{index}"

            # Group by department (required for your function)
            department_sorted = {}
            for s in all_students:
                dept = s["department"]
                department_sorted.setdefault(dept, {"students": []})
                department_sorted[dept]["students"].append(s)

            benches = create_benches(department_sorted)

            hall_obj = Hall.objects.get(hall_number=hall["name"])
            benches_per_row = hall_obj.column // 2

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

        exams = Exam.objects.all().order_by("-exam_date", "session")

        attendance_per_exam = []

        for exam in exams:

            snapshot = SeatingSnapshot.objects.filter(exam=exam).last()
            if not snapshot:
                continue  # Skip exams with no seating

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

        # ✅ Get latest seating snapshot
        snapshot = SeatingSnapshot.objects.filter(exam=exam).last()

        if not snapshot:
            return HttpResponse("No seating arrangement found", status=404)

        hall_data = snapshot.hall_data.get(hall_number)

        if not hall_data:
            return HttpResponse("Hall not found in seating", status=404)

        # ✅ Extract students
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

        # ✅ Create response
        response = HttpResponse(content_type='application/pdf')
        response['Content-Disposition'] = (
            f'attachment; filename="attendance_{exam.exam_date}_{hall_number}.pdf"'
        )

        # ✅ Document with top margin for header space
        doc = SimpleDocTemplate(response, pagesize=A4, topMargin=100)

        elements = []
        styles = getSampleStyleSheet()

        # ❌ NO title/date here (we draw it on every page)

        # ✅ Table Data
        table_data = [["Sl No", "Register Number", "Student Name", "Department", "Signature"]]

        for s in students:
            table_data.append([
                s["sl_no"],
                s["reg_number"],
                s["name"],
                s["department"],
                ""
            ])

        # ✅ Table with repeating header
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

        # ✅ Header function INSIDE view
        def add_header(canvas, doc):
            canvas.saveState()

            # Title
            canvas.setFont("Helvetica-Bold", 14)
            canvas.drawString(180, 800, f"ATTENDANCE LIST - HALL {hall_number}")

            # Exam details
            canvas.setFont("Helvetica", 10)
            canvas.drawString(50, 780, f"Date: {exam.exam_date}")
            canvas.drawString(400, 780, f"Session: {exam.session}")

            canvas.restoreState()

        # ✅ Build PDF with header on every page
        doc.build(elements, onFirstPage=add_header, onLaterPages=add_header)

        return response






@login_required(login_url='/login/')
def create_exam(request):
    subjects = Subject.objects.all()
    halls = Hall.objects.all()

    # ✅ Build mapping: subject_id → departments
    subject_dept_map = {}

    for subject in subjects:
        departments = Student.objects.filter(
            subjects=subject
        ).values_list("department", flat=True).distinct()

        subject_dept_map[subject.id] = list(departments)

    # ✅ Prepare halls with capacity
    hall_list = []
    for hall in halls:
        capacity = hall.row * hall.column * 2
        hall_list.append({
            "id": hall.id,
            "name": hall.hall_number,
            "capacity": capacity
        })

    if request.method == "POST":
        exam_date = request.POST.get("exam_date")
        session = request.POST.get("session")

        subject_ids = request.POST.getlist("subject_id[]")
        selected_halls = request.POST.getlist("hall_ids[]")

        # ✅ Calculate UNIQUE students
        selected_students = set()

        for sub_id in subject_ids:
            if not sub_id:
                continue

            students = Student.objects.filter(subjects__id=sub_id)

            for s in students:
                selected_students.add(s.id)

        total_students = len(selected_students)

        # ✅ Calculate total capacity
        total_capacity = 0
        selected_hall_objs = Hall.objects.filter(id__in=selected_halls)

        for hall in selected_hall_objs:
            total_capacity += hall.row * hall.column * 2

        # ❌ BLOCK if capacity insufficient
        if total_students > total_capacity:
            messages.error(
                request,
                f"Not enough seats! Students: {total_students}, Capacity: {total_capacity}"
            )
            return redirect("create_exam")

        # ✅ ORIGINAL LOGIC (UNCHANGED)
        exam = Exam.objects.create(
            exam_date=exam_date,
            session=session
        )

        for sub_id in subject_ids:
            if not sub_id:
                continue

            subject = Subject.objects.get(id=sub_id)

            dept_list = subject_dept_map.get(int(sub_id), [])

            ExamSubject.objects.create(
                exam=exam,
                subject_code=subject.code,
                departments=dept_list
            )

            students = Student.objects.filter(
                subjects=subject,
                department__in=dept_list
            )

            for student in students:
                ExamStudent.objects.get_or_create(
                    exam=exam,
                    student=student
                )

        # ✅ Save selected halls (only if field exists)
        if hasattr(exam, "halls"):
            exam.halls.set(selected_hall_objs)

        messages.success(request, "Exam created successfully!")
        return redirect("exam_list")

    return render(request, "create_exam.html", {
        "subjects": json.dumps([
            {"id": s.id, "code": s.code}
            for s in Subject.objects.all()
        ], cls=DjangoJSONEncoder),

        "subject_dept_map": json.dumps(subject_dept_map, cls=DjangoJSONEncoder),

        "halls": json.dumps(hall_list)  # ✅ send halls
    })



def reset_student_password(request, pk):
    student = User.objects.get(pk=pk)

    student.set_password("123456")
    student.save()

    return redirect('student_list')


@login_required(login_url='/login/')
def exam_list(request):
    exams = Exam.objects.all().order_by("-exam_date")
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

        Exam.objects.filter(id__in=exam_ids).delete()

    return redirect("exam_list")