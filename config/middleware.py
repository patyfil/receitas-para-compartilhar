class HtmlNoCacheMiddleware:
    """HTML sempre revalidado no servidor (no-cache).

    Garante que, depois de um deploy, o celular busque a página nova —
    que aponta para os CSS/JS com hash novos — em vez de reusar a
    página antiga guardada no cache.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if response.headers.get('Content-Type', '').startswith('text/html'):
            response.headers['Cache-Control'] = 'no-cache'
        return response
