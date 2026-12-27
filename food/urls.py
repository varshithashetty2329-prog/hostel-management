from django.urls import path

from . import views

app_name = 'food'

urlpatterns = [
    path('', views.food_summary, name='summary'),
    path('save/', views.save_tomorrow_meals, name='save'),
]
