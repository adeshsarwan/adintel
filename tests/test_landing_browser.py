"""Runs the real Chromium crawler against a local page that imitates Ad Manager and Prebid."""
from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

playwright = pytest.importorskip("playwright.sync_api")

FAKE_GPT = """
(function(){
  var listeners = {};
  var slot = {
    getSlotElementId: function(){ return 'div-top'; },
    getAdUnitPath: function(){ return '/21812345/news/top'; },
    getSizes: function(){ return [{getWidth:function(){return 300;}, getHeight:function(){return 250;}}]; },
    getResponseInformation: function(){ return {advertiserId: 11, lineItemId: 22, creativeId: 33}; }
  };
  var pubads = { getSlots: function(){ return [slot]; },
                 addEventListener: function(n, f){ (listeners[n] = listeners[n] || []).push(f); } };
  var queued = (window.googletag && window.googletag.cmd) || [];
  window.googletag = { apiReady: true, pubads: function(){ return pubads; }, cmd: { push: function(f){ f(); } } };
  queued.forEach(function(f){ f(); });
  function render(){ (listeners.slotRenderEnded || []).forEach(function(f){
    f({slot: slot, isEmpty: false, size: [300, 250], advertiserId: 11, lineItemId: 22, creativeId: 33}); }); }
  setTimeout(render, 100); setTimeout(render, 900);  // second render = refresh
})();
"""

FAKE_PREBID = """
(function(){
  var handlers = {};
  var responses = { 'div-top': { bids: [
    {bidderCode: 'rubicon', cpm: 1.25, currency: 'USD', width: 300, height: 250, mediaType: 'banner'},
    {bidderCode: 'pubmatic', cpm: 0.75, currency: 'USD', width: 300, height: 250, mediaType: 'banner'} ] } };
  var queued = (window.pbjs && window.pbjs.que) || [];
  window.pbjs = {
    version: 'v9.9.0',
    adUnits: [{code: 'div-top', bids: [{bidder: 'rubicon'}, {bidder: 'pubmatic'}, {bidder: 'criteo'}]}],
    que: { push: function(f){ f(); } },
    onEvent: function(n, f){ (handlers[n] = handlers[n] || []).push(f); },
    getBidResponses: function(){ return responses; },
    getAllWinningBids: function(){ return [{adUnitCode: 'div-top', bidderCode: 'rubicon', cpm: 1.25, currency: 'USD'}]; },
    getConfig: function(){ return 1500; }
  };
  queued.forEach(function(f){ f(); });
  setTimeout(function(){
    (handlers.bidResponse || []).forEach(function(f){
      f({bidderCode: 'appnexus', cpm: 2.5, currency: 'USD', adUnitCode: 'div-top', width: 320, height: 50, mediaType: 'banner'}); });
    (handlers.auctionEnd || []).forEach(function(f){ f({}); });
  }, 200);
})();
"""

ARTICLE = """<!doctype html><html lang="pt-BR"><head><title>Seguro auto barato</title>
<script src="/gpt.js"></script><script src="/prebid.js"></script>
<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=ca-pub-1234567890123456"></script>
</head><body><h1>Seguro auto</h1>
<ins class="adsbygoogle" data-ad-client="ca-pub-1234567890123456" data-ad-slot="1"></ins>
<div style="position:fixed;bottom:0"><iframe id="google_ads_iframe_/21812345/news/sticky_0"></iframe></div>
<div id="div-top"><iframe id="google_ads_iframe_/21812345/news/top_0"></iframe></div>
<p>texto</p></body></html>"""

ADS_TXT = "google.com, pub-1234567890123456, DIRECT, f08c47fec0942fa0\nrubiconproject.com, 999, RESELLER\nownerdomain=example.com\n"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep test output quiet
        pass

    def _send(self, status, body, ctype="text/html", headers=None):
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/click":
            self._send(302, "", headers={"Location": "/bridge?utm_source=fb&gclid=abc"})
        elif path == "/bridge":
            self._send(200, "<html><script>location.replace('/article?sub=7')</script></html>")
        elif path == "/article":
            self._send(200, ARTICLE)
        elif path == "/gpt.js":
            self._send(200, FAKE_GPT, "application/javascript")
        elif path == "/prebid.js":
            self._send(200, FAKE_PREBID, "application/javascript")
        elif path == "/ads.txt":
            self._send(200, ADS_TXT, "text/plain")
        else:
            self._send(404, "nope")


@pytest.fixture(scope="module")
def server():
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def test_crawl_records_redirects_and_ad_stack(server, monkeypatch):
    monkeypatch.delenv("PI_PROXY_SERVER", raising=False)
    from app.crawler.landing_browser import LandingBrowser

    try:
        browser = LandingBrowser(observe_seconds=6, use_proxy=False).__enter__()
    except Exception as exc:  # Chromium not installed on this machine
        pytest.skip(f"Chromium unavailable: {exc}")
    try:
        result = browser.crawl(f"{server}/click?utm_campaign=x", country="BR")
    finally:
        browser.__exit__(None, None, None)

    assert result.status == "captured", result.error
    assert result.country == "BR" and result.locale == "pt-BR"
    assert result.final_url.endswith("/article?sub=7")
    kinds = [hop["type"] for hop in result.redirect_chain]
    assert kinds[0] == "http_redirect" and "client_redirect" in kinds and kinds[-1] == "final"
    assert "gclid=abc" in result.redirect_chain[1]["url"]

    stack = result.ad_stack
    assert {"google_ad_manager", "prebid", "adsense"} <= set(stack["monetization"])
    assert stack["gpt"]["network_codes"] == ["21812345"]
    assert stack["gpt"]["refresh_detected"] is True
    assert stack["prebid"]["usd_cpm"]["max"] == 2.5
    assert set(stack["prebid"]["bidders_configured"]) == {"rubicon", "pubmatic", "criteo"}
    assert "appnexus" in stack["prebid"]["bidders_responded"]
    assert stack["adsense"]["client_ids"] == ["ca-pub-1234567890123456"]
    assert stack["ad_load"]["sticky_detected"] is True
    assert result.ads_txt["google_direct_pub_ids"] == ["pub-1234567890123456"]
    assert result.page_title == "Seguro auto barato"
