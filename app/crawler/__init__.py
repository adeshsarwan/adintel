"""Browser crawling of advertiser landing pages, with ad-stack detection.

The crawler loads each landing page the way a visitor from the target country
would (mobile browser, local language and timezone, residential proxy) and
records how the page earns: Google Ad Manager slots, Prebid bids, AdSense,
AdSense for Search units and the ad-tech vendors it calls.
"""
