"""Server-rendered web UI: landing, auth pages and task management pages.

The API keeps its Bearer-token contract untouched; these pages instead store
the same JWT pair in HttpOnly cookies and reuse the existing service layer, so
both surfaces share one business logic and one set of rules.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import Enum
from functools import wraps

from flask import (
    Blueprint,
    after_this_request,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from marshmallow import ValidationError

from app.exceptions import InvalidTokenError, NotFoundError, ServiceError
from app.extensions import db, limiter
from app.models import Priority, Status, Task, User
from app.schemas import LoginSchema, RegisterSchema
from app.schemas.task import SORT_CHOICES, TaskCreateSchema, TaskUpdateSchema
from app.services import auth_service, task_service, token_service

pages_bp = Blueprint("pages", __name__)

# App-specific cookie names: cookies are shared per host across ports, so a
# generic name could collide with another localhost app.
ACCESS_COOKIE = "tm_access_token"
REFRESH_COOKIE = "tm_refresh_token"
PAGE_SIZE = 10

SORT_LABELS = {
    "-created_at": "Newest first",
    "created_at": "Oldest first",
    "-updated_at": "Recently updated",
    "updated_at": "Least recently updated",
    "-due_date": "Due date (latest first)",
    "due_date": "Due date (soonest first)",
    "priority": "Priority (urgent first)",
    "-priority": "Priority (low first)",
}


# --------------------------------------------------------------------------- #
# Cookie-based authentication
# --------------------------------------------------------------------------- #


def _set_cookie(response, name: str, token: str, lifetime: timedelta) -> None:
    response.set_cookie(
        name,
        token,
        max_age=int(lifetime.total_seconds()),
        httponly=True,
        samesite="Lax",
        secure=request.is_secure,
        path="/",
    )


def _set_access_cookie(response, token: str) -> None:
    _set_cookie(response, ACCESS_COOKIE, token, current_app.config["JWT_ACCESS_TOKEN_LIFETIME"])


def _set_refresh_cookie(response, token: str) -> None:
    _set_cookie(response, REFRESH_COOKIE, token, current_app.config["JWT_REFRESH_TOKEN_LIFETIME"])


def _set_auth_cookies(response, tokens: dict) -> None:
    """Store the token pair in HttpOnly cookies so page scripts can't read them."""
    _set_access_cookie(response, tokens["access_token"])
    _set_refresh_cookie(response, tokens["refresh_token"])


def _clear_auth_cookies(response) -> None:
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/")


def _expire_cookies_on_response() -> None:
    """Schedule both auth cookies for deletion on the outgoing response."""

    @after_this_request
    def _delete(response):
        _clear_auth_cookies(response)
        return response


def _user_from_access(token: str | None) -> User | None:
    """Resolve an access token to a user, or None when missing/broken/deleted."""
    if not token:
        return None
    try:
        payload = token_service.decode_token(token, token_service.TOKEN_TYPE_ACCESS)
        return db.session.get(User, int(payload["sub"]))
    except (InvalidTokenError, ValueError, TypeError):
        return None


@pages_bp.before_request
def _load_current_user() -> None:
    """Resolve the logged-in user from cookies, refreshing an expired access token."""
    g.current_user = _user_from_access(request.cookies.get(ACCESS_COOKIE))
    if g.current_user is not None:
        return

    refresh = request.cookies.get(REFRESH_COOKIE)
    tokens = None
    if refresh:
        try:
            tokens = auth_service.refresh_access_token(refresh)
        except ServiceError:  # InvalidTokenError: expired, tampered or wrong type
            tokens = None

    if tokens is not None:
        user = _user_from_access(tokens["access_token"])
        if user is not None:
            g.current_user = user

            @after_this_request
            def _rotate_cookies(response):
                # refresh_access_token() only mints a new access token; keep the
                # still-valid refresh cookie and slide its expiry.
                _set_access_cookie(response, tokens["access_token"])
                _set_refresh_cookie(response, refresh)
                return response

            return

    # Nothing usable left: drop stale cookies so the browser stops sending them.
    if request.cookies.get(ACCESS_COOKIE) or refresh:
        _expire_cookies_on_response()


