from django.urls import path

from . import views

app_name = "leads"

urlpatterns = [
    path("", views.today, name="today"),
    path("ara/", views.search, name="search"),
    path("ara/kaydet/", views.save_from_google, name="save_from_google"),
    path("instagram/", views.instagram_add, name="instagram_add"),
    path("firma-ekle/", views.manual_add, name="manual_add"),
    path("rapor/", views.report, name="report"),
    path("adaylar/", views.lead_list, name="list"),
    path("adaylar/<int:pk>/", views.lead_detail, name="detail"),
    path("adaylar/<int:pk>/duzenle/", views.lead_edit, name="edit"),
    path("adaylar/<int:pk>/mesaj-attim/", views.quick_contacted, name="quick_contacted"),
    path("adaylar/<int:pk>/temas/", views.log_contact, name="log_contact"),
    path("adaylar/<int:pk>/katalog-gonderdim/", views.quick_catalog_sent, name="quick_catalog_sent"),
    path("adaylar/<int:pk>/telefon/", views.save_phone, name="save_phone"),
    path("adaylar/<int:pk>/web-tara/", views.enrich_lead, name="enrich"),
    path("adaylar/<int:pk>/yazma/", views.toggle_do_not_contact, name="toggle_dnc"),
]
