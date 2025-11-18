from django.urls import path
from .views import ReserveInventoryView, ReleaseInventoryView

urlpatterns = [
    path("reserve/", ReserveInventoryView.as_view(), name="reserve-inventory"),
    path("release/", ReleaseInventoryView.as_view(), name="release-inventory"),
]