def login_required(view):
    """Send anonymous visitors to the login page (pages use cookies, not headers)."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        if g.get("current_user") is None:
            flash("Please log in to continue.", "error")
            return redirect(url_for("pages.login", next=request.path))
        return view(*args, **kwargs)

    return wrapper


def _safe_next(target: str | None, default: str | None = None) -> str:
    """Only follow same-site relative paths, so ?next= cannot redirect off-site."""
    if (
        target
        and target.startswith("/")
        and not target.startswith(("//", "/\\"))
        and "\\" not in target
    ):
        return target
    return default or url_for("pages.task_list")


def _flatten(messages: dict) -> list[str]:
    """Turn marshmallow's {field: [errors]} map into friendly one-line messages."""
    lines: list[str] = []
    for field, raw in messages.items():
        label = field.replace("_", " ").capitalize()
        items = raw if isinstance(raw, list) else [raw]
        for item in items:
            text = str(item)
            lines.append(text if text.lower().startswith(label.lower()) else f"{label}: {text}")
    return lines


# --------------------------------------------------------------------------- #
# Landing + authentication pages
# --------------------------------------------------------------------------- #


@pages_bp.get("/")
def index():
    """Landing page: straight to the dashboard when already logged in."""
    endpoint = "pages.task_list" if g.get("current_user") else "pages.login"
    return redirect(url_for(endpoint))


@pages_bp.route("/login", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["AUTH_RATE_LIMIT"], methods=["POST"])
def login():
    """Login form (GET) and credential check (POST)."""
    next_url = request.args.get("next")
    if g.get("current_user") is not None:
        return redirect(_safe_next(next_url))
    if request.method == "GET":
        return render_template("auth/login.html", errors=[], form={}, next=next_url)

    email = request.form.get("email", "").strip()
    password = request.form.get("password", "")
    form = {"email": email}
    errors: list[str] = []

    if not email or not password:
        errors.append("Please fill in both your email and password.")
    else:
        try:
            data = LoginSchema().load({"email": email, "password": password})
        except ValidationError as exc:
            errors.extend(_flatten(exc.messages))
        else:
            user = auth_service.authenticate(data["email"], data["password"])
            if user is None:
                errors.append("Invalid email or password.")
            else:
                response = redirect(_safe_next(next_url))
                _set_auth_cookies(response, auth_service.issue_tokens(user))
                flash(f"Welcome back, {user.username}!", "success")
                return response

    return render_template("auth/login.html", errors=errors, form=form, next=next_url)


@pages_bp.route("/register", methods=["GET", "POST"])
@limiter.limit(lambda: current_app.config["AUTH_RATE_LIMIT"], methods=["POST"])
def register():
    """Registration form (GET) and account creation (POST)."""
    if g.get("current_user") is not None:
        return redirect(url_for("pages.task_list"))
    if request.method == "GET":
        return render_template("auth/register.html", errors=[], form={})

    form = {
        "username": request.form.get("username", "").strip(),
        "email": request.form.get("email", "").strip(),
    }
    password = request.form.get("password", "")
    errors: list[str] = []

    if password != request.form.get("confirm", ""):
        errors.append("The two passwords do not match.")
    if not errors:
        try:
            data = RegisterSchema().load({**form, "password": password})
        except ValidationError as exc:
            errors.extend(_flatten(exc.messages))
        else:
            try:
                user = auth_service.register_user(data)
            except ServiceError as exc:
                errors.append(exc.message)
            else:
                response = redirect(url_for("pages.task_list"))
                _set_auth_cookies(response, auth_service.issue_tokens(user))
                flash(f"Welcome, {user.username}! Your account is ready.", "success")
                return response

    return render_template("auth/register.html", errors=errors, form=form)


