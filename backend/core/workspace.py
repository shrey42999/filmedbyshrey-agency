"""Permission-scoped data for the agency workspace."""
from datetime import timedelta
from itertools import chain

from django.db.models import Count, F
from django.db.models.functions import TruncDate
from django.http import JsonResponse
from django.urls import reverse
from django.utils import timezone

from casting.models import Booking, CampaignEnquiry, Payment, Quote
from core.models import ContactMessage, Report
from core.staff_site import staff_site
from portfolio.models import PortfolioEnquiry
from talent.models import IntroVideo, ModelProfile

# The permissions and URLs come from the registered record handlers.
GROUPS = {
    "Talent": [
        ("modelprofile", "Models", "users"), ("profilemedia", "Photos", "photo"),
        ("introvideo", "Intro videos", "camera"),
        ("modelbadge", "Badges", "badge"), ("organization", "Brands", "office"),
        ("shortlist", "Shortlists", "heart"),
    ],
    "Studio": [
        ("gig", "Gigs", "office"), ("gigapplication", "Gig applications", "users"),
        ("campaignenquiry", "Brand enquiries", "inbox"), ("portfolioenquiry", "Portfolio requests", "camera"),
        ("booking", "Bookings", "calendar"), ("quote", "Quotes", "file"),
        ("contract", "Contracts", "pen"), ("portfoliopackage", "Packages", "box"),
        ("portfoliopage", "Portfolio page", "file"), ("shootcategory", "My work", "photo"),
    ],
    "Finance": [("payment", "Payments", "card"), ("payout", "Payouts", "wallet")],
    "Inbox": [
        ("contactmessage", "Messages", "message"), ("report", "Reports", "flag"),
        ("notification", "Notifications", "bell"),
    ],
    "Administration": [
        ("user", "Users", "user"), ("group", "Access groups", "key"),
        ("sitesettings", "Site settings", "settings"), ("auditlog", "Activity log", "clock"),
    ],
    "Directory settings": [
        ("location", "Locations", "pin"), ("language", "Languages", "globe"),
        ("workcategory", "Categories", "grid"),
    ],
}


def navigation(request, apps):
    allowed = {m["model"]._meta.model_name: m for app in apps for m in app["models"] if m.get("admin_url")}
    groups, sections, current = [], {}, None
    for label, items in GROUPS.items():
        links = []
        for key, name, icon in items:
            if key not in allowed:
                continue
            url = allowed[key]["admin_url"]
            link = dict(key=key, name=name, icon=icon, url=url, add=allowed[key].get("add_url"))
            if request.path.startswith(url):
                current = link
            links.append(link)
            sections[key] = link
        if label == "Studio" and (request.user.is_superuser or request.user.has_perms(
                ["portfolio.change_portfoliopackage", "portfolio.change_shootcategory", "portfolio.change_shootphoto"])):
            links.insert(0, dict(key="editor", name="Portfolio editor", icon="photo", url="/portfolio-editor", add=None))
        if links:
            groups.append((label, links))
    return dict(groups_nav=groups, sections=sections, current_section=current)


def search(request):
    query = request.GET.get("q", "").strip()[:90]
    hits = []
    if len(query) >= 2:
        allowed = staff_site.each_context(request)["sections"]
        for key, model in (("modelprofile", ModelProfile), ("campaignenquiry", CampaignEnquiry),
                           ("portfolioenquiry", PortfolioEnquiry), ("booking", Booking), ("quote", Quote)):
            if key not in allowed:
                continue
            handler = staff_site.get_model_admin(model)
            matches, distinct = handler.get_search_results(request, handler.get_queryset(request), query)
            for obj in (matches.distinct() if distinct else matches)[:4]:
                if handler.has_view_or_change_permission(request, obj):
                    hits.append(dict(label=str(obj), section=allowed[key]["name"], url=record_url(obj)))
    return JsonResponse({"results": hits})


def record_url(obj):
    return reverse(f"admin:{obj._meta.app_label}_{obj._meta.model_name}_change", args=[obj.pk])


def open_enquiries(qs):
    closed = ("closed", "cancelled", "delivered") if qs.model is PortfolioEnquiry else (
        "closed", "lost", "rejected", "cancelled", "completed"
    )
    return qs.exclude(status__in=closed)


def upcoming_shoots(qs):
    now = timezone.now()
    return qs.filter(status="confirmed", starts_at__range=(now, now + timedelta(days=14)))


