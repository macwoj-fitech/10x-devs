import re

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import urlencode
from django.views.generic import TemplateView, View

from ledger.access import SaverRequiredMixin
from ledger.forms import (
    LOOKUP_ALL,
    LOOKUP_INACTIVE,
    EntryForm,
    GoalCloseForm,
    GoalForm,
    HistoryFilterForm,
    MovementsForm,
    PlaceForm,
    PlaceReactivateForm,
    PlaceRetireForm,
    PlacesLookupForm,
    SaverAuthenticationForm,
)
from ledger.goals import (
    ENTRY_TIME_ZONE,
    DepositTimeInFuture,
    EntryTimeTaken,
    EntryTimeTooEarly,
    FeeRejected,
    GoalNotEmpty,
    GoalNotFound,
    InterestRejected,
    MovementRejected,
    apply_fee,
    apply_interest,
    apply_movements,
    close_goal,
    create_goal,
    format_local_time,
    goal_for_closing,
    goals_with_balances,
)
from ledger.history import NO_PLACE, HistoryDay, build_history, history_json
from ledger.money import format_minor, to_decimal
from ledger.places import (
    PlaceNotEmpty,
    PlaceNotFound,
    active_places,
    create_place,
    goal_place_balances,
    has_places,
    money_limits,
    place_for_status_change,
    places_on_date,
    polish_day_bounds,
    polish_today,
    reactivate_place,
    retire_place,
)


class SaverLoginView(LoginView):
    authentication_form = SaverAuthenticationForm
    template_name = "ledger/auth/login.html"


class SaverPasswordChangeView(SaverRequiredMixin, PasswordChangeView):
    template_name = "ledger/auth/password_change.html"


class SaverPasswordChangeDoneView(SaverRequiredMixin, PasswordChangeDoneView):
    template_name = "ledger/auth/password_change_done.html"


def kitchen_sink(request):
    # Fixtures only, nothing user-specific, so no login; dev review aid, hidden in production.
    if not settings.DEBUG:
        raise Http404
    goals = [
        {"name": "Holiday", "balance": "1450.00", "closable": False},
        {"name": "Car", "balance": "0.00", "closable": True},
    ]
    history_day = {
        "date": "11-12-2026",
        "lines": [
            {"time": "09:30", "type": "Money change", "goal": "Holiday", "place": "Bank",
             "action": "interest", "amount": "5.00", "message": "Interest rate 5%"},
            {"time": "09:00", "type": "Money change", "goal": "Holiday", "place": "Bank",
             "action": "deposit", "amount": "100.00", "message": "Pay slip"},
            {"time": "08:30", "type": "Place action", "goal": NOT_APPLICABLE, "place": "Old card",
             "action": "retire", "amount": NOT_APPLICABLE, "message": "Rate ended"},
            {"time": "08:00", "type": "Goal action", "goal": "Car", "place": NOT_APPLICABLE,
             "action": "close", "amount": NOT_APPLICABLE, "message": ""},
        ],
        "goal_rows": [
            {"goal": "Holiday", "place": "Bank", "amount": "1105.00", "is_goal_start": True},
            {"goal": "", "place": "Cash", "amount": "345.00"},
            {"goal": "", "place": "Total", "amount": "1450.00", "is_total": True},
            {"goal": "Car", "place": "Bank", "amount": "0.00", "is_goal_start": True},
            {"goal": "Trip", "place": NOT_APPLICABLE, "amount": "0.00", "is_goal_start": True},
        ],
        "place_rows": [
            {"place": "Bank", "amount": "1105.00"},
            {"place": "Total", "amount": "1105.00", "is_total": True},
        ],
    }
    return render(
        request, "ledger/kitchen_sink.html", {"goals": goals, "history_day": history_day},
    )


NO_GOALS_NOTICE = "Create a goal before recording money changes."
NO_PLACES_NOTICE = "Add an active place before recording money changes."


