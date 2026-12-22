class NoIndexPrivateMiddleware:
    """Private/API/staff responses must never be indexed by search engines."""

    PREFIXES = ("/api/", "/staff/", "/files/")

    def __init__(self, get_response):
        self.get_response = get_response

    def process_view(self, request, view, args, kwargs):
        from accounts.assist import apply_access, stop
        if request.path_info.startswith("/api/v1/") and view != stop:
            return apply_access(request)

    def __call__(self, request):
        response = self.get_response(request)
        if (getattr(request, "assisting_admin", None) and request.method in ("POST", "PATCH", "PUT", "DELETE")
                and 200 <= response.status_code < 300):
            from core.audit import audit
            audit(request.assisting_admin, "assist:edit", request.user,
                  changes={"method": request.method, "route": request.resolver_match.route}, request=request)
        if request.path.startswith(self.PREFIXES):
            response["X-Robots-Tag"] = "noindex, nofollow"
            if request.path.startswith("/api/") and request.method == "GET" and "Cache-Control" not in response:
                # Responses vary by viewer; never let shared caches/CDNs store them.
                response["Cache-Control"] = "private, no-store"
        return response
