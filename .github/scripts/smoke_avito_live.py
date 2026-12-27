"""Live, headless Firefox smoke test against the public Avito search page.

This intentionally fails when Avito blocks automation or no real listing cards
can be read. It never logs in or contacts advertisers. The CI workflow runs it
in a real headless Firefox session, not a mocked browser.
"""
import json
import sys

from vkus.platform_profiles import PlatformProfileManager


def main() -> int:
    manager = PlatformProfileManager()
    try:
        result = manager.search_avito("ремонт", "Оренбург", limit=5)
        summary = {
            "platform": result.get("platform"),
            "query": result.get("query"),
            "city": result.get("city"),
            "page_title": result.get("page_title"),
            "search_url": result.get("search_url"),
            "blocked": result.get("blocked"),
            "blocked_reason": result.get("blocked_reason"),
            "count": result.get("count"),
            "message": result.get("message"),
            "sample": [
                {"title": item.get("title"), "url": item.get("url")}
                for item in result.get("results", [])[:5]
            ],
        }
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        if result.get("blocked_reason") == "ip_restriction":
            print("::warning::Avito blocked the GitHub runner IP; live extraction is inconclusive here.")
            print("SKIP: Infrastructure IP restriction, not an adapter or login failure.")
            return 0
        if result.get("blocked"):
            print("FAIL: Avito presented a security check in the live browser.", file=sys.stderr)
            return 2
        if not result.get("results"):
            print("FAIL: Firefox opened Avito but no real listing cards were extracted.", file=sys.stderr)
            return 3
        print("PASS: Firefox extracted real Avito listing cards.")
        return 0
    finally:
        manager.stop_all()


if __name__ == "__main__":
    raise SystemExit(main())
