import random


def is_valid(matrix, row, col, subject, rows, cols):
    """
    Prevent students of the same subject
    sitting next to each other (left/right/up/down)
    """

    # Up
    if row > 0 and matrix[row-1][col] and matrix[row-1][col]["subject_code"] == subject:
        return False

    # Down
    if row < rows-1 and matrix[row+1][col] and matrix[row+1][col]["subject_code"] == subject:
        return False

    # Left
    if col > 0 and matrix[row][col-1] and matrix[row][col-1]["subject_code"] == subject:
        return False

    # Right
    if col < cols-1 and matrix[row][col+1] and matrix[row][col+1]["subject_code"] == subject:
        return False

    return True


def fill_matrix(rows, cols, student_data):
    """
    Fill classroom matrix with students.
    Students are already shuffled before entering this function.
    """

    matrix = [[None for _ in range(cols)] for _ in range(rows)]

    students = student_data[:]
    seat_no = 1

    for r in range(rows):

        # Zig-zag pattern (prevents clustering)
        if r % 2 == 0:
            col_range = range(cols)
        else:
            col_range = range(cols - 1, -1, -1)

        for c in col_range:

            placed = False

            for i, student in enumerate(students):

                subject = student["subject_code"]

                if is_valid(matrix, r, c, subject, rows, cols):

                    matrix[r][c] = {
                        "seat_number": f"S{seat_no}",
                        "name": student["name"],
                        "reg_number": student["reg_number"],
                        "department": student["department"],
                        "subject_code": student["subject_code"]
                    }

                    seat_no += 1
                    students.pop(i)
                    placed = True
                    break

            # If no valid placement found
            if not placed and students:

                student = students.pop(0)

                matrix[r][c] = {
                    "seat_number": f"S{seat_no}",
                    "name": student["name"],
                    "reg_number": student["reg_number"],
                    "department": student["department"],
                    "subject_code": student["subject_code"]
                }

                seat_no += 1

            if not students:
                return matrix

    return matrix