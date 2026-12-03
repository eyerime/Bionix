from django.urls import path

from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.home, name='home'),
    path('upload/', views.upload, name='upload'),
    path('documents/<int:pk>/edit/', views.edit_document, name='edit_document'),
    path('documents/<int:pk>/delete/', views.delete_document, name='delete_document'),
    path('goal/', views.set_goal, name='set_goal'),
    path('history/', views.history, name='history'),
    path('unread/', views.unread_documents, name='unread'),
    path('read/<int:pk>/', views.reader, name='reader'),
    path('read/<int:pk>/progress/', views.save_progress, name='save_progress'),
    path('read/<int:pk>/settings/', views.reader_settings, name='reader_settings'),
    path('read/<int:pk>/highlights/', views.highlight_create, name='highlight_create'),
    path('read/<int:pk>/highlights/<int:hid>/', views.highlight_update, name='highlight_update'),
    path('read/<int:pk>/highlights/<int:hid>/delete/', views.highlight_delete, name='highlight_delete'),
]
