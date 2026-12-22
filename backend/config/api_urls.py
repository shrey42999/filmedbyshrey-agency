from django.urls import path

from accounts import assist, views as acc
from casting import gigs, views as cast
from catalog.views import CatalogView
from core import staff_api as staff
from core import views as core
from portfolio import editor, views as port
from talent import video, views as tal

urlpatterns = [
    # site & master data
    path("site", core.SiteConfigView.as_view()),
    path("catalog", CatalogView.as_view()),
    path("contact", core.ContactView.as_view()),
    path("reports", core.ReportView.as_view()),
    path("notifications", core.NotificationsView.as_view()),
    path("auth/assist/stop", assist.stop),
    # auth
    path("auth/csrf", acc.CsrfView.as_view()),
    path("auth/me", acc.MeView.as_view()),
    path("auth/register", acc.RegisterView.as_view()),
    path("auth/login", acc.LoginView.as_view()),
    path("auth/logout", acc.LogoutView.as_view()),
    path("auth/verify-email", acc.VerifyEmailView.as_view()),
    path("auth/password-reset", acc.PasswordResetRequestView.as_view()),
    path("auth/password-reset/confirm", acc.PasswordResetConfirmView.as_view()),
    path("auth/password-change", acc.PasswordChangeView.as_view()),
    path("auth/deletion-request", acc.DeletionRequestView.as_view()),
    path("client/gigs", gigs.BrandGigs.as_view()),
    path("client/gigs/<uuid:pk>/close", gigs.CloseGig.as_view()),
    path("model/gigs", gigs.ModelGigs.as_view()),
    path("model/gigs/<uuid:pk>/apply", gigs.Apply.as_view()),
    # talent directory
    path("talent", tal.TalentListView.as_view()),
    path("talent/featured", tal.FeaturedView.as_view()),
    path("talent/<str:public_id>", tal.TalentDetailView.as_view()),
    path("portfolio-editor", editor.Editor.as_view()),
    path("packages", port.PackageListView.as_view()),
    path("packages/<slug:slug>", port.PackageDetailView.as_view()),
    path("intro/<uuid:pk>", video.PlayIntro.as_view()),
    path("model/me/intro", video.MyIntro.as_view()),
    # model portal
    path("model/me", tal.MyProfileView.as_view()),
    path("model/me/submit", tal.SubmitView.as_view()),
    path("model/me/visibility", tal.VisibilityView.as_view()),
    path("model/me/social", tal.SocialView.as_view()),
    path("model/me/media", tal.MyMediaView.as_view()),
    path("model/me/media/reorder", tal.MyMediaReorderView.as_view()),
    path("model/me/media/<uuid:media_id>", tal.MyMediaItemView.as_view()),
    path("model/me/media/<uuid:media_id>/preview", tal.MyMediaPreviewView.as_view()),
    path("model/portfolio-enquiries", port.MyPortfolioEnquiriesView.as_view()),
    path("model/bookings", cast.MyBookingsView.as_view()),
    # brand portal
    path("client/organization", acc.MyOrganizationView.as_view()),
    path("client/shortlist", cast.ShortlistView.as_view()),
    path("client/shortlist/<str:public_id>", cast.ShortlistItemView.as_view()),
    path("client/enquiries", cast.ClientEnquiriesView.as_view()),
    path("client/enquiries/<str:reference>", cast.ClientEnquiryDetailView.as_view()),
    path("quotes/<uuid:quote_id>/<str:action>", cast.QuoteRespondView.as_view()),
    path("contracts/<uuid:contract_id>/download", cast.ContractDownloadView.as_view()),
    # staff API
    path("staff/dashboard", staff.DashboardView.as_view()),
    path("staff/enquiries", staff.EnquiryListView.as_view()),
    path("staff/enquiries/<str:reference>", staff.EnquiryUpdateView.as_view()),
    path("staff/models/<str:public_id>/review", staff.ModelReviewView.as_view()),
    path("staff/models/<str:public_id>/badges", staff.ModelBadgesView.as_view()),
    path("staff/models/<str:public_id>/badges/<int:badge_id>", staff.ModelBadgesView.as_view()),
    path("staff/quotes", staff.QuoteCreateView.as_view()),
    path("staff/quotes/<uuid:quote_id>/send", staff.QuoteSendView.as_view()),
    path("staff/bookings", staff.BookingCreateView.as_view()),
    path("staff/bookings/<uuid:booking_id>/confirm", staff.BookingConfirmView.as_view()),
    path("staff/payments", staff.PaymentCreateView.as_view()),
    path("staff/contracts", staff.ContractCreateView.as_view()),
    path("staff/packages", staff.PackageAdminView.as_view()),
    path("staff/packages/<int:pk>", staff.PackageAdminView.as_view()),
]
