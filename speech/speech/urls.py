"""
URL configuration for speech project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from fill import views as fill_views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/fill/', include('fill.urls')),
    path('api/parse-speech/', fill_views.parse_speech, name='parse_speech'),
    path('api/transcribe/', fill_views.transcribe, name='transcribe'),
    path('api/scan-form/', fill_views.scan_form, name='scan_form'),
    path('api/profiles/', fill_views.api_profiles, name='api_profiles'),
    path('api/auto-fill/', fill_views.api_auto_fill, name='api_auto_fill'),
    path('api/save-form/', fill_views.api_save_form, name='api_save_form'),
    path('api/session/', fill_views.api_create_session, name='api_create_session'),
    path('api/session/<int:pk>/', fill_views.api_get_session, name='api_get_session'),
    path('api/session/<int:pk>/update/', fill_views.api_update_session, name='api_update_session'),
    path('api/session/<int:pk>/finalize/', fill_views.api_finalize_session, name='api_finalize_session'),
    path('api/generate-form-html/', fill_views.generate_form_html, name='generate_form_html'),
    path('api/filled-form/<int:pk>/', fill_views.api_get_filled_form, name='api_get_filled_form'),
    path('saved-forms/', fill_views.saved_forms, name='saved_forms'),
    path('', fill_views.home, name='home'),
    path('forms/', fill_views.forms, name='forms'),
    path('fill/', fill_views.fill, name='fill'),
    path('review/', fill_views.review, name='review'),
    path('details/', fill_views.details, name='details'),
    path('details/new/', fill_views.profile_new, name='profile_new'),
    path('details/<int:pk>/', fill_views.profile_view, name='profile_view'),
    path('details/<int:pk>/edit/', fill_views.profile_edit, name='profile_edit'),
    path('details/<int:pk>/delete/', fill_views.profile_delete, name='profile_delete'),
]
