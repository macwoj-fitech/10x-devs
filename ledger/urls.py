from django.contrib.auth.views import LogoutView
from django.urls import path

from ledger.views import (
    EntryView,
    GoalCloseView,
    GoalPlaceCreateView,
    HistoryDownloadView,
    HistoryView,
    HomeView,
    MoneyChangeView,
    MovementsView,
    PlaceReactivateView,
    PlaceRetireView,
    PlacesLookupView,
    SaverLoginView,
    SaverPasswordChangeDoneView,
    SaverPasswordChangeView,
    kitchen_sink,
)

urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("goals-places/new/", GoalPlaceCreateView.as_view(), name="goal_place_create"),
    path("money/", MoneyChangeView.as_view(), name="money_change"),
    path("movements/", MovementsView.as_view(), name="movements"),
    path("entries/", EntryView.as_view(), name="entries"),
    path("goals/<int:pk>/close/", GoalCloseView.as_view(), name="goal_close"),
    path("history/", HistoryView.as_view(), name="history"),
    path("history/download/", HistoryDownloadView.as_view(), name="history_download"),
    path("places/", PlacesLookupView.as_view(), name="places_lookup"),
    path("places/<int:pk>/retire/", PlaceRetireView.as_view(), name="place_retire"),
    path("places/<int:pk>/reactivate/", PlaceReactivateView.as_view(), name="place_reactivate"),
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
