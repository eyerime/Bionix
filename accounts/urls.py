from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = 'accounts'

urlpatterns = [
    path('login/', views.BionixLoginView.as_view(), name='login'),
    path('logout/', LogoutView.as_view(), name='logout'),
    path('register/', views.register, name='register'),

    path('settings/', views.settings_page, name='settings'),
    path('settings/delete/', views.delete_account, name='delete_account'),
    path('password/change/', views.BionixPasswordChangeView.as_view(), name='password_change'),

    path('password/reset/', views.BionixPasswordResetView.as_view(), name='password_reset'),
    path('password/reset/sent/', views.BionixPasswordResetDoneView.as_view(),
         name='password_reset_done'),
    path('password/reset/<uidb64>/<token>/', views.BionixPasswordResetConfirmView.as_view(),
         name='password_reset_confirm'),
    path('password/reset/complete/', views.BionixPasswordResetCompleteView.as_view(),
         name='password_reset_complete'),
]
