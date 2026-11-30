from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.generic import TemplateView, View

from ledger.access import SaverRequiredMixin
from ledger.forms import EntryForm, GoalForm, MovementsForm, SaverAuthenticationForm
from ledger.goals import (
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
    goal_for_closing,
    goals_with_balances,
)
from ledger.money import to_decimal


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


def money_context(goals, *, movements_form=None, entry_form=None) -> dict:
    if movements_form is None:
        movements_form = MovementsForm(goals=goals)
    return {
        "movement_rows": [
            {
                "name": goal.name,
                "balance": to_decimal(goal.balance_minor),
                "action": movements_form[f"action_{goal.pk}"],
                "amount": movements_form[f"amount_{goal.pk}"],
            }
            for goal in goals
        ],
        "movements_form": movements_form,
        "entry_form": entry_form if entry_form is not None else EntryForm(),
    }


def _render_money(request, goals, *, movements_form=None, entry_form=None):
    context = money_context(goals, movements_form=movements_form, entry_form=entry_form)
    return render(request, "ledger/money.html", context)


def _redirect_without_goals(request):
    messages.info(request, NO_GOALS_NOTICE)
    return redirect("home")


class HomeView(SaverRequiredMixin, TemplateView):
    template_name = "ledger/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        goals = goals_with_balances(self.request.user)
        context.update({
            "goal_rows": [
                {
                    "pk": goal.pk,
                    "name": goal.name,
                    "balance": to_decimal(goal.balance_minor),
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
        return self._render(request, GoalForm(saver=request.user))

    def post(self, request, *args, **kwargs):
        form = GoalForm(request.POST, saver=request.user)
        if not form.is_valid():
            return self._render(request, form)
        try:
            create_goal(
                request.user, form.cleaned_data["name"], form.cleaned_data["starting_amount"],
            )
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
        return render(request, "ledger/money.html", money_context(goals))


class MovementsView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        if not goals:
            return _redirect_without_goals(request)
        form = MovementsForm(request.POST, goals=goals)
        if not form.is_valid():
            return _render_money(request, goals, movements_form=form)
        deposits, withdrawals = form.movements()
        if not deposits and not withdrawals:
            form.add_error(None, "First pick Deposit/Withdraw option and enter a positive amount.")
            return _render_money(request, goals, movements_form=form)
        try:
            apply_movements(request.user, deposits, withdrawals)
        except MovementRejected as rejected:
            for goal_id, message in rejected.errors.items():
                field = f"amount_{goal_id}"
                # No row to attach to if the goal was deleted after the page loaded.
                form.add_error(field if field in form.fields else None, message)
            return _render_money(request, goals, movements_form=form)
        messages.success(request, "Money change recorded.")
        return redirect("money_change")


class EntryView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        if not goals:
            return _redirect_without_goals(request)
        form = EntryForm(request.POST)
        if not form.is_valid():
            return _render_money(request, goals, entry_form=form)
        amount_minor = form.amount_minor()
        try:
            if form.cleaned_data["entry_type"] == "fee":
                apply_fee(request.user, amount_minor)
            else:
                apply_interest(request.user, amount_minor)
        except (InterestRejected, FeeRejected) as rejected:
            form.add_error(None, str(rejected))
            return _render_money(request, goals, entry_form=form)
        messages.success(request, "Money change recorded.")
        return redirect("money_change")
  
  
class GoalCloseView(SaverRequiredMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, pk, *args, **kwargs):
        return self._render_confirmation(request, pk)

    def post(self, request, pk, *args, **kwargs):
        try:
            close_goal(request.user, pk)
        except GoalNotFound:
            raise Http404 from None
        except GoalNotEmpty:
            # Re-read so the refusal reflects the balance now stored, not the one the page showed.
            return self._render_confirmation(request, pk)
        messages.success(request, "Goal closed.")
        return redirect("home")

    def _render_confirmation(self, request, pk):
        found = goal_for_closing(request.user, pk)
        if found is None:
            raise Http404 from None
        goal, balance_minor, transaction_count = found
        context = {
            "goal": goal,
            "balance": to_decimal(balance_minor),
            "transaction_count": transaction_count,
            "can_close": balance_minor == 0,
        }
        return render(request, "ledger/goal_close.html", context)
