import string
from collections import defaultdict

def generate_seating(rows, cols, students):
    total_seats = rows * cols
    if len(students) > total_seats:
        raise ValueError("Not enough seats for all students")

    dept_groups = defaultdict(list)
    for s in students:
        dept_groups[s["department"]].append(s)

    departments = list(dept_groups.keys())
    dept_labels = dict(zip(departments, string.ascii_uppercase))

    ordered_students = []
    while any(dept_groups.values()):
        for dept in departments:
            if dept_groups[dept]:
                ordered_students.append(dept_groups[dept].pop(0))

    matrix = [[None for _ in range(cols)] for _ in range(rows)]
    dept_count = defaultdict(int)

    idx = 0
    for r in range(rows):
        for c in range(cols):
            student = ordered_students[idx]
            dept = student["department"]
            dept_count[dept] += 1

            matrix[r][c] = {
                "seat_number": f"{dept_labels[dept]}{dept_count[dept]}",
                "name": student["name"],
                "reg_number": student["reg_number"],
                "department": dept
            }
            idx += 1

    return matrix


def format_for_pdf(matrix, hall_name):
    department_sorted = defaultdict(lambda: {"students": []})

    for row in matrix:
        for seat in row:
            department_sorted[seat["department"]]["students"].append(seat)

    return {
        "name": hall_name,
        "department_sorted": dict(department_sorted)
    }