@pages_bp.post("/logout")
def logout():
    """Drop the auth cookies and return to the login page."""
    response = redirect(url_for("pages.login"))
    _clear_auth_cookies(response)
    flash("You have been logged out.", "success")
    return response


# --------------------------------------------------------------------------- #
# Task pages
# --------------------------------------------------------------------------- #


def _enum_arg(name: str, enum_cls: type[Enum]) -> Enum | None:
    """Read an enum value from the query string; missing or invalid → None."""
    raw = request.args.get(name, "")
    if not raw:
        return None
    try:
        return enum_cls(raw)
    except ValueError:
        return None


def _int_arg(name: str, default: int) -> int:
    try:
        value = int(request.args.get(name, default))
    except (TypeError, ValueError):
        return default
    return max(value, 1)


def _sort_arg() -> str:
    raw = request.args.get("sort", "")
    return raw if raw in SORT_CHOICES else task_service.DEFAULT_SORT


def _overdue_arg() -> bool | None:
    raw = request.args.get("overdue", "")
    if raw == "true":
        return True
    if raw == "false":
        return False
    return None


def _filter_args(filters: dict) -> dict:
    """Filters worth putting in a URL: non-empty values, default sort omitted."""
    args = {key: value for key, value in filters.items() if value}
    if args.get("sort") == task_service.DEFAULT_SORT:
        args.pop("sort")
    return args


def _has_active_filters(filters: dict) -> bool:
    """True when any filter or sort differs from the defaults (shows 'Clear')."""
    return bool(
        filters["status"]
        or filters["priority"]
        or filters["overdue"]
        or filters["sort"] != task_service.DEFAULT_SORT
    )


def _page_links(pagination, filters: dict) -> list[dict]:
    """Numbered page pills (with ellipses), preserving the active filters."""
    if pagination.pages <= 1:
        return []
    wanted = sorted(
        {
            1,
            pagination.pages,
            *range(max(1, pagination.page - 2), min(pagination.pages, pagination.page + 2) + 1),
        }
    )
    links: list[dict] = []
    previous = 0
    for number in wanted:
        if number - previous > 1:
            links.append({"label": "…", "url": None, "active": False})
        links.append(
            {
                "label": str(number),
                "url": url_for("pages.task_list", page=number, **_filter_args(filters)),
                "active": number == pagination.page,
            }
        )
        previous = number
    return links


def _parse_filters() -> tuple[Status | None, Priority | None, bool | None, str, dict]:
    """Read and sanitize the query parameters shared by the list and board views."""
    status = _enum_arg("status", Status)
    priority = _enum_arg("priority", Priority)
    overdue = _overdue_arg()
    sort = _sort_arg()
    filters = {
        "status": status.value if status else "",
        "priority": priority.value if priority else "",
        "overdue": {True: "true", False: "false"}.get(overdue, ""),
        "sort": sort,
    }
    return status, priority, overdue, sort, filters


@pages_bp.get("/tasks")
@login_required
def task_list():
    """Dashboard: stats, filters and one page of the user's own tasks."""
    status, priority, overdue, sort, filters = _parse_filters()
    page = _int_arg("page", 1)

    pagination = task_service.list_tasks(
        g.current_user,
        status=status,
        priority=priority,
        overdue=overdue,
        sort=sort,
        page=page,
        per_page=PAGE_SIZE,
    )
    # A bookmark past the end (e.g. after deleting tasks): re-enter the range.
    if not pagination.items and pagination.total > 0 and pagination.page > pagination.pages:
        return redirect(
            url_for("pages.task_list", page=max(pagination.pages, 1), **_filter_args(filters))
        )

    stats = task_service.stats(g.current_user)
    active = _has_active_filters(filters)
    list_url = url_for("pages.task_list", **_filter_args(filters))
    board_url = url_for("pages.task_board", **_filter_args(filters))
    return render_template(
        "tasks/list.html",
        tasks=pagination.items,
        list_url=list_url,
        board_url=board_url,
        pagination=pagination,
        stats=stats,
        filters=filters,
        active_filters=active,
        default_sort=task_service.DEFAULT_SORT,
        page_links=_page_links(pagination, filters),
        prev_url=(
            url_for("pages.task_list", page=pagination.page - 1, **_filter_args(filters))
            if pagination.has_prev
            else None
        ),
        next_url=(
            url_for("pages.task_list", page=pagination.page + 1, **_filter_args(filters))
            if pagination.has_next
            else None
        ),
        statuses=list(Status),
        priorities=list(Priority),
        sort_labels=SORT_LABELS,
    )