def money_context(saver, goals, places, *, movements_form=None, entry_form=None) -> dict:
    if movements_form is None:
        movements_form = MovementsForm(goals=goals, places=places)
    return {
        "movements_form": movements_form,
        "entry_form": entry_form if entry_form is not None else EntryForm(places=places),
        # Display hints only; the writers re-check every limit under lock.
        "limits": money_limits(saver, goals, places),
    }


def _render_money(request, goals, places, *, movements_form=None, entry_form=None):
    context = money_context(
        request.user, goals, places, movements_form=movements_form, entry_form=entry_form,
    )
    return render(request, "ledger/money.html", context)


def _redirect_without_goals(request):
    messages.info(request, NO_GOALS_NOTICE)
    return redirect("home")


def _redirect_without_places(request):
    messages.info(request, NO_PLACES_NOTICE)
    return redirect("goal_place_create")


TIME_REFUSALS = (DepositTimeInFuture, EntryTimeTooEarly, EntryTimeTaken)


def _time_error_message(error: Exception) -> str:
    """Tell the saver which time would be accepted, in the widget's dd-mm-yyyy hh:mm format."""
    if isinstance(error, DepositTimeInFuture):
        return f"The time cannot be in the future. It is now {format_local_time(error.now)}."
    if isinstance(error, EntryTimeTooEarly):
        return f"Enter a time after {format_local_time(error.bound)}: {error.reason}."
    if isinstance(error, EntryTimeTaken):
        direction = "from" if error.existing_kind == "withdrawal" else "into"
        return (
            f"A {error.existing_kind} {direction} {error.place_name} is already recorded at "
            f"{format_local_time(error.at)}. A deposit and a withdrawal in one place need "
            "different minutes."
        )
    return str(error)


class HomeView(SaverRequiredMixin, TemplateView):
    template_name = "ledger/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        saver = self.request.user
        goals = goals_with_balances(saver)
        places = active_places(saver)
        balances = goal_place_balances(saver)
        context.update({
            "place_names": [place.name for place in places],
            "goal_rows": [
                {
                    "pk": goal.pk,
                    "name": goal.name,
                    "balance": to_decimal(goal.balance_minor),
                    "place_balances": [
                        to_decimal(balances.get((goal.pk, place.pk), 0)) for place in places
                    ],
                    # Display only; close_goal re-checks the balance under lock.
                    "closable": goal.balance_minor == 0,
                }
                for goal in goals
            ],
            "total": to_decimal(sum(goal.balance_minor for goal in goals)),
            # MoneyChangeView still redirects when either is missing.
            "can_record_money": bool(goals) and bool(places),
        })
        return context


class GoalPlaceCreateView(SaverRequiredMixin, View):
    """One page, two forms: the place form is posted with a button named add_place."""

    http_method_names = ["get", "post"]
    PLACE_PREFIX = "place"

    def get(self, request, *args, **kwargs):
        return self._render(request)

    def post(self, request, *args, **kwargs):
        if "add_place" in request.POST:
            return self._add_place(request)
        return self._add_goal(request)

    def _add_goal(self, request):
        form = GoalForm(request.POST, saver=request.user)
        if not form.is_valid():
            return self._render(request, goal_form=form)
        try:
            create_goal(
                request.user,
                form.cleaned_data["name"],
                form.cleaned_data["created_at"],
                message=form.cleaned_data["message"],
            )
        except DepositTimeInFuture as error:
            form.add_error("created_at", _time_error_message(error))
            return self._render(request, goal_form=form)
        except IntegrityError as error:
            if "unique_goal_name_per_saver" not in str(error):
                raise
            # Lost a race with a concurrent create of the same name.
            form.add_error("name", "You already have a goal with this name.")
            return self._render(request, goal_form=form)
        messages.success(request, "Goal created.")
        return redirect("goal_place_create")

    def _add_place(self, request):
        form = PlaceForm(request.POST, saver=request.user, prefix=self.PLACE_PREFIX)
        if not form.is_valid():
            return self._render(request, place_form=form)
        try:
            create_place(
                request.user,
                form.cleaned_data["name"],
                form.cleaned_data["occurred_at"],
                message=form.cleaned_data["message"],
            )
        except DepositTimeInFuture as error:
            form.add_error("occurred_at", _time_error_message(error))
            return self._render(request, place_form=form)
        except IntegrityError as error:
            if "unique_place_name_per_saver" not in str(error):
                raise
            # Lost a race with a concurrent add of the same name.
            form.add_error("name", "You already have a place with this name.")
            return self._render(request, place_form=form)
        messages.success(request, "Place added.")
        return redirect("goal_place_create")

    def _render(self, request, goal_form=None, place_form=None):
        context = {
            "goal_form": goal_form or GoalForm(saver=request.user),
            "place_form": place_form
            or PlaceForm(saver=request.user, prefix=self.PLACE_PREFIX),
        }
        return render(request, "ledger/goal_place_create.html", context)


