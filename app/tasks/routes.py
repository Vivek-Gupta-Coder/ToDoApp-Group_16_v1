"""Tasks blueprint routes implementation."""
from datetime import datetime
from flask import request, jsonify, session
import MySQLdb

from . import tasks_bp
from ..database import get_db

ALLOWED_STATUSES = {"pending", "in_progress", "completed"}
ALLOWED_PRIORITIES = {"low", "medium", "high"}


def format_subtask(subtask):
    """Format subtask record for JSON response."""
    return {
        "id": subtask["id"],
        "task_id": subtask["task_id"],
        "title": subtask["title"],
        "is_done": bool(subtask["is_done"]),
    }


def format_task(task, subtasks=None):
    """Format task record for JSON response."""
    due_date = task.get("due_date")
    if due_date is not None:
        if hasattr(due_date, "isoformat"):
            due_date = due_date.isoformat()
        else:
            due_date = str(due_date)

    return {
        "id": task["id"],
        "user_id": task["user_id"],
        "title": task["title"],
        "description": task["description"],
        "status": task["status"],
        "priority": task["priority"],
        "due_date": due_date,
        "subtasks": subtasks if subtasks is not None else [],
    }


def get_subtasks_map(cursor, task_ids):
    """Fetch subtasks grouped by task_id for a list of task IDs."""
    if not task_ids:
        return {}

    placeholders = ", ".join(["%s"] * len(task_ids))
    cursor.execute(
        f"""
        SELECT id, task_id, title, is_done
        FROM subtasks
        WHERE task_id IN ({placeholders})
        ORDER BY id ASC
        """,
        tuple(task_ids),
    )
    rows = cursor.fetchall()

    subtasks_by_task = {}
    for row in rows:
        subtasks_by_task.setdefault(row["task_id"], []).append(format_subtask(row))
    return subtasks_by_task


def parse_and_validate_due_date(due_date_raw):
    """Validate and return YYYY-MM-DD or None, or raise ValueError."""
    if due_date_raw is None or due_date_raw == "":
        return None
    if isinstance(due_date_raw, str):
        due_date_str = due_date_raw.strip()
        if not due_date_str:
            return None
        # Strict validation of YYYY-MM-DD
        datetime.strptime(due_date_str, "%Y-%m-%d")
        return due_date_str
    raise ValueError("Invalid due_date format. Must be YYYY-MM-DD or null.")


@tasks_bp.route("", methods=["GET"])
@tasks_bp.route("/", methods=["GET"])
def get_tasks():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    db = get_db()
    cursor = db.cursor()

    try:
        scope = request.args.get("scope")
        if scope == "all":
            # Check if user is admin
            cursor.execute("SELECT role FROM users WHERE id = %s", (user_id,))
            user = cursor.fetchone()
            if not user or user.get("role") != "admin":
                return jsonify({"error": "Admin access required"}), 403

            cursor.execute(
                """
                SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
                FROM tasks
                ORDER BY id ASC
                """
            )
        else:
            cursor.execute(
                """
                SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
                FROM tasks
                WHERE user_id = %s
                ORDER BY id ASC
                """,
                (user_id,),
            )

        rows = cursor.fetchall()
        task_ids = [row["id"] for row in rows]
        subtasks_map = get_subtasks_map(cursor, task_ids)

        tasks = [format_task(row, subtasks_map.get(row["id"], [])) for row in rows]
        return jsonify({"tasks": tasks}), 200

    finally:
        cursor.close()


