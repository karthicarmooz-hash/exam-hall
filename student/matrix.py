from collections import defaultdict, deque
import random


def is_valid(matrix, row, col, subject, rows, cols):
    """
    Prevent students of the same subject
    sitting next to each other (left/right/up/down)
    """
    if row > 0 and matrix[row - 1][col] and matrix[row - 1][col]["subject_code"] == subject:
        return False
    if row < rows - 1 and matrix[row + 1][col] and matrix[row + 1][col]["subject_code"] == subject:
        return False
    if col > 0 and matrix[row][col - 1] and matrix[row][col - 1]["subject_code"] == subject:
        return False
    if col < cols - 1 and matrix[row][col + 1] and matrix[row][col + 1]["subject_code"] == subject:
        return False
    return True


def fill_matrix(rows, cols, student_data):
    """
    Fill classroom matrix with students in O(N) time using subject queues.
    """
    matrix = [[None for _ in range(cols)] for _ in range(rows)]
    if not student_data:
        return matrix

    buckets = defaultdict(deque)
    for s in student_data:
        buckets[s["subject_code"]].append(s)

    subject_order = list(buckets.keys())
    seat_no = 1
    total_remaining = len(student_data)

    for r in range(rows):
        col_range = range(cols) if r % 2 == 0 else range(cols - 1, -1, -1)

        for c in col_range:
            if total_remaining == 0:
                return matrix

            chosen_student = None

            # Pick from the subject with the most remaining students that is valid for this seat
            subject_order.sort(key=lambda subj: len(buckets[subj]), reverse=True)

            for subj in subject_order:
                if buckets[subj] and is_valid(matrix, r, c, subj, rows, cols):
                    chosen_student = buckets[subj].popleft()
                    break

            # Fallback if no valid placement exists
            if chosen_student is None:
                for subj in subject_order:
                    if buckets[subj]:
                        chosen_student = buckets[subj].popleft()
                        break

            matrix[r][c] = {
                "seat_number": f"S{seat_no}",
                "name": chosen_student["name"],
                "reg_number": chosen_student["reg_number"],
                "department": chosen_student["department"],
                "subject_code": chosen_student["subject_code"],
            }
            seat_no += 1
            total_remaining -= 1

    return matrix
