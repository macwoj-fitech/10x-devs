from django.contrib.auth.views import LoginView, PasswordChangeDoneView, PasswordChangeView
from django.db import IntegrityError
from django.shortcuts import redirect
from django.views.generic import TemplateView

from ledger.access import SaverRequiredMixin
from ledger.forms import GoalForm, SaverAuthenticationForm
from ledger.goals import create_goal, goals_with_balances
from ledger.money import to_decimal


class SaverLoginView(LoginView):
    authentication_form = SaverAuthenticationForm
    template_name = "ledger/auth/login.html"


class SaverPasswordChangeView(SaverRequiredMixin, PasswordChangeView):
    template_name = "ledger/auth/password_change.html"


class SaverPasswordChangeDoneView(SaverRequiredMixin, PasswordChangeDoneView):
    template_name = "ledger/auth/password_change_done.html"


class HomeView(SaverRequiredMixin, TemplateView):
    template_name = "ledger/home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        goals = goals_with_balances(self.request.user)
        context["goal_rows"] = [
            {"name": goal.name, "balance": to_decimal(goal.balance_minor)} for goal in goals
        ]
        context["total"] = to_decimal(sum(goal.balance_minor for goal in goals))
        if "form" not in context:
            context["form"] = GoalForm(saver=self.request.user)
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