@tasks_bp.route("", methods=["POST"])
@tasks_bp.route("/", methods=["POST"])
def create_task():
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Invalid JSON body"}), 400

    title_raw = data.get("title")
    if title_raw is None or not isinstance(title_raw, str):
        return jsonify({"error": "Title is required"}), 400

    title = title_raw.strip()
    if not (1 <= len(title) <= 200):
        return jsonify({"error": "Title must be between 1 and 200 characters"}), 400

    description = data.get("description")
    if description is not None and not isinstance(description, str):
        return jsonify({"error": "Description must be a string or null"}), 400

    status = data.get("status", "pending")
    if status not in ALLOWED_STATUSES:
        return jsonify({"error": f"Status must be one of {sorted(ALLOWED_STATUSES)}"}), 400

    priority = data.get("priority", "medium")
    if priority not in ALLOWED_PRIORITIES:
        return jsonify({"error": f"Priority must be one of {sorted(ALLOWED_PRIORITIES)}"}), 400

    try:
        due_date = parse_and_validate_due_date(data.get("due_date"))
    except ValueError:
        return jsonify({"error": "due_date must be formatted as YYYY-MM-DD or null"}), 400

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute(
            """
            INSERT INTO tasks (user_id, title, description, status, priority, due_date)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (user_id, title, description, status, priority, due_date),
        )
        db.commit()
        new_task_id = cursor.lastrowid

        cursor.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
            FROM tasks
            WHERE id = %s
            """,
            (new_task_id,),
        )
        task = cursor.fetchone()
        return jsonify({"task": format_task(task, [])}), 201

    finally:
        cursor.close()


