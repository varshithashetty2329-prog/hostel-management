from django.urls import path

from . import views

app_name = 'fees'

urlpatterns = [
    path('', views.fee_list, name='fee_list'),
    path('batch-generate/', views.create_batch_fees, name='batch_fees'),
    path('generate/', views.generate_monthly_fees, name='generate_monthly_fees'),
    path('add/', views.single_fee_create, name='single_fee_create'),
    path('my-fees/', views.my_fees, name='my_fees'),
    path('<int:pk>/pay/', views.pay_fee, name='pay_fee'),
    path('<int:pk>/approve/', views.approve_fee, name='approve_fee'),
    path('<int:pk>/reject/', views.reject_fee, name='reject_fee'),
    path('<int:pk>/receipt/', views.fee_receipt, name='receipt'),
]
