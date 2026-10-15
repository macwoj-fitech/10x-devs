from django.contrib.auth.views import LogoutView
from django.urls import path

from ledger.views import (
    GoalDeleteView,
    HomeView,
    InterestView,
    MovementsView,
    SaverLoginView,
    SaverPasswordChangeDoneView,
    SaverPasswordChangeView,
)

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("movements/", MovementsView.as_view(), name="movements"),
    path("interest/", InterestView.as_view(), name="interest"),
    path("goals/<int:pk>/delete/", GoalDeleteView.as_view(), name="goal_delete"),
    path("accounts/login/", SaverLoginView.as_view(), name="login"),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path(
        "accounts/password-change/",
        SaverPasswordChangeView.as_view(),
        name="password_change",
    ),
    path(
        "accounts/password-change/done/",
        SaverPasswordChangeDoneView.as_view(),
        name="password_change_done",
    ),
]