@tasks_bp.route("/<int:task_id>", methods=["PATCH", "PUT"])
def update_task(task_id):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Invalid JSON body"}), 400

    db = get_db()
    cursor = db.cursor()

    try:
        # Check if task exists and belongs to the user
        cursor.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date
            FROM tasks
            WHERE id = %s
            """,
            (task_id,),
        )
        existing_task = cursor.fetchone()
        if not existing_task or existing_task["user_id"] != user_id:
            return jsonify({"error": "Task not found"}), 404

        fields_to_update = []
        params = []

        if "title" in data:
            title_raw = data.get("title")
            if title_raw is None or not isinstance(title_raw, str):
                return jsonify({"error": "Title must be a non-empty string"}), 400
            title = title_raw.strip()
            if not (1 <= len(title) <= 200):
                return jsonify({"error": "Title must be between 1 and 200 characters"}), 400
            fields_to_update.append("title = %s")
            params.append(title)

        if "description" in data:
            description = data.get("description")
            if description is not None and not isinstance(description, str):
                return jsonify({"error": "Description must be a string or null"}), 400
            fields_to_update.append("description = %s")
            params.append(description)

        if "status" in data:
            status = data.get("status")
            if status not in ALLOWED_STATUSES:
                return jsonify({"error": f"Status must be one of {sorted(ALLOWED_STATUSES)}"}), 400
            fields_to_update.append("status = %s")
            params.append(status)

        if "priority" in data:
            priority = data.get("priority")
            if priority not in ALLOWED_PRIORITIES:
                return jsonify({"error": f"Priority must be one of {sorted(ALLOWED_PRIORITIES)}"}), 400
            fields_to_update.append("priority = %s")
            params.append(priority)

        if "due_date" in data:
            try:
                due_date = parse_and_validate_due_date(data.get("due_date"))
            except ValueError:
                return jsonify({"error": "due_date must be formatted as YYYY-MM-DD or null"}), 400
            fields_to_update.append("due_date = %s")
            params.append(due_date)

        if fields_to_update:
            sql = f"UPDATE tasks SET {', '.join(fields_to_update)} WHERE id = %s AND user_id = %s"
            params.extend([task_id, user_id])
            cursor.execute(sql, tuple(params))
            db.commit()

        cursor.execute(
            """
            SELECT id, user_id, title, description, status, priority, due_date, created_at, updated_at
            FROM tasks
            WHERE id = %s
            """,
            (task_id,),
        )
        updated_task = cursor.fetchone()
        subtasks_map = get_subtasks_map(cursor, [task_id])
        return jsonify({"task": format_task(updated_task, subtasks_map.get(task_id, []))}), 200

    finally:
        cursor.close()


@tasks_bp.route("/<int:task_id>", methods=["DELETE"])
def delete_task(task_id):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute("SELECT id, user_id FROM tasks WHERE id = %s", (task_id,))
        task = cursor.fetchone()
        if not task or task["user_id"] != user_id:
            return jsonify({"error": "Task not found"}), 404

        cursor.execute("DELETE FROM tasks WHERE id = %s AND user_id = %s", (task_id, user_id))
        db.commit()
        return "", 204

    finally:
        cursor.close()


# -------------------------
# SUBTASKS ENDPOINTS
# -------------------------

@tasks_bp.route("/<int:task_id>/subtasks", methods=["POST"])
def create_subtask(task_id):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Invalid JSON body"}), 400

    title_raw = data.get("title")
    if title_raw is None or not isinstance(title_raw, str):
        return jsonify({"error": "Subtask title is required"}), 400

    title = title_raw.strip()
    if not (1 <= len(title) <= 150):
        return jsonify({"error": "Subtask title must be between 1 and 150 characters"}), 400

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute("SELECT id, user_id FROM tasks WHERE id = %s", (task_id,))
        task = cursor.fetchone()
        if not task or task["user_id"] != user_id:
            return jsonify({"error": "Task not found"}), 404

        cursor.execute(
            """
            INSERT INTO subtasks (task_id, title, is_done)
            VALUES (%s, %s, 0)
            """,
            (task_id, title),
        )
        db.commit()
        new_subtask_id = cursor.lastrowid

        cursor.execute(
            """
            SELECT id, task_id, title, is_done
            FROM subtasks
            WHERE id = %s
            """,
            (new_subtask_id,),
        )
        subtask = cursor.fetchone()
        return jsonify({"subtask": format_subtask(subtask)}), 201

    finally:
        cursor.close()


@tasks_bp.route("/<int:task_id>/subtasks/<int:subtask_id>", methods=["PATCH", "PUT"])
def update_subtask(task_id, subtask_id):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    data = request.get_json(silent=True)
    if data is None:
        return jsonify({"error": "Invalid JSON body"}), 400

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute(
            """
            SELECT s.id, s.task_id, s.title, s.is_done
            FROM subtasks s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = %s AND s.task_id = %s AND t.user_id = %s
            """,
            (subtask_id, task_id, user_id),
        )
        existing = cursor.fetchone()
        if not existing:
            return jsonify({"error": "Subtask not found"}), 404

        fields = []
        params = []

        if "title" in data:
            title_raw = data.get("title")
            if not isinstance(title_raw, str) or not (1 <= len(title_raw.strip()) <= 150):
                return jsonify({"error": "Subtask title must be 1-150 characters"}), 400
            fields.append("title = %s")
            params.append(title_raw.strip())

        if "is_done" in data:
            is_done = 1 if bool(data.get("is_done")) else 0
            fields.append("is_done = %s")
            params.append(is_done)

        if fields:
            sql = f"UPDATE subtasks SET {', '.join(fields)} WHERE id = %s AND task_id = %s"
            params.extend([subtask_id, task_id])
            cursor.execute(sql, tuple(params))
            db.commit()

        cursor.execute(
            """
            SELECT id, task_id, title, is_done
            FROM subtasks
            WHERE id = %s
            """,
            (subtask_id,),
        )
        updated = cursor.fetchone()
        return jsonify({"subtask": format_subtask(updated)}), 200

    finally:
        cursor.close()


@tasks_bp.route("/<int:task_id>/subtasks/<int:subtask_id>", methods=["DELETE"])
def delete_subtask(task_id, subtask_id):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"error": "Not logged in"}), 401

    db = get_db()
    cursor = db.cursor()

    try:
        cursor.execute(
            """
            SELECT s.id
            FROM subtasks s
            JOIN tasks t ON s.task_id = t.id
            WHERE s.id = %s AND s.task_id = %s AND t.user_id = %s
            """,
            (subtask_id, task_id, user_id),
        )
        if not cursor.fetchone():
            return jsonify({"error": "Subtask not found"}), 404

        cursor.execute(
            "DELETE FROM subtasks WHERE id = %s AND task_id = %s",
            (subtask_id, task_id),
        )
        db.commit()
        return "", 204

    finally:
        cursor.close()