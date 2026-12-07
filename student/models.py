from django.db import models
from django.contrib.auth.models import User, Group
from django.db.models.signals import post_save
from django.dispatch import receiver


# -------------------
# STUDENT MODEL
# -------------------

# models.py
# models.py
class Student(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, null=True, blank=True)
    reg_number = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=50)
    department = models.CharField(max_length=50)
    institution = models.CharField(max_length=255, blank=True, null=True)
    semester = models.IntegerField(blank=True, null=True)
    type = models.CharField(
        max_length=2, 
        choices=(('R', 'Regular'), ('S', 'Supplementary')),
        blank=True,
        null=True
    )
    subjects = models.ManyToManyField('Subject', blank=True)

    def __str__(self):
        return f"{self.name} ({self.reg_number})"
    

class Subject(models.Model):
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=100, blank=True)
    departments = models.JSONField(default=list)  # Departments offering this subject

    def __str__(self):
        return self.code


# -------------------
# HALL MODEL
# -------------------

class Hall(models.Model):
    hall_number = models.CharField(max_length=50)
    row = models.IntegerField()
    column = models.IntegerField()
    department = models.CharField(max_length=50)
    max_row = models.IntegerField()
    max_column = models.IntegerField()

    @property
    def no_of_seat(self):
        return self.row * self.column * 2

    def __str__(self):
        return self.hall_number


# -------------------
# SEAT ALLOCATION
# -------------------

class SeatAllocation(models.Model):
    student = models.OneToOneField(Student, on_delete=models.CASCADE)
    hall = models.ForeignKey(Hall, on_delete=models.CASCADE)
    seat_number = models.CharField(max_length=20)

    class Meta:
        unique_together = ('hall', 'seat_number')

    def __str__(self):
        return f"{self.student} - {self.hall} - {self.seat_number}"


# -------------------
# TEACHER MODEL
# -------------------

class Teacher(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    department = models.CharField(max_length=100)

    def __str__(self):
        return self.user.username


# -------------------
# EXAM MODEL
# -------------------

class Exam(models.Model):

    exam_date = models.DateField()

    SESSION_CHOICES = (
        ("FN", "Forenoon"),
        ("AN", "Afternoon"),
    )

    session = models.CharField(max_length=2, choices=SESSION_CHOICES)

    def __str__(self):
        return f"{self.exam_date} {self.session}"




class ExamSubject(models.Model):

    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name="subjects"
    )

    subject_code = models.CharField(max_length=20)

    departments = models.JSONField()

    def __str__(self):
        return f"{self.subject_code} - {self.exam}"


# -------------------
# EXAM STUDENT
# -------------------

class ExamStudent(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE)
    student = models.ForeignKey(Student, on_delete=models.CASCADE)

    approved = models.BooleanField(default=False)  # ✅ ADD THIS

    class Meta:
        unique_together = ('exam', 'student')

    def __str__(self):
        return f"{self.exam} - {self.student} - {'Approved' if self.approved else 'Pending'}"


# -------------------
# SEATING SNAPSHOT
# -------------------

class SeatingSnapshot(models.Model):
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE)
    hall_data = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Snapshot - {self.exam}"


# -------------------
# SIGNALS
# -------------------

@receiver(post_save, sender=User)
def create_student_record(sender, instance, created, **kwargs):
    if created and instance.groups.filter(name='Student').exists():
        Student.objects.get_or_create(
            user=instance,
            defaults={
                "name": instance.username,
                "reg_number": f"TEMP-{instance.id}",
                "department": "CSE"
            }
        )