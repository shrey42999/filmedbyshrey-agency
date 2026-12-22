"""Directory filtering. All comparisons run on exact integers / ids in the database."""
from datetime import date

from django.db.models import Case, Exists, F, IntegerField, OuterRef, Q, Value, When

from catalog.models import Location
from core.models import SiteSettings
from talent.models import ModelCategory, ModelLanguage, ModelProfile, ModelWorkLocation

FOLLOWER_THRESHOLDS = {"10k": 10_000, "20k": 20_000, "50k": 50_000, "100k": 100_000, "500k": 500_000, "1m": 1_000_000}
FOLLOWER_BANDS = [
    (0, 9_999, "Under 10K"), (10_000, 19_999, "10K–19.9K"), (20_000, 49_999, "20K–49.9K"),
    (50_000, 99_999, "50K–99.9K"), (100_000, 499_999, "100K–499.9K"), (500_000, 999_999, "500K–999.9K"),
    (1_000_000, None, "1M+"),
]


def follower_band(n):
    if n is None:
        return None
    for lo, hi, label in FOLLOWER_BANDS:
        if n >= lo and (hi is None or n <= hi):
            return label


def format_count(n):
    if n is None:
        return None
    if n >= 1_000_000:
        v = n / 1_000_000
        return f"{v:.1f}".rstrip("0").rstrip(".") + "M"
    if n >= 1_000:
        v = int(n / 100) / 10  # floor to one decimal so 99,999 shows 99.9K (never rounds up a band)
        return f"{v:.1f}".rstrip("0").rstrip(".") + "K"
    return str(n)


def parse_threshold(v):
    if v in (None, "", "any"):
        return None
    v = str(v).lower()
    if v in FOLLOWER_THRESHOLDS:
        return FOLLOWER_THRESHOLDS[v]
    try:
        n = int(v)
        return n if n >= 0 else None
    except ValueError:
        return None


def _years_ago(years):
    t = date.today()
    try:
        return t.replace(year=t.year - years)
    except ValueError:  # 29 Feb
        return t.replace(year=t.year - years, day=28)


def _loc(slug_or_id):
    if not slug_or_id:
        return None
    q = Location.objects.select_related("parent__parent").filter(is_active=True)
    return q.filter(pk=slug_or_id).first() if str(slug_or_id).isdigit() else q.filter(slug=slug_or_id).first()


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def work_location_q(loc):
    """Models eligible to work at `loc`: explicit work location at/above/below it, pan-India, or home there."""
    if loc.kind == Location.AREA:
        city = loc.parent
        state = city.parent if city else None
        ids = [loc.pk] + ([city.pk] if city else []) + ([state.pk] if state else [])
        home = Q(current_city=city) | Q(home_area=loc) | Q(home_city=city, home_area__isnull=True)
    elif loc.kind == Location.CITY:
        state = loc.parent
        area_ids = list(Location.objects.filter(parent=loc).values_list("pk", flat=True))
        ids = [loc.pk] + area_ids + ([state.pk] if state else [])
        home = Q(home_city=loc) | Q(current_city=loc)
    else:
        city_ids = list(Location.objects.filter(parent=loc).values_list("pk", flat=True))
        area_ids = list(Location.objects.filter(parent_id__in=city_ids).values_list("pk", flat=True))
        ids = [loc.pk] + city_ids + area_ids
        home = Q(home_state=loc) | Q(current_state=loc)
    wl = ModelWorkLocation.objects.filter(model=OuterRef("pk"), location_id__in=ids)
    return Exists(wl) | Q(travel_preference="pan_india") | home


