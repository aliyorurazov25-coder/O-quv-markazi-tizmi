class ContentSecurityPolicyMiddleware:
    """
    Content-Security-Policy sarlavhasi: faqat o'z serverimizdagi skript va resurslarga ruxsat.
    Inline <script> taqiqlangan — barcha JS static/js/app.js da.
    """

    POLICY = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; "
        "frame-src 'self' https://www.youtube-nocookie.com https://www.youtube.com https://player.vimeo.com; "
        "media-src 'self' blob: data: https:; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # Django admin o'z inline skriptlaridan foydalanadi
        if not request.path.startswith("/django-admin/"):
            response.setdefault("Content-Security-Policy", self.POLICY)
        return response
