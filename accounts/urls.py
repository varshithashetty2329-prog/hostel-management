from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('', views.home_redirect, name='home'),
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('dashboard/', views.dashboard_redirect, name='dashboard_redirect'),
    path('dashboard/admin/', views.admin_dashboard, name='admin_dashboard'),
    path('dashboard/resident/', views.resident_dashboard, name='resident_dashboard'),
    path('dashboard/security/', views.security_dashboard, name='security_dashboard'),
    path('users/', views.user_list, name='user_list'),
    path('users/add/', views.user_create, name='user_create'),
    path('users/<int:pk>/edit/', views.user_edit, name='user_edit'),
    path(
        'users/<int:pk>/toggle-active/',
        views.user_toggle_active,
        name='user_toggle_active',
    ),
]