def work_queue(request, sections):
    today = timezone.localdate()
    campaigns = CampaignEnquiry.objects
    portfolio = PortfolioEnquiry.objects
    models = ModelProfile.objects
    open_campaigns = open_enquiries(campaigns)
    open_portfolio = open_enquiries(portfolio)
    rows = [
        ("Profiles pending review", models.filter(status__in=("submitted", "under_review")), "status__in=submitted,under_review"),
        ("Intro videos awaiting review", IntroVideo.objects.filter(state="pending"), "state__exact=pending"),
        ("New brand enquiries", campaigns.filter(status="new"), "status__exact=new"),
        ("New portfolio requests", portfolio.filter(status="new"), "status__exact=new"),
        ("Profile edits", models.exclude(pending_changes={}), "pending=yes"),
        ("Follower updates", models.filter(followers_reported__isnull=False).exclude(followers_reported=F("instagram_followers")), "followers=pending"),
        ("Overdue brand follow-ups", open_campaigns.filter(follow_up_date__lt=today), "overdue=yes"),
        ("Payments pending", Payment.objects.filter(status="pending"), "status__exact=pending"),
        ("Unread messages", ContactMessage.objects.filter(handled=False), "handled__exact=0"),
        ("New reports", Report.objects.filter(status="new"), "status__exact=new"),
        ("Reports under review", Report.objects.filter(status="reviewing"), "status__exact=reviewing"),
        ("Overdue portfolio follow-ups", open_portfolio.filter(follow_up_date__lt=today), "overdue=yes"),
        ("My open brand enquiries", open_campaigns.filter(assigned_to=request.user), "overdue=mine"),
        ("My open portfolio requests", open_portfolio.filter(assigned_to=request.user), "overdue=mine"),
        ("Shoots in the next 14 days", upcoming_shoots(Booking.objects), "upcoming=yes"),
        ("In negotiation", campaigns.filter(status__in=("checking_availability", "negotiating")), "status__in=checking_availability,negotiating"),
        ("Quotes awaiting client", Quote.objects.filter(status="sent"), "status__exact=sent"),
    ]
    items = []
    for label, qs, query in rows:
        section = sections.get(qs.model._meta.model_name)
        if section:
            items.append(dict(label=label, count=qs.count(), url=section["url"] + "?" + query, icon=section["icon"]))
    return items


def dashboard_counts(request):
    return work_queue(request, staff_site.each_context(request)["sections"])


def overview(request, sections):
    now = timezone.now()
    today = timezone.localdate()
    days = 7 if request.GET.get("days") == "7" else 30
    first = today - timedelta(days=days - 1)
    models = ModelProfile.objects
    bookings = Booking.objects
    campaigns = CampaignEnquiry.objects
    portfolio = PortfolioEnquiry.objects
    cards = []
    for name, qs, status in [
        ("Live models", models, "approved"), ("Brand enquiries", campaigns, ""),
        ("Confirmed bookings", bookings, "confirmed"), ("Pending payments", Payment.objects, "pending"),
    ]:
        section = sections.get(qs.model._meta.model_name)
        if section:
            url = section["url"]
            if status:
                qs = qs.filter(status=status)
                url += "?status__exact=" + status
            cards.append(dict(label=name, count=qs.count(), url=url, icon=section["icon"]))

    recent, series = [], []
    for label, qs, relation in [("Brand", campaigns, "organization"), ("Portfolio", portfolio, "model")]:
        if qs.model._meta.model_name not in sections:
            continue
        counts = dict(qs.filter(created_at__date__range=(first, today)).annotate(day=TruncDate("created_at"))
                      .values("day").annotate(n=Count("pk")).order_by().values_list("day", "n"))
        series.append(dict(label=label, counts=counts, total=sum(counts.values())))
        for item in qs.select_related(relation).order_by("-created_at")[:6]:
            recent.append(dict(title=item.title if label == "Brand" else item.package_snapshot.get("name", "Portfolio"),
                               by=item.organization.name if label == "Brand" else item.model.display_name,
                               ref=item.reference, status=item.get_status_display(), kind=label,
                               date=item.created_at, url=record_url(item)))
    max_count = max(chain([1], *(s["counts"].values() for s in series)))
    bars = []
    for offset in range(days):
        date = first + timedelta(days=offset)
        values = [s["counts"].get(date, 0) for s in series]
        bars.append(dict(day=date, tick=days == 7 or offset in (0, 6, 12, 18, 24, 29),
                         heights=[round(100 * v / max_count, 2) for v in values],
                         summary=", ".join(f"{s['label']} {v}" for s, v in zip(series, values))))
    shoots = []
    if "booking" in sections:
        for b in bookings.filter(status="confirmed", starts_at__gte=now).select_related("campaign_enquiry").order_by("starts_at")[:4]:
            shoots.append(dict(title=b.campaign_enquiry.title if b.campaign_enquiry_id else "Portfolio shoot",
                               location=b.location_summary, at=b.starts_at, url=record_url(b)))
    queue = work_queue(request, sections)
    return dict(cards=cards, queue=sorted(queue, key=lambda row: not row["count"]),
                recent=sorted(recent, key=lambda row: row["date"], reverse=True)[:6],
                shoots=shoots, days=days, series=series, bars=bars, peak=max_count,
                total=sum(s["total"] for s in series), today=today)
