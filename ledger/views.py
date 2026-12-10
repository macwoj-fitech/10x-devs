from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.generic import TemplateView, View

from ledger.access import SaverRequiredMixin
from ledger.forms import (
    ENTRY_TIME_ZONE,
    DepositLookupForm,
    EntryForm,
    GoalCloseForm,
    GoalForm,
    MovementsForm,
    PlaceForm,
    SaverAuthenticationForm,
)
from ledger.goals import (
    DepositTimeInFuture,
    EntryTimeTooEarly,
    FeeRejected,
    GoalNotEmpty,
    GoalNotFound,
    GoalRejected,
    InterestRejected,
    MovementRejected,
    apply_fee,
    apply_interest,
    apply_movements,
    close_goal,
    create_goal,
    goal_for_closing,
    goals_with_balances,
)
from ledger.money import to_decimal
from ledger.places import (
    PlaceNotEmpty,
    PlaceNotFound,
    active_places,
    create_place,
    deposit_extremes,
    goal_place_balances,
    places_with_totals,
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
        "movement_rows": [
            {
                "name": goal.name,
                "balance": to_decimal(goal.balance_minor),
                "action": movements_form[f"action_{goal.pk}"],
                "place": movements_form[f"place_{goal.pk}"],
                "amount": movements_form[f"amount_{goal.pk}"],
            }
            for goal in goals
        ],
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
    return redirect("places")


def _time_error_message(error: Exception) -> str:
    if isinstance(error, DepositTimeInFuture):
        return "The time cannot be in the future."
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


class GoalCreateView(SaverRequiredMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, *args, **kwargs):
        form = GoalForm(saver=request.user, places=active_places(request.user))
        return self._render(request, form)

    def post(self, request, *args, **kwargs):
        form = GoalForm(request.POST, saver=request.user, places=active_places(request.user))
        if not form.is_valid():
            return self._render(request, form)
        try:
            create_goal(
                request.user,
                form.cleaned_data["name"],
                form.cleaned_data["starting_amount"],
                place_id=form.cleaned_data["place"],
                occurred_at=form.cleaned_data["occurred_at"],
            )
        except (DepositTimeInFuture, EntryTimeTooEarly) as error:
            form.add_error("occurred_at", _time_error_message(error))
            return self._render(request, form)
        except GoalRejected as rejected:
            form.add_error("place", str(rejected))
            return self._render(request, form)
        except IntegrityError as error:
            if "unique_goal_name_per_saver" not in str(error):
                raise
            # Lost a race with a concurrent create of the same name.
            form.add_error("name", "You already have a goal with this name.")
            return self._render(request, form)
        messages.success(request, "Goal created.")
        return redirect("goal_create")

    def _render(self, request, form):
        return render(request, "ledger/goal_create.html", {"form": form})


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
        if not deposits and not withdrawals:
            form.add_error(None, "First pick Deposit/Withdraw option and enter a positive amount.")
            return _render_money(request, goals, places, movements_form=form)
        try:
            apply_movements(request.user, deposits, withdrawals, occurred_at=occurred_at)
        except (DepositTimeInFuture, EntryTimeTooEarly) as error:
            form.add_error("occurred_at", _time_error_message(error))
            return _render_money(request, goals, places, movements_form=form)
        except MovementRejected as rejected:
            for goal_id, message in rejected.errors.items():
                field = f"amount_{goal_id}"
                # No row to attach to if the goal was deleted after the page loaded.
                form.add_error(field if field in form.fields else None, message)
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
        try:
            if form.cleaned_data["entry_type"] == "fee":
                apply_fee(request.user, place_id, amount_minor, occurred_at=occurred_at)
            else:
                apply_interest(request.user, place_id, amount_minor, occurred_at=occurred_at)
        except (InterestRejected, FeeRejected) as rejected:
            form.add_error(None, str(rejected))
            return _render_money(request, goals, places, entry_form=form)
        except (DepositTimeInFuture, EntryTimeTooEarly) as error:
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
            close_goal(request.user, pk, occurred_at=form.cleaned_data["occurred_at"])
        except GoalNotFound:
            raise Http404 from None
        except GoalNotEmpty:
            # Re-read so the refusal reflects the balance now stored, not the one the page showed.
            return self._render_confirmation(request, pk)
        except (DepositTimeInFuture, EntryTimeTooEarly) as error:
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


PLACE_IN_USE_NOTICE = "This place still holds money, so it cannot be retired."


def polish_day_bounds(day) -> tuple[datetime, datetime]:
    """The half-open instant range of a Polish-local calendar day."""
    start = datetime.combine(day, time.min, tzinfo=ENTRY_TIME_ZONE)
    end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=ENTRY_TIME_ZONE)
    return start, end


class DepositLookupView(SaverRequiredMixin, View):
    http_method_names = ["get"]

    def get(self, request, *args, **kwargs):
        today = timezone.now().astimezone(ENTRY_TIME_ZONE).date()
        if request.GET:
            form = DepositLookupForm(request.GET)
            day = form.cleaned_data["date"] if form.is_valid() else None
        else:
            form = DepositLookupForm(initial={"date": today})
            day = today
        rows = []
        if day is not None:
            start, end = polish_day_bounds(day)
            rows = [
                {
                    "name": row["name"],
                    "retired": row["retired"],
                    "smallest": to_decimal(row["smallest"]),
                    "largest": to_decimal(row["largest"]),
                }
                for row in deposit_extremes(request.user, start, end)
            ]
        return render(request, "ledger/deposit_lookup.html", {
            "form": form,
            "day": day,
            "rows": rows,
        })


def _place_rows(saver) -> list[dict]:
    return [
        {
            "pk": place.pk,
            "name": place.name,
            "total": to_decimal(place.total_minor),
            "retired": place.retired_at is not None,
            # Display only; retire_place re-checks the total under lock.
            "retirable": place.total_minor == 0,
        }
        for place in places_with_totals(saver)
    ]


class PlacesView(SaverRequiredMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, *args, **kwargs):
        return self._render(request, PlaceForm(saver=request.user))

    def post(self, request, *args, **kwargs):
        form = PlaceForm(request.POST, saver=request.user)
        if not form.is_valid():
            return self._render(request, form)
        try:
            create_place(request.user, form.cleaned_data["name"])
        except IntegrityError as error:
            if "unique_place_name_per_saver" not in str(error):
                raise
            # Lost a race with a concurrent add of the same name.
            form.add_error("name", "You already have a place with this name.")
            return self._render(request, form)
        messages.success(request, "Place added.")
        return redirect("places")

    def _render(self, request, form):
        context = {"form": form, "place_rows": _place_rows(request.user)}
        return render(request, "ledger/places.html", context)


class PlaceRetireView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, *args, **kwargs):
        try:
            retire_place(request.user, pk)
        except PlaceNotFound:
            raise Http404 from None
        except PlaceNotEmpty:
            messages.error(request, PLACE_IN_USE_NOTICE)
            return redirect("places")
        except EntryTimeTooEarly as error:
            messages.error(request, str(error))
            return redirect("places")
        messages.success(request, "Place retired.")
        return redirect("places")


class PlaceReactivateView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, *args, **kwargs):
        try:
            reactivate_place(request.user, pk)
        except PlaceNotFound:
            raise Http404 from None
        except EntryTimeTooEarly as error:
            messages.error(request, str(error))
            return redirect("places")
        messages.success(request, "Place reactivated.")
        return redirect("places")