@pages_bp.get("/tasks/board")
@login_required
def task_board():
    """Kanban board: the same tasks grouped into three status columns."""
    status, priority, overdue, sort, filters = _parse_filters()
    pagination = task_service.list_tasks(
        g.current_user,
        status=status,
        priority=priority,
        overdue=overdue,
        sort=sort,
        page=1,
        per_page=task_service.MAX_PAGE_SIZE,
    )
    order = [Status.TODO, Status.IN_PROGRESS, Status.DONE]
    columns: dict[str, list] = {member.value: [] for member in order}
    moves: dict[int, list[str]] = {}
    for task in pagination.items:
        columns[task.status.value].append(task)
        index = order.index(task.status)
        options: list[str] = []
        if index > 0:
            options.append(order[index - 1].value)
        if index < len(order) - 1:
            options.append(order[index + 1].value)
        moves[task.id] = options
    return render_template(
        "tasks/board.html",
        columns=columns,
        moves=moves,
        filters=filters,
        statuses=list(Status),
        priorities=list(Priority),
        sort_labels=SORT_LABELS,
        active_filters=_has_active_filters(filters),
        board_url=url_for("pages.task_board", **_filter_args(filters)),
        list_url=url_for("pages.task_list", **_filter_args(filters)),
        total=pagination.total,
        limit=task_service.MAX_PAGE_SIZE,
        shown=len(pagination.items),
    )


@pages_bp.post("/tasks/<int:task_id>/move")
@login_required
def task_move(task_id: int):
    """Move a card to another status column (arrow buttons or drag & drop)."""
    back = _safe_next(request.form.get("next"), url_for("pages.task_board"))
    try:
        new_status = Status(request.form.get("status", ""))
    except ValueError:
        flash("Unknown task status.", "error")
        return redirect(back)
    try:
        task = task_service.update_task(g.current_user, task_id, {"status": new_status})
    except ServiceError as exc:
        flash(exc.message, "error")
        return redirect(back)
    label = new_status.value.replace("_", " ")
    flash(f"“{task.title}” moved to {label}.", "success")
    return redirect(back)


def _submitted_task_form() -> dict:
    """Raw task form fields as typed by the user (kept for re-rendering)."""
    return {
        "title": request.form.get("title", ""),
        "description": request.form.get("description", ""),
        "status": request.form.get("status", ""),
        "priority": request.form.get("priority", ""),
        "due_date": request.form.get("due_date", ""),
    }


def _task_payload(form: dict) -> tuple[dict, list[str]]:
    """Build a schema-ready payload from raw form fields."""
    errors: list[str] = []
    due_raw = (form.get("due_date") or "").strip()
    due_iso = None
    if due_raw:
        try:
            # datetime-local submits 'YYYY-MM-DDTHH:MM'; naive values mean UTC.
            due_iso = datetime.fromisoformat(due_raw).isoformat()
        except ValueError:
            errors.append("The due date could not be read — please pick it again.")
    payload = {
        "title": (form.get("title") or "").strip(),
        "description": (form.get("description") or "").strip() or None,
        "status": form.get("status") or Status.TODO.value,
        "priority": form.get("priority") or Priority.MEDIUM.value,
        "due_date": due_iso,
    }
    if not payload["title"]:
        errors.append("Title is required.")
    return payload, errors