class MoneyChangeView(SaverRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        if not goals:
            return _redirect_without_goals(request)
        places = active_places(request.user)
        if not places:
            return _redirect_without_places(request)
        return render(request, "ledger/money.html", money_context(request.user, goals, places))


class MovementsView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        if not goals:
            return _redirect_without_goals(request)
        places = active_places(request.user)
        if not places:
            return _redirect_without_places(request)
        form = MovementsForm(request.POST, goals=goals, places=places)
        if not form.is_valid():
            return _render_money(request, goals, places, movements_form=form)
        deposits, withdrawals, occurred_at = form.movements()
        try:
            apply_movements(
                request.user, deposits, withdrawals, occurred_at=occurred_at,
                message=form.cleaned_data["message"],
            )
        except TIME_REFUSALS as error:
            form.add_error("occurred_at", _time_error_message(error))
            return _render_money(request, goals, places, movements_form=form)
        except MovementRejected as rejected:
            for message in rejected.errors.values():
                form.add_error("amount", message)
            return _render_money(request, goals, places, movements_form=form)
        messages.success(request, "Money change recorded.")
        return redirect("money_change")


class EntryView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        if not goals:
            return _redirect_without_goals(request)
        places = active_places(request.user)
        if not places:
            return _redirect_without_places(request)
        form = EntryForm(request.POST, places=places)
        if not form.is_valid():
            return _render_money(request, goals, places, entry_form=form)
        amount_minor = form.amount_minor()
        place_id = form.cleaned_data["place"]
        occurred_at = form.cleaned_data["occurred_at"]
        message = form.cleaned_data["message"]
        try:
            if form.cleaned_data["entry_type"] == "fee":
                apply_fee(
                    request.user, place_id, amount_minor, occurred_at=occurred_at, message=message,
                )
            else:
                apply_interest(
                    request.user, place_id, amount_minor, occurred_at=occurred_at, message=message,
                )
        except (InterestRejected, FeeRejected) as rejected:
            form.add_error(None, str(rejected))
            return _render_money(request, goals, places, entry_form=form)
        except TIME_REFUSALS as error:
            form.add_error("occurred_at", _time_error_message(error))
            return _render_money(request, goals, places, entry_form=form)
        messages.success(request, "Money change recorded.")
        return redirect("money_change")
  
  
class GoalCloseView(SaverRequiredMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, pk, *args, **kwargs):
        return self._render_confirmation(request, pk)

    def post(self, request, pk, *args, **kwargs):
        form = GoalCloseForm(request.POST)
        if not form.is_valid():
            return self._render_confirmation(request, pk, form)
        try:
            close_goal(
                request.user, pk, occurred_at=form.cleaned_data["occurred_at"],
                message=form.cleaned_data["message"],
            )
        except GoalNotFound:
            raise Http404 from None
        except GoalNotEmpty:
            # Re-read so the refusal reflects the balance now stored, not the one the page showed.
            return self._render_confirmation(request, pk)
        except TIME_REFUSALS as error:
            form.add_error("occurred_at", _time_error_message(error))
            return self._render_confirmation(request, pk, form)
        messages.success(request, "Goal closed.")
        return redirect("home")

    def _render_confirmation(self, request, pk, form=None):
        found = goal_for_closing(request.user, pk)
        if found is None:
            raise Http404 from None
        goal, balance_minor, transaction_count = found
        context = {
            "goal": goal,
            "balance": to_decimal(balance_minor),
            "transaction_count": transaction_count,
            "can_close": balance_minor == 0,
            "form": form if form is not None else GoalCloseForm(),
        }
        return render(request, "ledger/goal_close.html", context)


class PlacesLookupView(SaverRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        today = polish_today()
        data = request.GET.copy()
        if not any(f"date_{index}" in data for index in range(3)):
            for index, part in enumerate((today.day, today.month, today.year)):
                data[f"date_{index}"] = part
        data.setdefault("status", LOOKUP_ALL)
        form = PlacesLookupForm(data)

        valid = form.is_valid()
        day = form.cleaned_data.get("date")
        status = form.cleaned_data.get("status", LOOKUP_ALL)
        rows = []
        saver_has_places = True
        if valid:
            start, end = polish_day_bounds(day)
            on_date = places_on_date(request.user, start, end)
            saver_has_places = has_places(request.user)
            rows = [
                {
                    "pk": row["pk"],
                    "name": row["name"],
                    "largest": to_decimal(row["largest_minor"]),
                    "balance": to_decimal(row["balance_minor"]),
                    "retired": row["retired"],
                    "retirable": row["balance_minor"] == 0,
                }
                for row in on_date
                if status == LOOKUP_ALL or row["retired"] == (status == LOOKUP_INACTIVE)
            ]
        return render(request, "ledger/places_lookup.html", {
            "form": form,
            "valid": valid,
            "is_today": day == today,
            "status": status,
            "rows": rows,
            "has_places": saver_has_places,
            "today_url": f"{reverse('places_lookup')}?{urlencode({'status': status})}",
        })


class PlaceStatusChangeView(SaverRequiredMixin, View):
    """Confirmation page for retiring or reactivating a place; subclasses name the change."""

    http_method_names = ["get", "post"]
    retiring: bool
    form_class: type[PlaceRetireForm] | type[PlaceReactivateForm]
    url_name: str
    action_label: str
    success_message: str

    def change_place(self, saver, pk, occurred_at, message):
        raise NotImplementedError

    def get(self, request, pk, *args, **kwargs):
        return self._render_confirmation(request, pk)

    def post(self, request, pk, *args, **kwargs):
        form = self.form_class(request.POST)
        if not form.is_valid():
            return self._render_confirmation(request, pk, form)
        try:
            self.change_place(
                request.user, pk, form.cleaned_data["occurred_at"], form.cleaned_data["message"],
            )
        except PlaceNotFound:
            raise Http404 from None
        except PlaceNotEmpty:
            # Re-read so the refusal reflects the balance now stored, not the one the page showed.
            return self._render_confirmation(request, pk)
        except TIME_REFUSALS as error:
            form.add_error("occurred_at", _time_error_message(error))
            return self._render_confirmation(request, pk, form)
        messages.success(request, self.success_message)
        return redirect("places_lookup")

    def _render_confirmation(self, request, pk, form=None):
        found = place_for_status_change(request.user, pk, retiring=self.retiring)
        if found is None:
            raise Http404
        place, balance_minor = found
        context = {
            "place": place,
            "balance": to_decimal(balance_minor),
            "retiring": self.retiring,
            "can_change": not self.retiring or balance_minor == 0,
            "action_label": self.action_label,
            "action_url": reverse(self.url_name, args=[place.pk]),
            "form": form if form is not None else self.form_class(),
        }
        return render(request, "ledger/place_status_change.html", context)


class PlaceRetireView(PlaceStatusChangeView):
    retiring = True
    form_class = PlaceRetireForm
    url_name = "place_retire"
    action_label = "Retire"
    success_message = "Place retired."

    def change_place(self, saver, pk, occurred_at, message):
        retire_place(saver, pk, occurred_at, message=message)


class PlaceReactivateView(PlaceStatusChangeView):
    retiring = False
    form_class = PlaceReactivateForm
    url_name = "place_reactivate"
    action_label = "Reactivate"
    success_message = "Place reactivated."

    def change_place(self, saver, pk, occurred_at, message):
        reactivate_place(saver, pk, occurred_at, message=message)




# What a History line shows for a column its action does not have (a goal action has no place).
# One dash for the lines and for the Goals summary placeholder row, defined by the read model.
NOT_APPLICABLE = NO_PLACE


def history_day_context(day: HistoryDay) -> dict:
    """One History day as display rows: Polish-local times, two-decimal amounts, flat summaries."""
    lines = [
        {
            "time": f"{line.occurred_at.astimezone(ENTRY_TIME_ZONE):%H:%M}",
            "type": line.category,
            "goal": line.goal_name or NOT_APPLICABLE,
            "place": line.place_name or NOT_APPLICABLE,
            "action": line.action,
            "amount": (
                format_minor(line.amount_minor) if line.amount_minor is not None else NOT_APPLICABLE
            ),
            "message": line.message,
        }
        for line in day.lines
    ]
    goal_rows: list[list[dict[str, str | bool]]] = []
    for goal_row in day.goal_summary:
        rows: list[dict[str, str | bool]] = [
            {"goal": "", "place": balance.place_name, "amount": format_minor(balance.amount_minor)}
            for balance in goal_row.places
        ]
        if goal_row.total_minor is not None:
            rows.append(
                {"goal": "", "place": "Total", "amount": format_minor(goal_row.total_minor),
                 "is_total": True},
            )
        rows[0]["goal"] = goal_row.goal_name
        rows[0]["is_goal_start"] = True
        goal_rows.append(rows)
    place_rows: list[dict[str, str | bool]] = [
        {"place": balance.place_name, "amount": format_minor(balance.amount_minor)}
        for balance in day.place_summary.rows
    ]
    if day.place_summary.total_minor is not None:
        place_rows.append(
            {"place": "Total", "amount": format_minor(day.place_summary.total_minor),
             "is_total": True},
        )
    return {
        "date": f"{day.day:%d-%m-%Y}",
        "lines": lines,
        "goal_rows": [row for rows in goal_rows for row in rows],
        "place_rows": place_rows,
    }


class HistoryView(SaverRequiredMixin, View):
    """The filter grid; with a valid query it also shows the days. The filter lives in the URL."""

    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        # No query at all is the first visit: an unbound form with every category ticked.
        form = HistoryFilterForm(request.GET or None, saver=request.user)
        return self._render(request, form)

    def _render(self, request, form):
        days = None
        if form.is_valid():
            days = [
                history_day_context(day) for day in build_history(request.user, form.to_filter())
            ]
        return render(request, "ledger/history.html", {
            "form": form,
            "days": days,
            "can_submit": form.any_category_ticked(),
        })


def _ascii_file_part(text: str) -> str:
    """A username as part of a download name: ASCII letters, digits, `.`, `_` and `-` only."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", text)


class HistoryDownloadView(HistoryView):
    """The same query as the page, as an attachment. An invalid or missing query shows the page."""

    def get(self, request, *args, **kwargs):
        form = HistoryFilterForm(request.GET or None, saver=request.user)
        if not form.is_valid():
            return self._render(request, form)
        body = history_json(build_history(request.user, form.to_filter()))
        response = HttpResponse(body, content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = (
            f'attachment; filename="{_ascii_file_part(request.user.get_username())}'
            f'-history-{polish_today():%d-%m-%Y}.json"'
        )
        return response
