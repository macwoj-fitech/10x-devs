from django.contrib.auth.views import LogoutView
from django.urls import path

from ledger.views import (
    EntryView,
    GoalCreateView,
    GoalDeleteView,
    HomeView,
    MoneyChangeView,
    MovementsView,
    SaverLoginView,
    SaverPasswordChangeDoneView,
    SaverPasswordChangeView,
    kitchen_sink,
)

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("goals/new/", GoalCreateView.as_view(), name="goal_create"),
    path("money/", MoneyChangeView.as_view(), name="money_change"),
    path("movements/", MovementsView.as_view(), name="movements"),
    path("entries/", EntryView.as_view(), name="entries"),
    path("goals/<int:pk>/delete/", GoalDeleteView.as_view(), name="goal_delete"),
    path("ui/kitchen-sink/", kitchen_sink, name="kitchen-sink"),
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