def _task_as_form(task: Task) -> dict:
    """Shape a task for the edit form (due date as a datetime-local value, UTC)."""
    due = ""
    if task.due_date:
        aware = (
            task.due_date.replace(tzinfo=UTC)
            if task.due_date.tzinfo is None
            else task.due_date.astimezone(UTC)
        )
        due = aware.strftime("%Y-%m-%dT%H:%M")
    return {
        "title": task.title,
        "description": task.description or "",
        "status": task.status.value,
        "priority": task.priority.value,
        "due_date": due,
    }


@pages_bp.route("/tasks/new", methods=["GET", "POST"])
@login_required
def task_new():
    """Blank form (GET) and task creation (POST)."""
    if request.method == "GET":
        return render_template(
            "tasks/form.html",
            action=url_for("pages.task_new"),
            task=None,
            errors=[],
            form={
                "title": "",
                "description": "",
                "status": "todo",
                "priority": "medium",
                "due_date": "",
            },
        )

    submitted = _submitted_task_form()
    payload, errors = _task_payload(submitted)
    if not errors:
        try:
            data = TaskCreateSchema().load(payload)
        except ValidationError as exc:
            errors.extend(_flatten(exc.messages))
        else:
            task_service.create_task(g.current_user, data)
            flash(f"“{data['title']}” was created.", "success")
            return redirect(_safe_next(request.form.get("next")))

    # Quick-add (the dashboard box) bounces back with a toast; the full
    # form re-renders so field-level errors stay visible next to inputs.
    if request.form.get("next"):
        flash(" ".join(errors), "error")
        return redirect(_safe_next(request.form.get("next")))

    return render_template(
        "tasks/form.html",
        action=url_for("pages.task_new"),
        task=None,
        errors=errors,
        form=submitted,
    )


@pages_bp.route("/tasks/<int:task_id>/edit", methods=["GET", "POST"])
@login_required
def task_edit(task_id: int):
    """Prefilled edit form (GET) and save (POST). Foreign tasks look missing."""
    try:
        task = task_service.get_task_or_404(g.current_user, task_id)
    except NotFoundError:
        return (
            render_template(
                "errors/error.html",
                code=404,
                title="Task not found",
                message="This task does not exist, or it belongs to another account.",
            ),
            404,
        )

    if request.method == "GET":
        return render_template(
            "tasks/form.html",
            action=url_for("pages.task_edit", task_id=task.id),
            task=task,
            errors=[],
            form=_task_as_form(task),
        )

    submitted = _submitted_task_form()
    payload, errors = _task_payload(submitted)
    if not errors:
        try:
            data = TaskUpdateSchema().load(payload)
        except ValidationError as exc:
            errors.extend(_flatten(exc.messages))
        else:
            try:
                task_service.update_task(g.current_user, task.id, data)
            except ServiceError as exc:
                errors.append(exc.message)
            else:
                flash("Changes saved.", "success")
                return redirect(url_for("pages.task_list"))

    return render_template(
        "tasks/form.html",
        action=url_for("pages.task_edit", task_id=task.id),
        task=task,
        errors=errors,
        form=submitted,
    )


@pages_bp.post("/tasks/<int:task_id>/toggle")
@login_required
def task_toggle(task_id: int):
    """One-click done/undone from the dashboard."""
    try:
        task = task_service.get_task_or_404(g.current_user, task_id)
        new_status = Status.TODO if task.status is Status.DONE else Status.DONE
        task_service.update_task(g.current_user, task.id, {"status": new_status})
        flash(f"“{task.title}” marked {new_status.value.replace('_', ' ')}.", "success")
    except ServiceError as exc:
        flash(exc.message, "error")
    return redirect(url_for("pages.task_list"))


@pages_bp.post("/tasks/<int:task_id>/delete")
@login_required
def task_delete(task_id: int):
    """Soft-delete a task from the dashboard."""
    try:
        task = task_service.get_task_or_404(g.current_user, task_id)
        title = task.title
        task_service.delete_task(g.current_user, task.id)
        flash(f"“{title}” deleted.", "success")
    except ServiceError as exc:
        flash(exc.message, "error")
    return redirect(url_for("pages.task_list"))