def apply_filters(qs, params, site=None, allow_budget=False):
    site = site or SiteSettings.get()
    def getlist(k):
        if hasattr(params, "getlist"):
            vals = params.getlist(k)
        else:
            v = params.get(k)
            vals = v if isinstance(v, list) else ([v] if v else [])
        out = []
        for v in vals:  # accept repeated params and comma-separated lists
            out.extend(x.strip() for x in str(v).split(",") if x.strip())
        return out

    q = (params.get("q") or "").strip()
    if q:
        cond = Q(public_id__iexact=q) | Q(public_id__iexact=f"MD-{q}")
        if site.display_name_mode == SiteSettings.DISPLAY_ALIAS:
            cond |= Q(display_name__icontains=q)
        qs = qs.filter(cond)

    genders = [g for g in getlist("gender") if g in dict(ModelProfile.GENDERS)]
    if genders:
        qs = qs.filter(gender__in=genders)

    amin, amax = _int(params.get("age_min")), _int(params.get("age_max"))
    if amin is not None:
        qs = qs.filter(date_of_birth__lte=_years_ago(amin))
    if amax is not None:
        # age <= amax  <=>  born after (today - (amax+1) years)
        qs = qs.filter(date_of_birth__gt=_years_ago(amax + 1))

    for key, field in (("home_state", "home_state"), ("home_city", "home_city")):
        loc = _loc(params.get(key))
        if loc:
            qs = qs.filter(**{field: loc})

    work = _loc(params.get("work_area")) or _loc(params.get("work_city")) or _loc(params.get("work_state"))
    if work:
        qs = qs.filter(work_location_q(work))

    langs = [x for x in getlist("language") if x]
    if langs:
        lang_filter = Q(language__code__in=langs) if not all(x.isdigit() for x in langs) else Q(language_id__in=langs)
        if params.get("language_match") == "all":
            for code in langs:
                one = Q(language__code=code) if not code.isdigit() else Q(language_id=code)
                qs = qs.filter(Exists(ModelLanguage.objects.filter(one, model=OuterRef("pk"))))
        else:
            qs = qs.filter(Exists(ModelLanguage.objects.filter(lang_filter, model=OuterRef("pk"))))

    cats = [x for x in getlist("category") if x]
    if cats:
        cf = Q(category__slug__in=cats) if not all(x.isdigit() for x in cats) else Q(category_id__in=cats)
        qs = qs.filter(Exists(ModelCategory.objects.filter(cf, model=OuterRef("pk"))))

    exp = params.get("experience")
    if exp in ("fresher", "experienced"):
        qs = qs.filter(experience_level=exp)

    hmin, hmax = _int(params.get("height_min")), _int(params.get("height_max"))
    if hmin is not None:
        qs = qs.filter(height_cm__gte=hmin)
    if hmax is not None:
        qs = qs.filter(height_cm__lte=hmax)

    if params.get("available") in ("1", "true"):
        qs = qs.filter(Q(available_from__isnull=True) | Q(available_from__lte=date.today()))

    threshold = parse_threshold(params.get("min_followers"))
    if threshold is not None:
        qs = qs.filter(instagram_followers__isnull=False, instagram_followers__gte=threshold)

    if params.get("featured") in ("1", "true"):
        qs = qs.filter(is_featured=True)
    if params.get("verified") in ("1", "true"):
        qs = qs.filter(is_verified=True)

    if site.appearance_filter_enabled:
        app = [a for a in getlist("appearance") if a and a != "prefer_not"]
        if app:
            qs = qs.filter(appearance__in=app, show_appearance=True)

    if allow_budget:
        bmax = _int(params.get("budget_max"))
        if bmax is not None:
            markup = site.agency_markup_percent if site.price_visibility == "agency_rate" else 0
            # displayed = base * (100 + markup) / 100 <= budget  <=>  base <= budget * 100 / (100 + markup)
            qs = qs.filter(session_rate_paise__isnull=False, session_rate_paise__lte=(bmax * 100) * 100 // (100 + markup))

    sort = params.get("sort") or "featured"
    if sort == "followers_desc":
        qs = qs.order_by(F("instagram_followers").desc(nulls_last=True), "-approved_at")
    elif sort == "followers_asc":
        qs = qs.order_by(F("instagram_followers").asc(nulls_last=True), "-approved_at")
    elif sort == "newest":
        qs = qs.order_by("-approved_at")
    elif sort == "budget_asc" and allow_budget:
        qs = qs.order_by(F("session_rate_paise").asc(nulls_last=True), "-approved_at")
    elif sort == "budget_desc" and allow_budget:
        qs = qs.order_by(F("session_rate_paise").desc(nulls_last=True), "-approved_at")
    else:
        featured_first = Case(When(is_featured=True, then=Value(0)), default=Value(1), output_field=IntegerField())
        qs = qs.order_by(featured_first, "-approved_at")
    return qs
