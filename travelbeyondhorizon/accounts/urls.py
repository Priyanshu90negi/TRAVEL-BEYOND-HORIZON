from django.conf import settings
from django.conf.urls.static import static
from django.urls import path

from . import views


urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("ai/assistant/", views.ai_assistant, name="ai_assistant"),
    path("register/", views.register_view, name="register"),
    path("login/", views.login_view, name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("dashboard/", views.user_dashboard, name="dashboard"),
    path("my-bookings/", views.my_bookings, name="my_bookings"),
    path("trekker-dashboard/", views.trekker_dashboard, name="trekker_dashboard"),
    path("company-dashboard/", views.company_dashboard, name="company_dashboard"),
    path("states/", views.state_list, name="states"),
    path("companies/<int:state_id>/", views.company_list, name="companies"),
    path("treks/", views.trek_list, name="trek_list"),
    path("treks/suggest/", views.trek_suggestions, name="trek_suggestions"),
    path("treks/<int:company_id>/", views.trek_list, name="treks"),
    path("trek/<int:trek_id>/", views.trek_detail, name="trek_detail"),
    path("book/<int:trek_id>/", views.book_trek, name="book_trek"),
    path("cancel-booking/<int:booking_id>/", views.cancel_booking, name="cancel_booking"),
]

urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
