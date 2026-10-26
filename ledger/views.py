from django.conf import settings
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
    create_goal,
    delete_goal,
    goal_for_deletion,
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
    goals = [{"name": "Holiday", "balance": "1450.00"}, {"name": "Car", "balance": "300.00"}]
    return render(request, "ledger/kitchen_sink.html", {"goals": goals})


def home_context(saver, goals, *, form=None, movements_form=None, entry_form=None) -> dict:
    # Shared by the home page and the re-renders, so every re-render shows the same page.
    if movements_form is None:
        movements_form = MovementsForm(goals=goals)
    return {
        "form": form if form is not None else GoalForm(saver=saver),
        "movements_form": movements_form,
        "entry_form": entry_form if entry_form is not None else EntryForm(),
        "movement_rows": [
            {
                "pk": goal.pk,
                "name": goal.name,
                "balance": to_decimal(goal.balance_minor),
                # Display only; delete_goal re-checks the balance under lock.
                "deletable": goal.balance_minor == 0,
                "action": movements_form[f"action_{goal.pk}"],
                "amount": movements_form[f"amount_{goal.pk}"],
            }
            for goal in goals
        ],
        "total": to_decimal(sum(goal.balance_minor for goal in goals)),
    }


class HomeView(SaverRequiredMixin, TemplateView):
    template_name = "ledger/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        goals = goals_with_balances(self.request.user)
        context.update(
            home_context(
                self.request.user,
                goals,
                form=context.get("form"),
                movements_form=context.get("movements_form"),
                entry_form=context.get("entry_form"),
            ),
        )
        return context

    def post(self, request, *args, **kwargs):
        form = GoalForm(request.POST, saver=request.user)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))
        try:
            create_goal(
                request.user, form.cleaned_data["name"], form.cleaned_data["starting_amount"],
            )
        except IntegrityError as error:
            if "unique_goal_name_per_saver" not in str(error):
                raise
            # Lost a race with a concurrent create of the same name.
            form.add_error("name", "You already have a goal with this name.")
            return self.render_to_response(self.get_context_data(form=form))
        return redirect("home")


class MovementsView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        form = MovementsForm(request.POST, goals=goals)
        if not form.is_valid():
            return self._render_matrix(request, goals, form)
        deposits, withdrawals = form.movements()
        if not deposits and not withdrawals:
            form.add_error(None, "First pick Deposit/Withdraw option and enter a positive amount.")
            return self._render_matrix(request, goals, form)
        try:
            apply_movements(request.user, deposits, withdrawals)
        except MovementRejected as rejected:
            for goal_id, message in rejected.errors.items():
                field = f"amount_{goal_id}"
                # No row to attach to if the goal was deleted after the page loaded.
                form.add_error(field if field in form.fields else None, message)
            return self._render_matrix(request, goals, form)
        return redirect("home")

    def _render_matrix(self, request, goals, form):
        context = home_context(request.user, goals, movements_form=form)
        return render(request, "ledger/home.html", context)


class EntryView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        form = EntryForm(request.POST)
        if not form.is_valid():
            return self._render_page(request, goals, form)
        amount_minor = form.amount_minor()
        try:
            if form.cleaned_data["entry_type"] == "fee":
                apply_fee(request.user, amount_minor)
            else:
                apply_interest(request.user, amount_minor)
        except (InterestRejected, FeeRejected) as rejected:
            form.add_error(None, str(rejected))
            return self._render_page(request, goals, form)
        return redirect("home")

    def _render_page(self, request, goals, form):
        context = home_context(request.user, goals, entry_form=form)
        return render(request, "ledger/home.html", context)
  
  
class GoalDeleteView(SaverRequiredMixin, View):
    http_method_names = ["get", "post"]

    def get(self, request, pk, *args, **kwargs):
        return self._render_confirmation(request, pk)

    def post(self, request, pk, *args, **kwargs):
        try:
            delete_goal(request.user, pk)
        except GoalNotFound:
            raise Http404 from None
        except GoalNotEmpty:
            # Re-read so the refusal reflects the balance now stored, not the one the page showed.
            return self._render_confirmation(request, pk)
        return redirect("home")

    def _render_confirmation(self, request, pk):
        found = goal_for_deletion(request.user, pk)
        if found is None:
            raise Http404 from None
        goal, balance_minor, transaction_count = found
        context = {
            "goal": goal,
            "balance": to_decimal(balance_minor),
            "transaction_count": transaction_count,
            "can_delete": balance_minor == 0,
        }
        return render(request, "ledger/goal_delete.html", context)
