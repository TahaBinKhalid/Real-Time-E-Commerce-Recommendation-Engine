from django.urls import path
from . import views

app_name = "recommender"

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("product/<int:product_id>/", views.product_detail, name="product_detail"),
    path("interact/<int:product_id>/", views.log_interaction, name="log_interaction"),
    path("cart/add/<int:product_id>/", views.add_to_cart, name="add_to_cart"),
    path("checkout/", views.checkout_view, name="checkout"),
    path("cart/confirm-order/", views.confirm_order, name="confirm_order"),
    path("trends/", views.trends, name="trends"),
    path("evaluation/", views.evaluation, name="evaluation"),
    path("analytics/", views.analytics, name="analytics"),
    path("about/", views.about_dataset, name="about"),
    path("api/analytics-summary/", views.analytics_summary_api, name="analytics_summary_api"),
    path("ml-lab/", views.ml_lab, name="ml_lab"),
]