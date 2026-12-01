"""Only send invoice text to the configured loopback model service."""
import urllib.request


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_local(request, timeout):
    if request.full_url != "http://127.0.0.1:11434/api/generate":
        raise ValueError("Unexpected local model endpoint")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    return opener.open(request, timeout=timeout)
