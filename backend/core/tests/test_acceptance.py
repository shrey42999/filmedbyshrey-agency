"""Automated checks for the SRS acceptance criteria (section 15) and privacy rules (section 9)."""
import io
import json
import shutil
import tempfile
from datetime import date, timedelta
from unittest.mock import patch

import httpx
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from accounts.models import User
from casting.models import Booking, CampaignEnquiry, Contract, ContractVersion, Payment, Quote
from catalog.models import Language, Location, WorkCategory
from core.models import SiteSettings, StaffNote
from portfolio.models import PortfolioEnquiry, PortfolioPackage
from talent import services as ts
from talent.models import ModelBadge, ModelProfile

TMP = tempfile.mkdtemp()
PRIVATE_STRINGS = ["model-private@example.com", "+919812345678", "secret_insta_handle", "Legal Fullname", "1999-03-04", "STAFF-ONLY-NOTE"]


def jpeg_bytes(w=900, h=1200, with_gps=True):
    img = Image.new("RGB", (w, h), (180, 120, 90))
    buf = io.BytesIO()
    exif = Image.Exif()
    if with_gps:
        exif[0x8825] = {1: "N", 2: (12.0, 58.0, 0.0), 3: "E", 4: (77.0, 35.0, 0.0)}
        exif[0x010F] = "PhoneMaker"
    img.save(buf, "JPEG", exif=exif)
    return buf.getvalue()


@override_settings(MEDIA_ROOT=TMP, PRIVATE_MEDIA_ROOT=f"{TMP}/private", PUBLIC_MEDIA_ROOT=f"{TMP}/public",
                   REST_FRAMEWORK={**__import__("django.conf").conf.settings.REST_FRAMEWORK, "DEFAULT_THROTTLE_CLASSES": []})
class AgencyFlowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.core.management import call_command

        call_command("setup_agency", verbosity=0)

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TMP, ignore_errors=True)

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.ka = Location.objects.get(kind="state", name="Karnataka")
        self.blr = Location.objects.get(kind="city", name="Bengaluru")
        self.mh = Location.objects.get(kind="state", name="Maharashtra")
        self.mum = Location.objects.get(kind="city", name="Mumbai")
        self.hyd = Location.objects.get(kind="city", name="Hyderabad")
        self.hi = Language.objects.get(code="hi")
        self.en = Language.objects.get(code="en")
        self.kn = Language.objects.get(code="kn")
        self.commercial = WorkCategory.objects.get(slug="commercial-advertisement")
        self.staff = User.objects.create_superuser("owner@example.com", "Sup3r-secret-pw")
        self.staffc = APIClient()
        self.staffc.force_login(self.staff)

    # ---------- helpers
    def register_model(self, email="model-private@example.com", phone="9812345678"):
        c = APIClient()
        r = c.post("/api/v1/auth/register", {"role": "model", "email": email, "phone": phone, "password": "Gr8-Model-pass!", "consent": True, "confirm_adult": True, "display_name": "Asha"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return c

    def complete_profile(self, c, followers=125000, work=None, dob=date(1999, 3, 4), langs=None, gender="female"):
        r = c.patch("/api/v1/model/me", {
            "current_state": self.ka.pk, "current_city": self.blr.pk, "current_area": "Indiranagar", "height_cm": 170,
            "display_name": "Asha", "gender": gender, "date_of_birth": dob.isoformat(), "legal_name": "Legal Fullname",
            "home_state": self.ka.pk, "home_city": self.blr.pk, "travel_preference": "selected", "experience_level": "experienced",
            "languages": [{"id": x.pk} for x in (langs or [self.hi, self.en, self.kn])], "category_ids": [self.commercial.pk],
            "work_location_ids": work if work is not None else [self.mum.pk, self.hyd.pk], "publish_consent": True, "session_rate": 15000,
            "bio": "Commercial model with five years of experience.",
        }, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        r = c.post("/api/v1/model/me/social", {"handle": "secret_insta_handle", "url": "https://instagram.com/secret_insta_handle", "followers": followers}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        for i in range(3):
            r = c.post("/api/v1/model/me/media", {"file": SimpleUploadedFile(f"me{i}.jpg", jpeg_bytes(), "image/jpeg"), "consent": "true"}, format="multipart")
            self.assertEqual(r.status_code, 201, r.content)

    def approved_model(self, email, phone, followers, **kw):
        c = self.register_model(email, phone)
        self.complete_profile(c, followers=followers, **kw)
        r = c.post("/api/v1/model/me/submit")
        self.assertEqual(r.status_code, 200, r.content)
        p = ModelProfile.objects.get(user__email=email)
        ts.review_profile(p, "approved", self.staff)
        p.refresh_from_db()
        return p, c

    def brand(self, name="Acme Brand", email="brand@example.com"):
        c = APIClient()
        r = c.post("/api/v1/auth/register", {"role": "client", "email": email, "phone": "9898989898", "password": "Brand-pass-123!", "consent": True,
                                              "organization_name": name, "contact_person": "Ravi"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        return c

    # ---------- tests
    def test_model_registration_profile_and_submit(self):
        c = self.register_model()
        r = c.post("/api/v1/model/me/submit")
        self.assertEqual(r.status_code, 400)  # incomplete
        self.complete_profile(c)
        me = c.get("/api/v1/model/me").json()
        self.assertEqual(me["status"], "draft")
        self.assertEqual(len(me["media"]), 3)
        self.assertEqual(me["instagram"]["followers_reported"], 125000)
        self.assertEqual(sorted(me["work_location_ids"]), sorted([self.mum.pk, self.hyd.pk]))
        self.assertEqual(c.post("/api/v1/model/me/submit").status_code, 200)
        self.assertEqual(ModelProfile.objects.get(public_id=me["public_id"]).status, "submitted")

    def test_profile_only_photo_review(self):
        c = self.register_model()
        self.complete_profile(c)
        profile = ModelProfile.objects.get()
        url = "/api/v1/model/me/media"
        for photo in profile.media.all():
            self.assertEqual(c.delete(f"{url}/{photo.pk}").status_code, 204)
        self.assertEqual(c.post("/api/v1/model/me/submit").status_code, 400)

        def upload():
            data = {"file": SimpleUploadedFile("me.jpg", jpeg_bytes(), "image/jpeg"), "consent": "true"}
            self.assertEqual(c.post(url, data, format="multipart").status_code, 201)

        upload()
        photo = profile.media.get()
        self.assertFalse(photo.public_image)
        self.assertEqual(c.post("/api/v1/model/me/submit").status_code, 200)
        self.assertEqual(c.delete(f"{url}/{photo.pk}").status_code, 400)
        profile.refresh_from_db()
        ts.review_profile(profile, "approved", self.staff)
        photo.refresh_from_db()
        self.assertTrue(photo.public_image)
        self.assertEqual(c.delete(f"{url}/{photo.pk}").status_code, 400)
        upload()
        self.assertTrue(profile.media.exclude(pk=photo.pk).get().public_image)
        self.assertEqual(c.delete(f"{url}/{photo.pk}").status_code, 204)
        self.assertTrue(profile.media.get().is_cover)

    def test_admin_profile_access(self):
        from core.models import AuditLog
        model = self.register_model()
        self.brand()
        u = User.objects.get(role="model")
        b = User.objects.get(role="client")
        staff = self.staffc
        url = f"/staff/accounts/user/{u.pk}/assist/"
        self.assertContains(staff.get("/staff/accounts/user/"), url)
        self.assertContains(staff.get(url), u.email)
        self.assertEqual(staff.get("/api/v1/auth/me").json()["id"], str(self.staff.pk))
        self.assertEqual(model.post(url).status_code, 302)
        self.assertNotIn("assist", model.session)
        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.force_login(self.staff)
        self.assertEqual(csrf_client.post(url).status_code, 403)
        self.assertNotIn("assist", csrf_client.session)
        self.assertEqual(staff.post(f"/staff/accounts/user/{self.staff.pk}/assist/").status_code, 403)
        self.assertRedirects(staff.post(url), "/model/profile", fetch_redirect_response=False)
        self.assertTrue(staff.get("/api/v1/auth/me").json()["assisted"])
        staff.credentials(HTTP_X_ASSIST_ACCOUNT=str(u.pk))
        self.assertEqual(staff.patch("/api/v1/model/me", {"display_name": "Sky"}, format="json").status_code, 200)
        self.assertEqual(model.get("/api/v1/model/me").json()["display_name"], "Sky")
        self.assertTrue(AuditLog.objects.filter(actor=self.staff, action="assist:edit", object_id=str(u.pk)).exists())
        self.assertEqual(staff.get("/api/v1/model/gigs").status_code, 200)
        self.assertEqual(staff.get("/api/v1/talent").status_code, 403)
        self.assertEqual(staff.get("/api/v1/staff/dashboard").status_code, 403)
        for path in ("auth/password-change", "auth/deletion-request", "auth/logout"):
            self.assertEqual(staff.post("/api/v1/" + path).status_code, 403)
        self.assertRedirects(staff.post(f"/staff/accounts/user/{b.pk}/assist/"), "/brand/company", fetch_redirect_response=False)
        org = "/api/v1/client/organization"
        self.assertEqual(staff.patch(org, {"name": "Stale"}).status_code, 409)
        staff.credentials(HTTP_X_ASSIST_ACCOUNT=str(b.pk))
        staff.credentials()
        for path in ("talent", "client/shortlist", "client/gigs", "client/enquiries", "notifications"):
            self.assertEqual(staff.get("/api/v1/" + path).status_code, 200, path)
        self.assertEqual(staff.patch(org, {"name": "Missing header"}).status_code, 403)
        staff.credentials(HTTP_X_ASSIST_ACCOUNT=str(b.pk))
        self.assertEqual(staff.get("/api/v1/model/gigs").status_code, 403)
        today = timezone.localdate()
        gig = dict(title="Lookbook", city="Bengaluru", requirements="Two outdoor looks", budget="₹5000",
                   deadline=today, shoot_date=today + timedelta(days=2))
        self.assertEqual(staff.post("/api/v1/client/gigs", gig).status_code, 201)
        self.assertEqual(staff.patch(org, {"name": "Brand Studio"}, format="json").status_code, 200)
        self.assertEqual(b.organization.name, "Brand Studio")
        self.assertEqual(staff.post("/api/v1/auth/assist/stop").status_code, 200)
        staff.credentials()
        self.assertEqual(staff.get("/api/v1/auth/me").json()["id"], str(self.staff.pk))
        staff.post(url)
        session = staff.session
        session["assist"]["until"] = 0
        session.save()
        self.assertFalse(staff.get("/api/v1/auth/me").json().get("assisted"))
        staff.post(url)
        u.is_active = False
        u.save()
        self.assertFalse(staff.get("/api/v1/auth/me").json().get("assisted"))

    def test_staff_publish_complete_draft(self):
        c = self.register_model()
        self.complete_profile(c)
        p = ModelProfile.objects.get()
        url = f"/staff/talent/modelprofile/{p.pk}/review/"
        consent = p.publish_consent_at
        p.publish_consent_at = None
        p.save()
        self.assertContains(self.staffc.post(url, {"decision": "approved"}), "give consent")
        p.refresh_from_db()
        self.assertEqual(p.status, "draft")
        self.assertIsNone(p.submitted_at)
        p.publish_consent_at = consent
        p.save()
        self.assertEqual(self.staffc.post(url, {"decision": "approved"}).status_code, 302)
        p.refresh_from_db()
        self.assertEqual(p.status, "approved")
        self.assertTrue(p.submitted_at)
        self.assertTrue(p.approved_at)
        self.assertTrue(self.brand().get("/api/v1/talent/" + p.public_id).json()["cover_url"])

    def test_preview_submission(self):
        c = self.register_model()
        url = "/api/v1/model/me"
        self.assertTrue(c.get(url).json()["detail_problems"])
        consent = {"publish_consent": True}
        self.assertEqual(c.post(url + "/submit", consent, format="json").status_code, 400)
        self.assertFalse(c.get(url).json()["publish_consent"])
        self.complete_profile(c)
        c.patch(url, {"publish_consent": False}, format="json")
        profile = ModelProfile.objects.get()
        for photo in profile.media.all():
            c.delete(f"{url}/media/{photo.pk}")
        self.assertEqual(c.get(url).json()["detail_problems"], [])
        self.assertEqual(c.post(url + "/submit", consent, format="json").status_code, 400)
        self.assertFalse(c.get(url).json()["publish_consent"])
        c.post(url + "/media", {"file": SimpleUploadedFile("one.jpg", jpeg_bytes(), "image/jpeg"), "consent": "true"}, format="multipart")
        self.assertEqual(c.post(url + "/submit").status_code, 400)
        result = c.post(url + "/submit", consent, format="json").json()
        self.assertEqual(result["status"], "submitted")
        self.assertTrue(result["publish_consent"])

    def test_required_model_details(self):
        c = self.register_model()
        self.complete_profile(c)
        url = "/api/v1/model/me"
        p = ModelProfile.objects.get()
        for field, empty in (("legal_name", " "), ("height_cm", None), ("home_state_id", None),
                             ("home_city_id", None), ("current_state_id", None), ("current_city_id", None), ("current_area", " "),
                             ("instagram_handle", ""), ("followers_reported", None)):
            with self.subTest(field=field):
                ModelProfile.objects.filter(pk=p.pk).update(**{field: empty})
                self.assertEqual(c.post(url + "/submit").status_code, 400)
                ModelProfile.objects.filter(pk=p.pk).update(**{field: getattr(p, field)})
        r = c.patch(url, {"instagram": {"handle": "@model", "followers": 0}}, format="json")
        self.assertEqual(r.json()["instagram"]["followers_reported"], 0)
        self.assertEqual(r.json()["instagram"]["handle"], "model")
        self.assertEqual(c.post(url + "/submit").json()["status"], "submitted")
        self.assertEqual(c.patch(url, {"legal_name": ""}, format="json").status_code, 400)
        self.assertEqual(c.patch(url + "/social", {"followers": None}, format="json").status_code, 400)

    def test_bio_rejects_contact_details(self):
        c = self.register_model()
        r = c.patch("/api/v1/model/me", {"bio": "DM me on insta @asha.models or call 9876543210"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_unapproved_and_suspended_not_retrievable(self):
        c = self.register_model()
        self.complete_profile(c)
        c.post("/api/v1/model/me/submit")
        p = ModelProfile.objects.get(user__email="model-private@example.com")
        brand = self.brand()
        self.assertEqual(brand.get(f"/api/v1/talent/{p.public_id}").status_code, 404)
        self.assertEqual(brand.get("/api/v1/talent").json()["count"], 0)
        ts.review_profile(p, "approved", self.staff)
        self.assertEqual(brand.get(f"/api/v1/talent/{p.public_id}").status_code, 200)
        cover = brand.get(f"/api/v1/talent/{p.public_id}").json()["cover_url"]
        ts.set_visibility(p, "suspended", self.staff, reason="test")
        self.assertEqual(brand.get(f"/api/v1/talent/{p.public_id}").status_code, 404)
        self.assertEqual(brand.get("/api/v1/talent").json()["count"], 0)
        # Public image copies are removed while suspended.
        import os
        from core.storage import public_storage
        self.assertTrue(cover)
        self.assertFalse(os.path.exists(public_storage().path(cover.replace("/media/public/", ""))))

    def test_admin_reviews_pending_edits_before_publish(self):
        p, c = self.approved_model("model-private@example.com", "9812345678", 125000)
        r = c.patch("/api/v1/model/me", {"bio": "Updated bio text", "availability_notes": "Weekends"}, format="json")
        self.assertTrue(r.json()["saved_pending_review"])
        p.refresh_from_db()
        self.assertNotEqual(p.bio, "Updated bio text")  # material change waits for review
        self.assertEqual(p.availability_notes, "Weekends")  # non-material applies
        ts.apply_pending_changes(p, self.staff)
        p.refresh_from_db()
        self.assertEqual(p.bio, "Updated bio text")

    def test_work_location_search(self):
        p, _ = self.approved_model("model-private@example.com", "9812345678", 125000)
        brand = self.brand()
        ids = lambda q: [x["public_id"] for x in brand.get("/api/v1/talent?" + q).json()["results"]]  # noqa: E731
        self.assertIn(p.public_id, ids(f"work_city={self.mum.slug}"))
        self.assertIn(p.public_id, ids(f"work_city={self.blr.slug}"))  # home city counts
        delhi = Location.objects.get(kind="city", name="New Delhi")
        self.assertNotIn(p.public_id, ids(f"work_city={delhi.slug}"))

    def test_follower_thresholds_and_combined_filters(self):
        a, _ = self.approved_model("a@example.com", "9811111111", 100000)
        b, _ = self.approved_model("b@example.com", "9822222222", 125000)
        c, _ = self.approved_model("c@example.com", "9833333333", 99999)
        d, _ = self.approved_model("d@example.com", "9844444444", 0)
        ModelProfile.objects.filter(pk=d.pk).update(instagram_followers=None, followers_reported=None)  # legacy profile
        e, _ = self.approved_model("e@example.com", "9855555555", 500000, langs=[self.hi])
        brand = self.brand()
        res = lambda q: sorted(x["public_id"] for x in brand.get("/api/v1/talent?" + q).json()["results"])  # noqa: E731
        self.assertEqual(res("min_followers=100000"), sorted([a.public_id, b.public_id, e.public_id]))
        self.assertEqual(res("min_followers=100k"), sorted([a.public_id, b.public_id, e.public_id]))
        self.assertNotIn(d.public_id, res("min_followers=10k"))
        self.assertIn(d.public_id, res(""))  # unknown still listed with no threshold
        q = f"work_city={self.mum.slug}&category={self.commercial.slug}&language=hi&language=en&language_match=all&age_min=22&age_max=28&min_followers=100000&gender=female"
        self.assertEqual(res(q), sorted([a.public_id, b.public_id]))  # e lacks English
        self.assertEqual(res("language=en&language=kn&language_match=any&min_followers=500000"), [])
        card = next(x for x in brand.get("/api/v1/talent?sort=followers_desc").json()["results"] if x["public_id"] == c.public_id)
        self.assertEqual(card["followers_display"], "99.9K")
        self.assertEqual(card["followers_band"], "50K–99.9K")
        order = [x["public_id"] for x in brand.get("/api/v1/talent?sort=followers_desc").json()["results"]]
        self.assertEqual(order[0], e.public_id)
        self.assertEqual(order[-1], d.public_id)  # unknown last

    def test_shortlist_and_enquiry_and_assignment(self):
        a, _ = self.approved_model("a@example.com", "9811111111", 100000)
        b, _ = self.approved_model("b@example.com", "9822222222", 125000)
        brand = self.brand()
        for p in (a, b):
            self.assertEqual(brand.post("/api/v1/client/shortlist", {"public_id": p.public_id}, format="json").status_code, 201)
        self.assertEqual(len(brand.get("/api/v1/client/shortlist").json()), 2)
        payload = {"model_ids": [a.public_id, b.public_id], "title": "Summer campaign", "project_type": "ecommerce", "brief": "Catalogue shoot",
                   "dates_tbd": True, "duration_tbd": True, "state": self.ka.pk, "city": self.blr.pk, "number_of_models": 2, "budget_type": "quote", "consent": True}
        r = brand.post("/api/v1/client/enquiries", payload, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        ref = r.json()["reference"]
        self.assertTrue(ref.startswith("CE-"))
        r = self.staffc.patch(f"/api/v1/staff/enquiries/{ref}", {"assigned_to": str(self.staff.pk)}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(CampaignEnquiry.objects.get(reference=ref).status, "assigned")
        # unavailable model is detected
        ts.set_visibility(b, "hidden", self.staff, reason="x")
        r = brand.post("/api/v1/client/enquiries", payload, format="json")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(r.json()["unavailable"], [b.public_id])
        # general enquiry without models
        payload2 = {**payload, "model_ids": []}
        self.assertEqual(brand.post("/api/v1/client/enquiries", payload2, format="json").status_code, 201)

    @override_settings(WHATSAPP_ALERT_MODE="template", WHATSAPP_PHONE_ID="123456",
                       WHATSAPP_ACCESS_TOKEN="test-only", WHATSAPP_ALERT_TO="12025550123",
                       WHATSAPP_TEMPLATE="agency_booking_enquiry", SITE_URL="https://agency.example")
    def test_booking_alert_after_commit(self):
        from casting.tasks import send_enquiry_alert

        model, _ = self.approved_model("model@example.com", "9811111111", 100000)
        brand = self.brand()
        payload = {"model_ids": [model.public_id], "title": "Campaign", "project_type": "print",
                   "brief": "Private details", "dates_tbd": True, "duration_tbd": True, "state": self.ka.pk,
                   "number_of_models": 1, "budget_type": "quote", "consent": True}
        with patch.object(send_enquiry_alert, "delay") as queue:
            with self.captureOnCommitCallbacks(execute=True):
                result = brand.post("/api/v1/client/enquiries", payload, format="json")
                self.assertEqual(result.status_code, 201, result.content)
                queue.assert_not_called()
            enquiry = CampaignEnquiry.objects.get(reference=result.json()["reference"])
            queue.assert_called_once_with(str(enquiry.pk))
            queue.reset_mock()
            with self.captureOnCommitCallbacks(execute=True):
                response = brand.post("/api/v1/client/enquiries", {**payload, "consent": False}, format="json")
                self.assertEqual(response.status_code, 400)
            queue.assert_not_called()
            with self.assertLogs("django.test", level="ERROR"), self.captureOnCommitCallbacks(execute=True):
                queue.side_effect = ConnectionError("broker down")
                response = brand.post("/api/v1/client/enquiries", {**payload, "model_ids": []}, format="json")
                self.assertEqual(response.status_code, 201)
            self.assertTrue(CampaignEnquiry.objects.filter(reference=response.json()["reference"]).exists())

        def mock_meta(request):
            self.assertTrue(request.url.path.endswith("/123456/messages"))
            body = json.loads(request.content)
            self.assertEqual(body["to"], "12025550123")
            self.assertEqual(body["template"]["name"], "agency_booking_enquiry")
            params = body["template"]["components"][0]["parameters"]
            self.assertEqual([param["text"] for param in params], [
                enquiry.reference, "Acme Brand", model.public_id,
                f"https://agency.example/staff/casting/campaignenquiry/{enquiry.pk}/change/",
            ])
            return httpx.Response(200, json={"messaging_product": "whatsapp",
                "contacts": [{"input": body["to"], "wa_id": body["to"]}],
                "messages": [{"id": "wamid.mock", "message_status": "accepted"}]})

        transport = httpx.MockTransport(mock_meta)
        with patch("casting.tasks.httpx.Client", return_value=httpx.Client(transport=transport)) as client:
            send_enquiry_alert(str(enquiry.pk))
            client.assert_called_once()

    def test_private_data_never_exposed_to_clients_or_guests(self):
        p, _ = self.approved_model("model-private@example.com", "9812345678", 125000)
        StaffNote.objects.create(target=p, author=self.staff, body="STAFF-ONLY-NOTE")
        brand = self.brand()
        guest = APIClient()
        for client in (brand, guest):
            for url in ("/api/v1/talent", f"/api/v1/talent/{p.public_id}", "/api/v1/talent/featured", f"/api/v1/talent?q={p.public_id}"):
                body = client.get(url).content.decode()
                for s in PRIVATE_STRINGS:
                    self.assertNotIn(s, body, f"{s} leaked via {url}")
                self.assertNotIn("instagram.com", body)
                self.assertNotIn("15000", body.replace("125000", ""))  # rate hidden under request_quote policy
        # Search by private fields finds nothing
        for q in ("secret_insta_handle", "Legal", "9812345678", "model-private"):
            self.assertEqual(brand.get(f"/api/v1/talent?q={q}").json()["count"], 0)
        self.assertEqual(guest.get(f"/api/v1/talent/{p.public_id}").status_code, 403)
        # Private media endpoints are not reachable by other users
        m = p.media.first()
        self.assertEqual(brand.get(f"/api/v1/model/me/media/{m.id}/preview").status_code, 404)
        self.assertEqual(guest.get(f"/api/v1/model/me/media/{m.id}/preview").status_code, 404)
        self.assertIn(brand.get(f"/staff/files/media_original/{m.id}/").status_code, (302, 403, 404))
        # Public derivative carries no EXIF/GPS
        url = brand.get(f"/api/v1/talent/{p.public_id}").json()["gallery"][0]["url"]
        from core.storage import public_storage
        img = Image.open(public_storage().path(url.replace("/media/public/", "")))
        self.assertEqual(len(img.getexif()), 0)

    def test_login_required_policy(self):
        p, _ = self.approved_model("model-private@example.com", "9812345678", 125000)
        s = SiteSettings.get()
        s.guest_access = "login"
        s.save()
        self.assertEqual(APIClient().get("/api/v1/talent").status_code, 403)
        self.assertEqual(APIClient().get(f"/api/v1/talent/{p.public_id}").status_code, 403)

    def test_cross_tenant_isolation(self):
        a, mc = self.approved_model("a@example.com", "9811111111", 100000)
        b1 = self.brand("Brand One", "one@example.com")
        b2 = self.brand("Brand Two", "two@example.com")
        payload = {"model_ids": [a.public_id], "title": "T", "project_type": "print", "brief": "B", "dates_tbd": True, "duration_tbd": True,
                   "state": self.ka.pk, "number_of_models": 1, "budget_type": "quote", "consent": True}
        ref = b1.post("/api/v1/client/enquiries", payload, format="json").json()["reference"]
        self.assertEqual(b2.get(f"/api/v1/client/enquiries/{ref}").status_code, 404)
        self.assertEqual(len(b2.get("/api/v1/client/enquiries").json()), 0)
        e = CampaignEnquiry.objects.get(reference=ref)
        q = self.staffc.post("/api/v1/staff/quotes", {"enquiry": ref, "send": True, "lines": [{"line_type": "model_fee", "description": "Model fee", "model": a.public_id, "unit_price_paise": 2500000, "model_payout_paise": 2000000}]}, format="json").json()
        self.assertEqual(b2.post(f"/api/v1/quotes/{q['id']}/accept").status_code, 404)
        self.assertEqual(mc.post(f"/api/v1/quotes/{q['id']}/accept").status_code, 404)
        # Client sees the quote but never the payout
        body = b1.get(f"/api/v1/client/enquiries/{ref}").content.decode()
        self.assertIn("2500000", body)
        self.assertNotIn("2000000", body)
        self.assertNotIn("payout", body)
        # Model cannot reach another model's private data or staff APIs
        other, oc = self.approved_model("b@example.com", "9822222222", 5000)
        self.assertEqual(oc.get("/api/v1/staff/enquiries").status_code, 403)
        self.assertEqual(oc.get(f"/api/v1/model/me/media/{a.media.first().id}/preview").status_code, 404)
        self.assertEqual(b1.get("/api/v1/model/me").status_code, 403)
        # Contracts only to the right party
        b = Booking.objects.create(campaign_enquiry=e, starts_at=timezone.now() + timedelta(days=3), ends_at=timezone.now() + timedelta(days=3, hours=8), location_summary="Bengaluru")
        ct = Contract.objects.create(booking=b, title="Client agreement", party_type="client", shared_with_party=True)
        ContractVersion.objects.create(contract=ct, file=SimpleUploadedFile("c.pdf", b"%PDF-1.4 test"), uploaded_by=self.staff)
        self.assertEqual(b1.get(f"/api/v1/contracts/{ct.id}/download").status_code, 200)
        self.assertEqual(b2.get(f"/api/v1/contracts/{ct.id}/download").status_code, 404)
        self.assertEqual(mc.get(f"/api/v1/contracts/{ct.id}/download").status_code, 404)

    def test_portfolio_section_order(self):
        url = "/api/v1/portfolio-editor"
        public = "/api/v1/packages"
        guest = APIClient()
        for group, action in [("results", "package_order"), ("categories", "category_order")]:
            ids = [item["id"] for item in guest.get(public).json()[group]]
            self.assertGreater(len(ids), 1)
            ids.reverse()
            payload = {"op": action, "ids": ids}
            self.assertEqual(guest.post(url, payload, format="json").status_code, 403)
            self.assertEqual(self.staffc.post(url, payload, format="json").status_code, 200)
            for invalid in (ids[:-1], ids[1:] + [ids[-1]]):
                result = self.staffc.post(url, {"op": action, "ids": invalid}, format="json")
                self.assertEqual(result.status_code, 400)
            self.assertEqual([item["id"] for item in guest.get(public).json()[group]], ids)

    def test_visual_portfolio_editor(self):
        from portfolio.models import ShootCategory, ShootPhoto
        import uuid

        url = "/api/v1/portfolio-editor"
        guest = APIClient()
        for c in (guest, self.brand(), self.register_model()):
            self.assertEqual(c.get(url).status_code, 403)
            self.assertEqual(c.post(url, {"op": "category", "name": "Hidden"}).status_code, 403)
        self.assertContains(self.staffc.get("/staff/"), "/portfolio-editor")
        staff = self.staffc
        pkg = staff.get(url).json()["results"][0]
        pkg.update(op="package", price_paise="4750.50", inclusions="Portraits", exclusions="", summary="Studio")
        result = staff.post(url, pkg, format="json")
        self.assertEqual(result.status_code, 200, result.content)
        self.assertEqual(PortfolioPackage.objects.get(pk=pkg["id"]).price_paise, 475050)
        self.assertEqual(staff.post(url, {"op": "category", "name": "Portraits"}).status_code, 200)
        cat = ShootCategory.objects.get(name="Portraits")
        for j in range(2):
            uid = str(uuid.uuid4())
            image = jpeg_bytes() + (b" " * 16000000 if j else b"")
            size = 4194304
            for offset in range(0, len(image), size):
                result = staff.post(url, {"op": "upload", "upload": uid, "category": cat.pk, "rights": "yes",
                    "offset": offset, "last": "yes" if offset+size >= len(image) else "no",
                    "file": SimpleUploadedFile("part", image[offset:offset+size])}, format="multipart")
                self.assertEqual(result.status_code, 200, result.content)
            with cat.photos.last().original.open() as fp:
                self.assertEqual(fp.read(), image)
        ids = [photo.pk for photo in cat.photos.all()][::-1]
        self.assertEqual(staff.post(url, {"op": "order", "ids": ids}, format="json").status_code, 200)
        self.assertEqual(staff.post(url, {"op": "order", "ids": ids[:1]}, format="json").status_code, 400)
        gallery = guest.get("/api/v1/packages").json()["categories"][-1]
        self.assertEqual([x["id"] for x in gallery["photos"]], ids)
        self.assertNotIn("caption", gallery["photos"][0])
        self.assertNotIn("original", gallery["photos"][0])
        self.assertEqual(staff.post(url, {"op": "hide", "id": ids[0]}).status_code, 200)
        self.assertFalse(ShootPhoto.objects.get(pk=ids[0]).is_active)

    def test_public_gallery(self):
        from portfolio.models import ShootCategory
        from portfolio.admin import PackageForm
        cat = ShootCategory.objects.get(name="Western")
        url = f"/staff/portfolio/shootcategory/{cat.pk}/change/"
        self.assertContains(self.staffc.get(url), "photos-TOTAL_FORMS")
        result = self.staffc.post(url, {
            "name": cat.name, "sort_order": 0, "is_active": "on",
            "photos-TOTAL_FORMS": 1, "photos-INITIAL_FORMS": 0,
            "photos-0-image": SimpleUploadedFile("work.jpg", jpeg_bytes(), "image/jpeg"),
            "photos-0-sort_order": 0, "photos-0-is_active": "on", "photos-0-rights_confirmed": "on",
        })
        self.assertEqual(result.status_code, 302)
        self.assertTrue(cat.photos.get().image.name.endswith(".webp"))
        ShootCategory.objects.create(name="New category")
        pkg = PortfolioPackage.objects.first()
        form = PackageForm(instance=pkg)
        self.assertEqual(form.initial["price_paise"], pkg.price_paise // 100)
        for client in [APIClient(), self.brand(), self.register_model()]:
            data = client.get("/api/v1/packages").json()
            self.assertEqual(len(data["categories"]), 8)
            self.assertTrue(data["categories"][0]["photos"])
            self.assertEqual(client.get("/api/v1/packages/" + pkg.slug).status_code, 200)
        cat.photos.update(is_active=False)
        self.assertFalse(APIClient().get("/api/v1/packages").json()["categories"][0]["photos"])
        cat.is_active = False
        cat.save()
        self.assertNotIn(cat.name, [c["name"] for c in APIClient().get("/api/v1/packages").json()["categories"]])

    def test_packages_and_price_snapshot(self):
        c = self.register_model()
        r = c.get("/api/v1/packages").json()["results"]
        self.assertEqual([p["price_paise"] for p in r], [300000, 400000, 500000, 600000])
        self.assertEqual([(p["edited_photos"], p["reels"]) for p in r], [(10, 0), (10, 1), (15, 1), (20, 1)])
        self.assertEqual([p["makeup"] for p in r], ["not_included", "not_included", "included", "included"])
        self.assertEqual([p["dress_jewellery"] for p in r], [False, False, False, True])
        pkg = PortfolioPackage.objects.get(slug="makeup-reel")
        r = c.post("/api/v1/model/portfolio-enquiries", {"package": pkg.pk, "city": self.blr.pk, "theme": "fashion"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        pkg.price_paise = 550000
        pkg.save()
        e = PortfolioEnquiry.objects.get(reference=r.json()["reference"])
        self.assertEqual(e.price_paise_snapshot, 500000)
        self.assertEqual(c.get("/api/v1/model/portfolio-enquiries").json()[0]["price_paise"], 500000)

    def test_featured_flow_and_badges(self):
        p, c = self.approved_model("model-private@example.com", "9812345678", 3000)
        # Model can't self-assign: no writable field
        c.patch("/api/v1/model/me", {"featured": True, "status": "approved", "instagram_followers": 999999}, format="json")
        p.refresh_from_db()
        self.assertEqual(p.instagram_followers, 3000)
        self.assertFalse(ModelBadge.objects.filter(model=p).exists())
        self.assertEqual(c.post(f"/api/v1/staff/models/{p.public_id}/badges", {"badge_type": "featured"}, format="json").status_code, 403)
        pkg = PortfolioPackage.objects.get(slug="premium-all-in-one")
        ref = c.post("/api/v1/model/portfolio-enquiries", {"package": pkg.pk, "city": self.blr.pk}, format="json").json()["reference"]
        e = PortfolioEnquiry.objects.get(reference=ref)
        # Not delivered yet -> refused
        r = self.staffc.post(f"/api/v1/staff/models/{p.public_id}/badges", {"badge_type": "featured", "source": "portfolio_shoot", "portfolio_enquiry": ref, "reason": "Shoot"}, format="json")
        self.assertEqual(r.status_code, 400)
        for st in ("contacted", "confirmed", "shoot_completed", "delivered"):
            self.staffc.patch(f"/api/v1/staff/enquiries/{ref}", {"status": st}, format="json")
        e.refresh_from_db()
        self.assertEqual(e.status, "delivered")
        e.eligible_for_featured = True
        e.save()
        r = self.staffc.post(f"/api/v1/staff/models/{p.public_id}/badges", {"badge_type": "featured", "source": "portfolio_shoot", "portfolio_enquiry": ref, "reason": "Delivered Premium shoot"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        brand = self.brand()
        card = brand.get(f"/api/v1/talent/{p.public_id}").json()
        self.assertTrue(card["featured"])
        self.assertFalse(card["verified"])  # featured != verified
        self.assertIn(p.public_id, [x["public_id"] for x in brand.get("/api/v1/talent?featured=1").json()["results"]])
        self.assertEqual(brand.get("/api/v1/talent?verified=1").json()["count"], 0)
        # Verified cannot come from a shoot
        r = self.staffc.post(f"/api/v1/staff/models/{p.public_id}/badges", {"badge_type": "verified", "source": "portfolio_shoot", "reason": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        # Expired badge disappears from display and ranking
        ModelBadge.objects.filter(model=p, badge_type="featured").update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertFalse(brand.get(f"/api/v1/talent/{p.public_id}").json()["featured"])
        self.assertEqual(brand.get("/api/v1/talent/featured").json()["results"], [])

    def test_quote_booking_payment_contract_lifecycle(self):
        a, mc = self.approved_model("a@example.com", "9811111111", 100000)
        brand = self.brand()
        payload = {"model_ids": [a.public_id], "title": "TVC", "project_type": "tvc", "brief": "B", "dates_tbd": True, "duration_tbd": True,
                   "state": self.ka.pk, "number_of_models": 1, "budget_type": "total", "budget": 50000, "consent": True}
        ref = brand.post("/api/v1/client/enquiries", payload, format="json").json()["reference"]
        lines = [{"line_type": "model_fee", "description": "Model fee", "model": a.public_id, "unit_price_paise": 3000000, "model_payout_paise": 2400000},
                 {"line_type": "agency_fee", "description": "Agency fee", "unit_price_paise": 600000}]
        q1 = self.staffc.post("/api/v1/staff/quotes", {"enquiry": ref, "lines": lines, "send": True}, format="json").json()
        q2 = self.staffc.post("/api/v1/staff/quotes", {"enquiry": ref, "lines": lines[:1], "send": True, "tax_paise": 540000}, format="json").json()
        self.assertEqual(Quote.objects.get(pk=q1["id"]).status, "superseded")
        self.assertEqual(brand.post(f"/api/v1/quotes/{q1['id']}/accept").status_code, 400)
        r = brand.post(f"/api/v1/quotes/{q2['id']}/accept")
        self.assertEqual(r.json()["status"], "accepted")
        self.assertEqual(brand.post(f"/api/v1/quotes/{q2['id']}/accept").status_code, 200)  # idempotent
        self.assertEqual(Quote.objects.get(pk=q2["id"]).total_paise, 3540000)
        # Payment can't be marked paid without verification details; idempotent by key
        b = self.staffc.post("/api/v1/staff/bookings", {"enquiry": ref, "accepted_quote": q2["id"], "starts_at": (timezone.now() + timedelta(days=5)).isoformat(),
                                                         "ends_at": (timezone.now() + timedelta(days=5, hours=8)).isoformat(), "location_summary": "Bengaluru",
                                                         "models": [{"public_id": a.public_id, "consent": True, "payout_paise": 2400000}], "confirm": True}, format="json")
        self.assertEqual(b.status_code, 201, b.content)
        self.assertEqual(b.json()["status"], "confirmed")
        bad = self.staffc.post("/api/v1/staff/payments", {"booking": b.json()["id"], "amount_paise": 1000000, "kind": "advance", "status": "paid"}, format="json")
        self.assertEqual(bad.status_code, 400)
        body = {"booking": b.json()["id"], "amount_paise": 1000000, "kind": "advance", "status": "paid", "method": "upi", "reference": "UTR123", "paid_at": timezone.now().isoformat(), "idempotency_key": "k-1"}
        r1 = self.staffc.post("/api/v1/staff/payments", body, format="json")
        r2 = self.staffc.post("/api/v1/staff/payments", body, format="json")
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(Payment.objects.count(), 1)
        # Overlapping booking for same model is blocked unless overridden
        e = CampaignEnquiry.objects.get(reference=ref)
        b2 = self.staffc.post("/api/v1/staff/bookings", {"enquiry": ref, "accepted_quote": q2["id"], "starts_at": (timezone.now() + timedelta(days=5, hours=2)).isoformat(),
                                                          "ends_at": (timezone.now() + timedelta(days=5, hours=4)).isoformat(), "location_summary": "Bengaluru",
                                                          "models": [{"public_id": a.public_id, "consent": True}], "confirm": True}, format="json")
        self.assertEqual(b2.status_code, 400)
        # No contact released after payment/booking
        detail = brand.get(f"/api/v1/client/enquiries/{ref}").content.decode()
        for s in ("a@example.com", "9811111111", "secret_insta_handle", "2400000"):
            self.assertNotIn(s, detail)
        mb = mc.get("/api/v1/model/bookings").content.decode()
        self.assertNotIn("brand@example.com", mb)
        self.assertNotIn("9898989898", mb)
        self.assertNotIn(e.organization.name, mb)
        # Client cannot create payments
        self.assertEqual(brand.post("/api/v1/staff/payments", body, format="json").status_code, 403)

    def test_status_transitions_enforced(self):
        brand = self.brand()
        ref = brand.post("/api/v1/client/enquiries", {"title": "T", "project_type": "print", "brief": "B", "dates_tbd": True, "duration_tbd": True,
                                                       "state": self.ka.pk, "number_of_models": 1, "budget_type": "quote", "consent": True}, format="json").json()["reference"]
        r = self.staffc.patch(f"/api/v1/staff/enquiries/{ref}", {"status": "completed"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_staff_password_sign_in(self):
        c = APIClient()
        self.assertEqual(c.get("/staff/").status_code, 302)
        self.assertEqual(c.get("/api/v1/staff/enquiries").status_code, 403)
        credentials = {"email": "owner@example.com", "password": "Sup3r-secret-pw"}
        r = c.post("/staff/login/?next=https://example.org/", credentials)
        self.assertRedirects(r, "/staff/")
        self.assertEqual(c.get("/api/v1/staff/enquiries").status_code, 200)
        c.post("/staff/logout/")
        self.assertEqual(c.get("/staff/").status_code, 302)
        self.brand()
        c.post("/staff/login/", {"email": "brand@example.com", "password": "Brand-pass-123!"})
        self.assertEqual(c.get("/staff/").status_code, 302)
        # Staff can't use the public login
        r = APIClient().post("/api/v1/auth/login", {"email": "owner@example.com", "password": "Sup3r-secret-pw"}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_public_signup_cannot_create_staff(self):
        r = APIClient().post("/api/v1/auth/register", {"role": "staff", "email": "x@example.com", "phone": "9800000000", "password": "Some-pass-123!", "consent": True}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(email="x@example.com").exists())

    def test_upload_validation(self):
        c = self.register_model()
        r = c.post("/api/v1/model/me/media", {"file": SimpleUploadedFile("x.jpg", b"<?php echo 1; ?>", "image/jpeg"), "consent": "true"}, format="multipart")
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/v1/model/me/media", {"file": SimpleUploadedFile("small.jpg", jpeg_bytes(200, 200), "image/jpeg"), "consent": "true"}, format="multipart")
        self.assertEqual(r.status_code, 400)
        r = c.post("/api/v1/model/me/media", {"file": SimpleUploadedFile("ok.jpg", jpeg_bytes(), "image/jpeg")}, format="multipart")
        self.assertEqual(r.status_code, 400)  # missing consent

    def test_under_18_cannot_submit(self):
        c = self.register_model()
        self.complete_profile(c, dob=date.today().replace(year=date.today().year - 16))
        self.assertEqual(c.post("/api/v1/model/me/submit").status_code, 400)

    def test_staff_workspace_permissions(self):
        from django.contrib.auth.models import Permission

        reviewer = User.objects.create_user("reviewer@example.com", is_staff=True, role=User.ROLE_STAFF)
        reviewer.user_permissions.add(Permission.objects.get(content_type__app_label="talent", codename="view_modelprofile"))
        model, _ = self.approved_model("preview@example.com", "9811111111", 100000)
        client = APIClient()
        client.force_login(reviewer)
        page = client.get("/staff/")
        self.assertContains(page, "/staff/talent/modelprofile/")
        self.assertNotContains(page, "/staff/casting/payment/")
        self.assertNotContains(page, "/staff/accounts/user/")
        self.assertEqual(client.get("/staff/casting/payment/").status_code, 403)
        self.assertEqual(client.get("/api/v1/staff/enquiries").status_code, 403)
        self.assertEqual(client.patch("/api/v1/staff/enquiries/CE-123456", {}).status_code, 403)
        hits = client.get("/staff/search/", {"q": model.public_id}).json()["results"]
        self.assertEqual([hit["url"] for hit in hits], [f"/staff/talent/modelprofile/{model.pk}/change/"])

    def test_staff_portal_dashboard_renders(self):
        r = self.staffc.get("/staff/")
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Profiles pending review")
        self.assertContains(r, "Agency overview")
        for item in r.context["queue"] + r.context["cards"]:
            result = self.staffc.get(item["url"])
            self.assertEqual(result.status_code, 200, item["url"])
            self.assertEqual(result.context["cl"].result_count, item["count"], item["label"])
        for url in ("/staff/talent/modelprofile/", "/staff/casting/campaignenquiry/", "/staff/portfolio/portfolioenquiry/", "/staff/casting/quote/",
                    "/staff/casting/booking/", "/staff/casting/payment/", "/staff/casting/contract/", "/staff/portfolio/portfoliopackage/",
                    "/staff/core/auditlog/", "/staff/talent/profilemedia/", "/staff/core/sitesettings/", "/staff/accounts/user/"):
            self.assertIn(self.staffc.get(url).status_code, (200, 302), url)
        p, _ = self.approved_model("a@example.com", "9811111111", 100000)
        for suffix in ("change/", "review/", "badge/", "followers/", "visibility/"):
            self.assertEqual(self.staffc.get(f"/staff/talent/modelprofile/{p.pk}/{suffix}").status_code, 200, suffix)


    def test_gig_roles_and_applications(self):
        brand = self.brand()
        other = self.brand("Other", "other@example.com")
        profile, model = self.approved_model("applicant@example.com", "9812345678", 500)
        for user in (model, APIClient()):
            for path in ("talent", "talent/featured", f"talent/{profile.public_id}", "client/gigs"):
                self.assertEqual(user.get("/api/v1/" + path).status_code, 403)
        self.assertEqual(brand.get("/api/v1/model/gigs").status_code, 403)
        self.assertEqual(brand.post("/api/v1/model/portfolio-enquiries", {}).status_code, 403)
        url = "/api/v1/client/gigs"
        board = "/api/v1/model/gigs"
        today = timezone.localdate()
        payload = dict(title="Lookbook", city="Bengaluru", requirements="Two outdoor looks", budget="₹5000",
                       deadline=today, shoot_date=today + timedelta(days=2))
        self.assertEqual(model.post(url, payload).status_code, 403)
        self.assertEqual(brand.post(url, dict(payload, deadline=today-timedelta(days=1))).status_code, 400)
        self.assertEqual(brand.post(url, dict(payload, requirements="Call 9876543210")).status_code, 400)
        result = brand.post(url, payload)
        self.assertEqual(result.status_code, 201, result.content)
        pk = result.json()["id"]
        apply = f"{board}/{pk}/apply"
        close = f"{url}/{pk}/close"
        self.assertEqual(other.get(url).json(), [])
        self.assertEqual(other.post(close).status_code, 404)
        self.assertFalse(model.get(board).json()[0]["applied"])
        self.assertEqual(brand.post(apply).status_code, 403)
        self.assertEqual(model.post(apply).status_code, 201)
        self.assertEqual(model.post(apply).status_code, 200)
        self.assertEqual(brand.get(url).json()[0]["applicants"], [profile.public_id])
        self.assertTrue(model.get(board).json()[0]["applied"])
        self.assertEqual(brand.post(close).status_code, 200)
        self.assertFalse(model.get(board).json()[0]["is_open"])
        self.assertEqual(model.post(apply).status_code, 409)

    def test_intro_lifecycle(self):
        import subprocess
        from pathlib import Path
        from talent.models import IntroVideo
        from talent.video import inspect

        def clip(seconds, size="160x120", ext="mp4"):
            with tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / f"test.{ext}"
                subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=s={size}:r=2",
                                "-f", "lavfi", "-i", "sine=frequency=220", "-t", str(seconds), "-c:v", "libx264",
                                "-threads", "1", "-c:a", "aac", str(path)], check=True)
                return SimpleUploadedFile(path.name, path.read_bytes(), "video/mp4")

        def upload(file):
            with self.captureOnCommitCallbacks(execute=True):
                return model.post("/api/v1/model/me/intro", {"file": file, "consent": "true"}, format="multipart")

        model = self.register_model()
        brand = self.brand()
        self.complete_profile(model)
        self.assertFalse(IntroVideo.objects.exists())
        self.assertEqual(upload(SimpleUploadedFile("bad.mp4", b"fake")).status_code, 400)
        self.assertEqual(upload(clip(61)).status_code, 400)
        self.assertEqual(upload([clip(1), clip(1)]).status_code, 400)
        self.assertEqual(upload(clip(60)).status_code, 202)
        old = IntroVideo.objects.get()
        self.assertEqual(old.state, "approved")
        from unittest.mock import patch as mock_patch
        run = subprocess.run
        attempts = []

        def timeout_once(args, **kwargs):
            if args[0] == "ffmpeg" and "-vf" in args:
                attempts.append(args[args.index("-vf") + 1])
                if len(attempts) == 1:
                    raise subprocess.TimeoutExpired(args, 240)
            return run(args, **kwargs)

        with mock_patch("talent.video.subprocess.run", side_effect=timeout_once):
            self.assertEqual(upload(clip(2, "1080x1920", "mov")).status_code, 202)
        self.assertEqual(len(attempts), 2)
        self.assertIn("fps=15", attempts[-1])
        video = IntroVideo.objects.get()
        self.assertNotEqual(video.pk, old.pk)
        self.assertFalse(old.file.storage.exists(old.file.name))
        self.assertEqual(video.state, "approved")
        track = inspect(video.file.path)
        self.assertEqual((track["width"], track["height"]), (720, 1280))
        url = model.get("/api/v1/model/me").json()["intro"]["url"]
        self.assertEqual(brand.get(url).status_code, 404)
        self.assertEqual(APIClient().get(url).status_code, 404)
        self.assertEqual(self.staffc.get(url).status_code, 200)
        self.assertEqual(model.post("/api/v1/model/me/submit").status_code, 200)
        ts.review_profile(video.model, "approved", self.staff)
        self.assertEqual(brand.get(f"/api/v1/talent/{video.model.public_id}").json()["intro_url"], url)
        result = brand.get(url, HTTP_RANGE="bytes=0-15")
        self.assertEqual(result.status_code, 206)
        self.assertEqual(len(b"".join(result.streaming_content)), 16)
        self.assertEqual(brand.get(url, HTTP_RANGE="bytes=999999999-").status_code, 416)
        self.assertEqual(upload(clip(2)).status_code, 202)
        self.assertEqual(brand.get(url).status_code, 404)
        url = model.get("/api/v1/model/me").json()["intro"]["url"]
        self.assertEqual(brand.get(url).status_code, 200)
        IntroVideo.objects.update(state="pending")  # Legacy successful transcode
        self.assertEqual(brand.get(f"/api/v1/talent/{video.model.public_id}").json()["intro_url"], url)
        self.assertEqual(brand.get(url).status_code, 200)
        ts.set_visibility(video.model, "hidden", self.staff, reason="test")
        self.assertEqual(brand.get(url).status_code, 404)
        self.assertEqual(model.delete("/api/v1/model/me/intro").status_code, 204)

    def test_location_photo_limit_and_rupees(self):
        from talent.admin import ProfileAdminForm
        c = self.register_model()
        self.complete_profile(c)
        url = "/api/v1/model/me"
        self.assertEqual(c.patch(url, {"current_state": self.ka.pk, "current_city": self.mum.pk}, format="json").status_code, 400)
        result = c.patch(url, {"current_state": self.mh.pk, "current_city": self.mum.pk}, format="json")
        self.assertEqual(result.json()["current_city"], self.mum.pk)
        self.assertEqual(result.json()["current_area"], "")
        self.assertEqual(c.post(url + "/submit").status_code, 400)
        self.assertEqual(c.patch(url, {"current_area": "Bandra West", "home_area": None}, format="json").status_code, 200)
        self.assertEqual(result.json()["max_photos"], 4)
        for status in (201, 400):
            r = c.post(url + "/media", {"file": SimpleUploadedFile("four.jpg", jpeg_bytes(), "image/jpeg"), "consent": "true"}, format="multipart")
            self.assertEqual(r.status_code, status)
        profile = ModelProfile.objects.get()
        form = ProfileAdminForm(instance=profile)
        self.assertEqual(form.initial["session_rate_paise"], 15000)
        form.cleaned_data = {"session_rate_paise": 12345}
        self.assertEqual(form.clean_session_rate_paise(), 1234500)
        self.assertEqual(c.post(url + "/submit").status_code, 200)
        profile.refresh_from_db()
        ts.review_profile(profile, "approved", self.staff)
        detail = self.brand().get("/api/v1/talent/" + profile.public_id).json()
        self.assertEqual(detail["base_city"], self.mum.name)
        self.assertEqual(detail["base_area"], "Bandra West")
        self.assertEqual(c.patch(url, {"current_area": ""}, format="json").status_code, 400)
        self.assertIsNone(detail["intro_url"])
