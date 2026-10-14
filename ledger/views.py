from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.views.generic import TemplateView, View

from ledger.access import SaverRequiredMixin
from ledger.forms import GoalForm, InterestForm, MovementsForm, SaverAuthenticationForm
from ledger.goals import (
    InterestRejected,
    MovementRejected,
    apply_interest,
    apply_movements,
    create_goal,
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


def home_context(saver, goals, *, form=None, movements_form=None, interest_form=None) -> dict:
    # Shared by the home page and the re-renders, so every re-render shows the same page.
    if movements_form is None:
        movements_form = MovementsForm(goals=goals)
    return {
        "form": form if form is not None else GoalForm(saver=saver),
        "movements_form": movements_form,
        "interest_form": interest_form if interest_form is not None else InterestForm(),
        "movement_rows": [
            {
                "name": goal.name,
                "balance": to_decimal(goal.balance_minor),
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
                interest_form=context.get("interest_form"),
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
            form.add_error(None, "Enter a deposit or withdrawal amount.")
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


class InterestView(SaverRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, *args, **kwargs):
        goals = goals_with_balances(request.user)
        form = InterestForm(request.POST)
        if not form.is_valid():
            return self._render_page(request, goals, form)
        try:
            apply_interest(request.user, form.interest_minor())
        except InterestRejected as rejected:
            form.add_error(None, str(rejected))
            return self._render_page(request, goals, form)
        return redirect("home")

    def _render_page(self, request, goals, form):
        context = home_context(request.user, goals, interest_form=form)
        return render(request, "ledger/home.html", context)
