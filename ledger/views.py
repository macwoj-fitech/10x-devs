from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.http import Http404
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
    MovementsForm,
    PlaceForm,
    PlaceReactivateForm,
    PlaceRetireForm,
    PlacesLookupForm,
    SaverAuthenticationForm,
)
from ledger.goals import (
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
from ledger.money import to_decimal
from ledger.places import (
    PlaceNotEmpty,
    PlaceNotFound,
    active_places,
    create_place,
    goal_place_balances,
    has_places,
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
    return render(request, "ledger/kitchen_sink.html", {"goals": goals})


NO_GOALS_NOTICE = "Create a goal before recording money changes."
NO_PLACES_NOTICE = "Add an active place before recording money changes."


def money_context(goals, places, *, movements_form=None, entry_form=None) -> dict:
    if movements_form is None:
        movements_form = MovementsForm(goals=goals, places=places)
    return {
        "movements_form": movements_form,
        "entry_form": entry_form if entry_form is not None else EntryForm(places=places),
    }


def _render_money(request, goals, places, *, movements_form=None, entry_form=None):
    context = money_context(
        goals, places, movements_form=movements_form, entry_form=entry_form,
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
        return render(request, "ledger/money.html", money_context(goals, places))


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
                    "largest": None if row["largest_minor"] is None
                    else to_decimal(row["largest_minor"]),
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
            "switch": [
                {
                    "label": label,
                    "url": f"{reverse('places_lookup')}?{self._query(day, value)}",
                    "current": value == status,
                }
                for value, label in PlacesLookupForm.base_fields["status"].choices
            ],
            "today_url": f"{reverse('places_lookup')}?{urlencode({'status': status})}",
        })

    @staticmethod
    def _query(day, status):
        params = {"status": status}
        if day is not None:
            params.update(date_0=day.day, date_1=day.month, date_2=day.year)
        return urlencode(params)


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


